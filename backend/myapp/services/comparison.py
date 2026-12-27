"""Compare stored summaries without re-fetching video or adding up whole-video views."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from ..models import DanmakuSummary
from .export import append_rows
from .insights import LABELS
from .validation import InputValidationError


def metrics(total, seconds, counts):
    return {
        "total": total,
        "seconds": seconds,
        "per_minute": round(total * 60 / seconds, 2) if seconds else None,
        "counts": counts,
    }


def row(summary):
    video = summary.video
    meta = video.metadata
    sentiment = summary.insights.get("sentiment", {})
    counts = sentiment.get("counts", {})
    if (
        not all(type(counts.get(k)) is int and counts[k] >= 0 for k in LABELS)
        or sum(counts[k] for k in LABELS) != summary.total_danmaku
    ):
        raise InputValidationError(f"「{video.title}」缺少完整情绪统计，请重新分析后再对比")
    bvid = meta.get("video_bvid", video.bvid)
    source = {"demo": "模拟示例", "xml": "本地 XML"}.get(meta.get("local"), bvid)
    page = meta.get("page")
    title = meta.get("part_title") or video.title
    if page and not meta.get("part_title"):
        title = title.split(f" · P{page} ", 1)[-1]
    peak = next(iter(summary.peak_segments), {})
    fine = summary.insights.get("emotion", {})
    return {
        "fine": {k: fine[k] for k in ("counts", "behaviors", "method", "revision")}
        if fine.get("method")
        else None,
        "warning": fine.get("warning", ""),
        "id": video.pk,
        "title": title,
        "video_title": video.title,
        "source": source,
        "page": page,
        "url": video.source_url,
        "updated_at": summary.updated_at.isoformat(),
        "fetched_at": meta.get("fetched_at"),
        "peak_start": peak.get("start"),
        "peak_count": peak.get("count"),
        "window": summary.metrics.get("window_seconds"),
        "keywords": summary.top_words[:5],
        **metrics(summary.total_danmaku, video.duration_seconds, counts),
    }


def compare(ids):
    if (
        not isinstance(ids, list)
        or not 2 <= len(ids) <= 6
        or any(type(i) is not int or not 1 <= i <= 2147483647 for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise InputValidationError("请选择 2 至 6 条不同的分析记录")
    query = (
        DanmakuSummary.objects.filter(video_id__in=ids).select_related("video").defer("timeline")
    )
    by_id = {s.video_id: s for s in query}
    if len(by_id) != len(ids):
        raise InputValidationError("有记录已不存在，请刷新后重选")
    rows = [row(by_id[i]) for i in ids]
    seconds = sum(r["seconds"] for r in rows) if all(r["seconds"] for r in rows) else None
    overall = metrics(
        sum(r["total"] for r in rows),
        seconds,
        {k: sum(r["counts"][k] for r in rows) for k in LABELS},
    )
    overall["fine"] = None
    if (
        all(r["fine"] for r in rows)
        and len({(r["fine"]["method"], r["fine"]["revision"]) for r in rows}) == 1
    ):
        overall["fine"] = {
            k: {label: sum(r["fine"][k][label] for r in rows) for label in rows[0]["fine"][k]}
            for k in ("counts", "behaviors")
        }
    return {"rows": rows, "overall": overall}


def comparison_xlsx(report):
    book = Workbook()
    sheet = book.active
    sheet.title = "选中项汇总"
    rows = report["rows"]
    overall = report["overall"]
    names = ["弹幕数", "时长（秒）", "每分钟弹幕", *LABELS.values()]

    def values(data):
        return [
            data["total"],
            data["seconds"],
            data["per_minute"],
            *(data["counts"][k] for k in LABELS),
        ]

    append_rows(
        sheet,
        ["选中项数", *names, "口径"],
        [[len(rows), *values(overall), "仅汇总选中记录，按总时长计算每分钟弹幕，XML 时长为估计值"]],
    )
    append_rows(
        book.create_sheet("逐项对比"),
        [
            "来源",
            "分 P",
            "完整标题",
            *names,
            "峰值条数",
            "峰值窗口（秒）",
            "峰值起点（秒）",
            "原始链接",
            "在线读取时间",
            "分析时间",
        ],
        (
            [
                r["source"],
                r["page"],
                r["video_title"],
                *values(r),
                r["peak_count"],
                r["window"],
                r["peak_start"],
                r["url"],
                r["fetched_at"],
                r["updated_at"],
            ]
            for r in rows
        ),
    )
    append_rows(
        book.create_sheet("高频词"),
        ["来源", "分 P", "标题", "排名", "词语", "出现次数"],
        (
            [r["source"], r["page"], r["title"], n, word["word"], word["count"]]
            for r in rows
            for n, word in enumerate(r["keywords"], 1)
        ),
    )
    if any(r["fine"] for r in rows):
        entries = list(rows)
        if overall["fine"]:
            entries.append(
                {
                    "source": "合计",
                    "page": None,
                    "video_title": "同模型与统计方法汇总",
                    "fine": {**rows[0]["fine"], **overall["fine"]},
                }
            )
        append_rows(
            book.create_sheet("细粒度对比"),
            ["来源", "分 P", "标题", "维度", "标签", "命中数", "统计方法", "模型版本"],
            (
                [
                    r["source"],
                    r["page"],
                    r["video_title"],
                    dimension,
                    k,
                    n,
                    r["fine"]["method"],
                    r["fine"]["revision"],
                ]
                for r in entries
                if r["fine"]
                for key, dimension in (("counts", "情绪"), ("behaviors", "行为"))
                for k, n in r["fine"][key].items()
            ),
        )
    for ws in book.worksheets:
        for i, column in enumerate(ws.columns, 1):
            width = max(len(str(c.value or "").encode("gb18030", errors="replace")) for c in column)
            ws.column_dimensions[get_column_letter(i)].width = min(72, max(14, width + 4))
    output = BytesIO()
    book.save(output)
    return output.getvalue()
