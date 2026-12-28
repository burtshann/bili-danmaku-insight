import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .validation import SHORT_LINK_HOSTS, InputValidationError, analysis_url, extract_bvid

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.bilibili.com/",
}


class BilibiliRequestError(RuntimeError):
    pass


def read_response_limited(response, max_bytes, label):
    content_length = response.headers.get("Content-Length")
    if content_length:
        try:
            if int(content_length) > max_bytes:
                response.close()
                raise BilibiliRequestError(f"{label}超过允许的大小")
        except ValueError:
            pass

    body = bytearray()
    for chunk in response.iter_content(chunk_size=64 * 1024):
        if not chunk:
            continue
        body.extend(chunk)
        if len(body) > max_bytes:
            response.close()
            raise BilibiliRequestError(f"{label}超过允许的大小")

    response._content = bytes(body)
    response._content_consumed = True
    return response


def build_session():
    session = requests.Session()
    session.headers.update({"User-Agent": "Bili-Danmaku-Insight/1.0 (local analysis)"})
    return session


def parse_initial_state(html):
    soup = BeautifulSoup(html, "html.parser")
    marker = "window.__INITIAL_STATE__"
    decoder = json.JSONDecoder()
    for script in soup.find_all("script"):
        source = script.string or script.get_text() or ""
        marker_index = source.find(marker)
        if marker_index < 0:
            continue
        equals_index = source.find("=", marker_index + len(marker))
        if equals_index < 0:
            continue
        try:
            payload, _ = decoder.raw_decode(source[equals_index + 1 :].lstrip())
            if isinstance(payload, dict):
                return payload
        except json.JSONDecodeError:
            continue
    return {}


def parse_danmaku_xml(xml_text, expected_cid=None):
    if "<!DOCTYPE" in xml_text or "<!ENTITY" in xml_text:
        raise BilibiliRequestError("只支持不含文档类型声明的弹幕 XML")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise BilibiliRequestError(f"弹幕 XML 解析失败: {exc}") from exc

    chatid = (root.findtext("chatid") or "").strip()
    if expected_cid and chatid and chatid != str(expected_cid):
        raise BilibiliRequestError("弹幕与视频分 P 不匹配，已停止分析")
    items = []
    for element in root.findall(".//d"):
        text = (element.text or "").strip()
        if not text:
            continue
        try:
            timestamp = float(element.attrib.get("p", "0").split(",", 1)[0])
        except (TypeError, ValueError):
            continue
        if math.isfinite(timestamp) and 0 <= timestamp <= 604800:
            items.append((timestamp, text))
    if not items:
        raise BilibiliRequestError("未获取到可分析的弹幕数据")
    return items


def extract_cid(state, html):
    candidates = [
        state.get("videoData", {}).get("cid"),
        state.get("epInfo", {}).get("cid"),
        state.get("cid"),
    ]
    for candidate in candidates:
        if str(candidate or "").isdigit():
            return str(candidate)
    match = re.search(r'"cid"\s*:\s*(\d+)', html)
    if match:
        return match.group(1)
    raise BilibiliRequestError("页面中未找到视频 CID，页面结构可能已经变化")


def extract_metadata(state, html, final_url):
    video_data = state.get("videoData") or state.get("epInfo") or {}
    owner = video_data.get("owner") or state.get("upData") or {}
    stats = video_data.get("stat") or {}
    soup = BeautifulSoup(html, "html.parser")
    title_tag = soup.find("title")
    title = video_data.get("title") or (title_tag.get_text(strip=True) if title_tag else "")
    title = re.sub(r"[_-]哔哩哔哩.*$", "", title).strip()

    bvid = video_data.get("bvid") or extract_bvid(final_url) or extract_bvid(html)
    if not bvid:
        raise BilibiliRequestError("页面中未找到有效的 BV 号")

    return {
        "bvid": bvid,
        "source_url": f"https://www.bilibili.com/video/{bvid}",
        "title": title or bvid,
        "owner_name": str(owner.get("name") or ""),
        "owner_id": str(owner.get("mid") or ""),
        "cover_url": str(video_data.get("pic") or ""),
        "duration_seconds": int(video_data.get("duration") or 0),
        "metadata": {
            "aid": video_data.get("aid"),
            "views": stats.get("view"),
            "likes": stats.get("like"),
            "coins": stats.get("coin"),
            "favorites": stats.get("favorite"),
            "shares": stats.get("share"),
            "historical_danmaku": stats.get("danmaku"),
            "published_at": video_data.get("pubdate"),
            "description": video_data.get("desc") or "",
        },
    }


