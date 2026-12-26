from io import BytesIO
from unittest.mock import Mock, patch

from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from openpyxl import load_workbook

from myapp.models import DanmakuSummary
from myapp.services.bilibili import BilibiliClient
from myapp.tasks import analyze_payload

from .test_video_links import BV, DATA, URL, XML, info, reply


@override_settings(
    ANALYSIS_RATE_LIMIT=100,
    CACHES={
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "phase2-test",
        }
    },
)
class CompareTests(TestCase):
    endpoint = "/api/v1/comparisons/"

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.ids = []
        for i, (bvid, seconds, texts) in enumerate(
            [(BV, 60, ["太棒了", "好看"]), ("BV1qW4y1a7fU", 180, ["测试词语"] * 6)]
        ):
            video, _ = analyze_payload(
                {
                    "metadata": {
                        "bvid": bvid,
                        "title": "=test" if not i else "视频2",
                        "source_url": f"https://www.bilibili.com/video/{bvid}",
                        "duration_seconds": seconds,
                        "metadata": {"page": 1, "views": 500},
                    },
                    "danmaku": list(enumerate(texts)),
                },
                {},
            )
            self.ids.append(video.pk)

    def submit(self, **options):
        return self.client.post(
            self.endpoint, {"ids": self.ids, **options}, content_type="application/json"
        )

    def test_history_comparison_requires_no_remote_calls(self):
        with patch("myapp.services.bilibili.BilibiliClient.fetch", side_effect=AssertionError):
            result = self.submit(ids=self.ids[::-1]).json()
        self.assertEqual([r["id"] for r in result["rows"]], self.ids[::-1])
        self.assertEqual(result["overall"]["total"], 8)
        self.assertEqual(result["overall"]["seconds"], 240)
        self.assertEqual(sum(result["overall"]["counts"].values()), 8)
        self.assertNotIn("views", result["overall"])

    def test_weighted_rate_and_unknown_duration(self):
        second = DanmakuSummary.objects.get(video_id=self.ids[1]).video
        second.duration_seconds = 540
        second.save()
        report = self.submit().json()
        self.assertEqual(report["overall"]["per_minute"], 0.8)
        self.assertEqual(report["rows"][1]["per_minute"], 0.67)
        second.duration_seconds = 0
        second.save()
        self.assertIsNone(self.submit().json()["overall"]["per_minute"])

    def test_missing_duplicate_over_limit_or_bad_type(self):
        for ids in (
            None,
            {},
            [],
            self.ids[:1],
            self.ids * 2,
            list(range(1, 8)),
            [True, 2],
            [self.ids[0], 100000],
            ["1", 2],
        ):
            with self.subTest(ids=ids):
                self.assertEqual(self.submit(ids=ids).status_code, 400)

    def test_legacy_summary_does_not_silently_count_as_neutral(self):
        DanmakuSummary.objects.filter(video_id=self.ids[0]).update(insights={})
        response = self.submit()
        self.assertEqual(response.status_code, 400)
        self.assertIn("重新分析", response.json()["error"])

    def test_excel_round_trip_and_revision_guard(self):
        versions = [r["updated_at"] for r in self.submit().json()["rows"]]
        response = self.submit(export=True, versions=versions)
        self.assertEqual(response.status_code, 200)
        book = load_workbook(BytesIO(response.content))
        self.assertEqual(book.sheetnames, ["选中项汇总", "逐项对比", "高频词"])
        self.assertEqual(book.worksheets[0]["B2"].value, 8)
        self.assertEqual(book.worksheets[1]["C2"].data_type, "s")
        self.assertEqual(book.worksheets[1].max_row, 3)
        book.close()
        DanmakuSummary.objects.get(video_id=self.ids[0]).save()
        self.assertEqual(self.submit(export=True, versions=versions).status_code, 409)

    def test_catalog_and_comparison_protected_by_csrf(self):
        for url in (self.endpoint, "/api/v1/videos/parts/"):
            self.assertEqual(Client(enforce_csrf_checks=True).post(url, {}).status_code, 403)

    def test_parts_only_fetch_metadata_and_reuse_for_analysis(self):
        session = Mock()
        session.get.side_effect = [info(), reply(XML)]
        with patch("myapp.services.bilibili.build_session", return_value=session):
            data = self.client.post(
                "/api/v1/videos/parts/", {"url": URL + "?p=2"}, content_type="application/json"
            ).json()
            self.assertEqual(data["current"], 2)
            self.assertEqual([r["url"] for r in data["parts"]], [URL, URL + "?p=2"])
            self.assertEqual(session.get.call_count, 1)
            item = BilibiliClient().fetch(data["parts"][1]["url"])
        self.assertEqual(item["metadata"]["metadata"]["part_title"], "练习")
        self.assertEqual(session.get.call_count, 2)
        self.assertTrue(session.get.call_args.args[0].endswith("oid=222"))

    def test_malformed_catalog(self):
        with patch(
            "myapp.services.bilibili.BilibiliClient.video_info",
            return_value=dict(DATA, pages=DATA["pages"] * 2),
        ):
            r = self.client.post(
                "/api/v1/videos/parts/", {"url": BV}, content_type="application/json"
            )
        self.assertEqual(r.status_code, 502)

    def test_non_bili_link_rejected_before_request(self):
        with patch("myapp.services.bilibili.BilibiliClient.request", side_effect=AssertionError):
            r = self.client.post(
                "/api/v1/videos/parts/",
                {"url": "https://example.com"},
                content_type="application/json",
            )
        self.assertEqual(r.status_code, 400)
