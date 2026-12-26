import json
import zlib
from unittest.mock import Mock

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from requests import Response

from myapp.services.bilibili import (
    BilibiliClient,
    BilibiliRequestError,
    decode_xml,
    select_part,
)
from myapp.services.validation import InputValidationError, analysis_url
from myapp.tasks import save_video

BV = "BV1xx411c7mD"
URL = f"https://www.bilibili.com/video/{BV}"
DATA = {
    "bvid": BV,
    "title": "课程",
    "cid": 111,
    "duration": 50,
    "pages": [
        {"page": 1, "cid": 111, "duration": 20, "part": "导言"},
        {"page": 2, "cid": 222, "duration": 30, "part": "练习"},
    ],
}
XML = '<i><chatid>222</chatid><d p="3.5,1">听懂了</d></i>'.encode()


def reply(body=b"", status=200, location=None):
    result = Response()
    result.status_code = status
    result._content = json.dumps(body).encode() if isinstance(body, dict) else body
    result._content_consumed = True
    if location:
        result.headers["Location"] = location
    return result


def info():
    return reply({"code": 0, "data": DATA})


@override_settings(
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "isolated-link-tests",
        }
    }
)
class VideoLinkTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.session = Mock()
        self.client_api = BilibiliClient(self.session)

    def test_public_short_link_redirect_and_cache(self):
        self.session.get.side_effect = [
            reply(status=302, location=URL + "/?p=2&share_source=test"),
            info(),
            reply(XML),
        ]
        payload = self.client_api.fetch("https://b23.tv/test")
        self.assertEqual(payload["danmaku"], [(3.5, "听懂了")])
        self.assertEqual(payload["metadata"]["source_url"], URL + "?p=2")
        self.assertEqual(payload["metadata"]["duration_seconds"], 30)
        self.assertIn("P2 练习", payload["metadata"]["title"])
        self.assertTrue(self.session.get.call_args.args[0].endswith("?oid=222"))
        self.assertTrue(
            all(not c.kwargs["allow_redirects"] for c in self.session.get.call_args_list)
        )
        cached = self.client_api.fetch(URL + "/?p=2&spm_id_from=foo")
        self.assertTrue(cached["metadata"]["metadata"]["cached"])
        self.assertEqual(self.session.get.call_count, 3)

    def test_restrict_redirect(self):
        self.session.get.return_value = reply(status=302, location="https://invalid.example/")
        with self.assertRaises(InputValidationError):
            self.client_api.fetch("https://b23.tv/id")
        self.assertEqual(self.session.get.call_count, 1)

    def test_invalid_part_or_url(self):
        for url in (URL + "?p=0", URL + "?p=1&p=2", URL + "bad", None, 22):
            with self.subTest(url=url), self.assertRaises(InputValidationError):
                analysis_url(url)
        self.assertEqual(analysis_url(URL + "/?p=1&share_id=test"), URL)
        with self.assertRaises(BilibiliRequestError):
            select_part(DATA, URL + "?p=3")

    def test_reject_wrong_video_or_danmaku(self):
        with self.assertRaises(BilibiliRequestError):
            select_part(dict(DATA, bvid="BV1qW4y1a7fU"), URL)
        self.session.get.side_effect = [info(), reply(XML)]
        with self.assertRaisesRegex(BilibiliRequestError, "不匹配"):
            self.client_api.fetch(BV)

    def test_412_is_not_retried_or_substituted(self):
        self.session.get.return_value = reply(status=412)
        for url in (BV, URL + "?p=2"):
            with self.assertRaisesRegex(BilibiliRequestError, "视频信息.*412"):
                self.client_api.fetch(url)
        self.assertEqual(self.session.get.call_count, 1)

    def test_danmaku_rejection_and_cooldown(self):
        self.session.get.side_effect = [info(), reply({"code": -412})]
        for _ in range(2):
            with self.assertRaisesRegex(BilibiliRequestError, "弹幕.*-412"):
                self.client_api.fetch(BV)
        self.assertEqual(self.session.get.call_count, 2)

    def test_bounded_deflate(self):
        compressed = zlib.compress(XML)[2:-4]
        self.assertEqual(decode_xml(compressed, 500), XML.decode())
        with self.assertRaises(BilibiliRequestError):
            decode_xml(compressed, 10)
        with self.assertRaises(BilibiliRequestError):
            decode_xml(compressed[:-1], 500)


class SavedPartsTests(TestCase):
    def test_history_preserves_parts_and_exposes_original_bvid(self):
        first = save_video(select_part(DATA, URL))
        second = save_video(select_part(DATA, URL + "?p=2"))
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(second.to_dict()["bvid"], BV)
        self.assertEqual(second.to_dict()["url"], URL + "?p=2")
        self.assertEqual(first.duration_seconds, 20)