COOLDOWN_KEY = "bili:read-cooldown:v1"


def restricted(stage, code):
    message = f"B 站拒绝了{stage}请求（{code}）。已暂停在线请求 60 秒。"
    cache.set(COOLDOWN_KEY, message, timeout=60)
    raise BilibiliRequestError(message)


def decode_xml(raw, limit):
    # Some XML feeds use raw DEFLATE without a Content-Encoding header.
    if not raw.lstrip(b"\xef\xbb\xbf \r\n\t").startswith((b"<", b"{")):
        try:
            decoder = zlib.decompressobj(-zlib.MAX_WBITS)
            raw = decoder.decompress(raw, limit + 1)
            if len(raw) > limit or not decoder.eof or decoder.unused_data:
                raise BilibiliRequestError("弹幕解压后超限或内容不完整")
        except zlib.error as exc:
            raise BilibiliRequestError("弹幕响应格式无法识别") from exc
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise BilibiliRequestError("弹幕编码无法识别") from exc


def read_json(raw, stage):
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeError) as exc:
        raise BilibiliRequestError(f"{stage}响应不是有效的 JSON") from exc
    if not isinstance(payload, dict):
        raise BilibiliRequestError(f"{stage}响应格式错误")
    code = str(payload.get("code"))
    if code in {"-412", "412", "-352", "-509", "429"}:
        restricted(stage, code)
    if code != "0":
        reason = {
            "-404": "视频不存在或已删除",
            "-403": "视频无访问权限",
            "-101": "该内容需要登录",
            "62002": "视频不可见",
        }.get(code, "未取得可用数据")
        raise BilibiliRequestError(f"{stage}：{reason}")
    return payload.get("data")


def select_part(data, url):
    bvid = extract_bvid(url)
    if not isinstance(data, dict) or data.get("bvid") != bvid:
        raise BilibiliRequestError("返回的视频信息与链接不匹配")
    number = int(parse_qs(urlsplit(url).query).get("p", ["1"])[0])
    pages = data.get("pages") or [dict(data, page=1)]
    part = next((p for p in pages if isinstance(p, dict) and p.get("page") == number), None)
    if not part:
        raise BilibiliRequestError(f"视频未找到第 {number} P，请检查链接")
    cid = str(part.get("cid") or "")
    if not re.fullmatch(r"[1-9][0-9]{0,19}", cid):
        raise BilibiliRequestError("未取得当前分 P 的 CID")
    duration = part.get("duration", 0)
    if type(duration) is not int or not 0 <= duration <= 604800:
        raise BilibiliRequestError("分 P 时长异常")
    metadata = extract_metadata({"videoData": dict(data, duration=duration)}, "", url)
    metadata["source_url"] = url
    metadata["metadata"].update(
        cid=cid,
        page=number,
        video_bvid=bvid,
        part_title=part.get("part") or "",
        page_count=len(pages),
    )
    if len(pages) > 1:
        metadata["title"] = f"{metadata['title']} · P{number} {part.get('part') or ''}".strip()[
            :300
        ]
    return metadata


class BilibiliClient:
    def __init__(self, session=None):
        self.session = session or build_session()
        self.verify_ssl = settings.REQUEST_VERIFY_SSL

    def request(self, url, stage, limit=None):
        paused = cache.get(COOLDOWN_KEY)
        if paused:
            raise BilibiliRequestError(paused)
        try:
            with self.session.get(
                url, timeout=(5, 20), verify=self.verify_ssl, allow_redirects=False, stream=True
            ) as response:
                if response.status_code in {412, 429}:
                    restricted(stage, response.status_code)
                if limit is None and response.is_redirect:
                    return analysis_url(urljoin(url, response.headers["Location"]))
                if response.status_code != 200:
                    raise BilibiliRequestError(f"{stage}请求失败（HTTP {response.status_code}）")
                if limit is None:
                    raise BilibiliRequestError("短链接未指向视频，请直接粘贴 BV 号")
                return read_response_limited(response, limit, stage).content
        except requests.RequestException as exc:
            raise BilibiliRequestError(f"{stage}连接失败，请检查网络后再试") from exc

    def resolve(self, raw_url):
        url = analysis_url(raw_url)
        if urlsplit(url).hostname in SHORT_LINK_HOSTS:
            key = "bili:short:" + hashlib.sha256(url.encode()).hexdigest()
            target = cache.get(key)
            if not target:
                target = self.request(url, "短链接")
                if urlsplit(target).hostname in SHORT_LINK_HOSTS:
                    raise BilibiliRequestError("短链接未直接指向视频，请粘贴 BV 号")
                cache.set(key, target, timeout=settings.BILIBILI_CACHE_TTL)
            url = target
        return url

    def video_info(self, url):
        bvid = extract_bvid(url)
        key = f"bili:info:v1:{bvid}"
        data = cache.get(key)
        if data is None:
            raw = self.request(
                f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}",
                "视频信息",
                settings.MAX_BILIBILI_PAGE_MB * 1024 * 1024,
            )
            data = read_json(raw, "视频信息")
            if not isinstance(data, dict) or data.get("bvid") != bvid:
                raise BilibiliRequestError("返回的视频信息与链接不匹配")
            cache.set(key, data, timeout=settings.BILIBILI_CACHE_TTL)
        return data

    def list_parts(self, raw_url):
        url = self.resolve(raw_url)
        data = self.video_info(url)
        current = select_part(data, url)["metadata"]["page"]
        parts = []
        seen = set()
        for part in data.get("pages") or [dict(data, page=1)]:
            n = part.get("page") if isinstance(part, dict) else None
            duration = part.get("duration", 0) if isinstance(part, dict) else None
            if (
                type(n) is not int
                or not 1 <= n <= 99999
                or n in seen
                or type(duration) is not int
                or not 0 <= duration <= 604800
                or not re.fullmatch("[1-9][0-9]{0,19}", str(part.get("cid") or ""))
            ):
                raise BilibiliRequestError("分集信息不完整，无法确认列表")
            seen.add(n)
            suffix = f"?p={n}" if n != 1 else ""
            parts.append(
                {
                    "page": n,
                    "title": str(part.get("part") or data.get("title") or "")[:300],
                    "seconds": duration,
                    "url": analysis_url(data["bvid"]) + suffix,
                }
            )
        return {
            "bvid": data["bvid"],
            "title": data.get("title") or data["bvid"],
            "current": current,
            "parts": parts,
        }

    def fetch(self, raw_url):
        url = self.resolve(raw_url)
        cache_key = "bili:part:v2:" + hashlib.sha256(url.encode()).hexdigest()
        cached = cache.get(cache_key)
        if cached:
            cached["danmaku"] = [tuple(item) for item in cached["danmaku"]]
            cached["metadata"]["metadata"]["cached"] = True
            return cached

        metadata = select_part(self.video_info(url), url)
        cid = metadata["metadata"]["cid"]
        limit = settings.MAX_DANMAKU_RESPONSE_MB * 1024 * 1024
        raw = self.request(f"https://api.bilibili.com/x/v1/dm/list.so?oid={cid}", "弹幕", limit)
        xml = decode_xml(raw, limit)
        if xml.lstrip().startswith("{"):
            read_json(xml, "弹幕")
            raise BilibiliRequestError("弹幕接口没有返回 XML")
        metadata["metadata"]["fetched_at"] = timezone.now().isoformat()
        payload = {"metadata": metadata, "danmaku": parse_danmaku_xml(xml, expected_cid=cid)}
        cache.set(cache_key, payload, timeout=settings.BILIBILI_CACHE_TTL)
        return payload


def normalize_service_error(exc):
    if isinstance(exc, (BilibiliRequestError, InputValidationError)):
        return str(exc)
    return "视频数据处理失败"
