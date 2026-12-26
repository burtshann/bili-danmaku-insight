import json
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase, override_settings
from openpyxl import load_workbook

from myapp.models import AnalysisTask, DanmakuSummary, Video
from myapp.services.analysis import analyze_danmaku
from myapp.services.bilibili import BilibiliRequestError, parse_danmaku_xml
from myapp.services.insights import LABELS, classify, cooccurrence
from myapp.services.local_input import example
from myapp.tasks import execute_task


class InsightRulesTests(SimpleTestCase):
    def test_sentiment_phrases(self):
        phrases = {
            "positive": ["运镜太丝滑了！", "很不错", "ＹＹＤＳ", "并不难看", "不是不喜欢", "👍"],
            "neutral": ["2026 年打卡", "画面好看，但是音乐太吵", "？", ""],
            "negative": ["真的不太喜欢", "一点也不好看", "看不懂", "太吵了", "好失望", "难听"],
        }
        for expected, lines in phrases.items():
            for line in lines:
                with self.subTest(line=line):
                    self.assertEqual(classify(line), expected)

    def test_empty_result(self):
        result = analyze_danmaku([])
        self.assertEqual(result["insights"]["sentiment"]["counts"], dict.fromkeys(LABELS, 0))
        self.assertEqual(result["insights"]["cooccurrence"]["nodes"], [])
        self.assertEqual(result["peak_segments"], [])

    def test_timeline_aligns_and_preserves_empty_periods(self):
        items = [(10.1, "喜欢"), (10.2, "讨厌"), (30, "打卡"), (0, "爱了")]
        result = analyze_danmaku(items, duration_seconds=30)
        sentiment = result["insights"]["sentiment"]
        self.assertEqual(sentiment["counts"], {"positive": 2, "neutral": 1, "negative": 1})
        self.assertEqual([d["positive"] for d in sentiment["series"]], [1, 1, 0, 0])
        for a, b in zip(result["timeline"], sentiment["series"], strict=True):
            self.assertEqual((a["start"], a["end"]), (b["start"], b["end"]))
            self.assertEqual(a["count"], sum(b[k] for k in LABELS))

    def test_peak_start_is_not_rounded_and_end_is_exclusive(self):
        rows = [(4.125, "边界"), (1.125, "喜欢"), (4.1249, "好评"), (1.125, "差评")]
        peaks = analyze_danmaku(rows, window_seconds=3)["peak_segments"]
        self.assertEqual([p["count"] for p in peaks], [3, 1])
        self.assertEqual([m["text"] for m in peaks[0]["messages"]], ["喜欢", "差评", "好评"])
        self.assertEqual(peaks[1]["messages"][0]["text"], "边界")
        for p in peaks:
            self.assertEqual(p["count"], len(p["messages"]))
            self.assertEqual(
                Counter(m["sentiment"] for m in p["messages"]), Counter(p["sentiment"])
            )

    def test_peak_storage_is_bounded_but_counts_are_complete(self):
        rows = [(0.1, "喜欢" + "x" * 550)] * 105
        p = analyze_danmaku(rows)["peak_segments"][0]
        self.assertEqual(p["sentiment"]["positive"], 105)
        self.assertEqual(len(p["messages"]), 100)
        self.assertEqual(len(p["messages"][0]["text"]), 500)
        self.assertTrue(p["messages"][0]["truncated"])

    def test_cooccurrence_deduplicates_and_obeys_vocabulary(self):
        graph = cooccurrence(
            [["甲", "乙", "甲", "丙"], ["乙", "甲"], ["丁"], ["乙"]],
            [{"word": w} for w in ("甲", "乙", "丁")],
        )
        self.assertEqual(graph["pair_count"], 1)
        self.assertEqual(graph["edges"], [{"source": "乙", "target": "甲", "count": 2}])
        self.assertEqual(graph["nodes"], [{"name": "乙", "count": 3}, {"name": "甲", "count": 2}])

    def test_cooccurrence_limit_keeps_pair_total(self):
        words = list("ABCDEFGHIJ")
        graph = cooccurrence([words], [{"word": w} for w in words])
        self.assertEqual(graph["pair_count"], 45)
        self.assertEqual(len(graph["edges"]), 30)

    def test_invalid_timestamps_and_doctype(self):
        self.assertEqual(
            parse_danmaku_xml(
                '<i><d p="nan">a</d><d p="inf">b</d><d p="-1">c</d><d p="0">d</d></i>'
            ),
            [(0, "d")],
        )
        with self.assertRaises(BilibiliRequestError):
            parse_danmaku_xml("<!DOCTYPE i><i/>")


@override_settings(ANALYSIS_RATE_LIMIT=100)
class LocalAPIIntegrationTests(TestCase):
    url = "/api/v1/analyses/local/"

    def setUp(self):
        cache.clear()

    def tearDown(self):
        cache.clear()

    @patch("myapp.tasks.BilibiliClient.fetch", side_effect=AssertionError("unexpected network"))
    def test_demo_is_isolated_and_restored_from_history(self, fetch):
        response = self.client.post(
            self.url, {"example": "1", "peak_count": 3, "bucket_seconds": 30}
        )
        self.assertEqual(response.status_code, 200)
        item = response.json()
        self.assertEqual(item["video"]["metadata"]["local"], "demo")
        self.assertEqual(item["analysis"]["total_danmaku"], len(example()["danmaku"]))
        self.assertEqual(len(item["analysis"]["peak_segments"]), 3)
        self.assertEqual(len(item["analysis"]["insights"]["sentiment"]["series"]), 10)
        history = self.client.get("/api/v1/analyses/history/?compact=1").json()
        self.assertEqual(history["items"][0]["analysis"], {"total_danmaku": 374})
        detail = self.client.get(f"/api/v1/analyses/{item['video']['id']}/")
        self.assertEqual(item, detail.json())
        fetch.assert_not_called()

    def test_upload_validation_and_csrf(self):
        self.assertEqual(
            Client(enforce_csrf_checks=True).post(self.url, {"example": "1"}).status_code, 403
        )
        for raw in [
            b"",
            b"<i/>",
            b"<i>",
            b"\xff",
            b"x" * (2 * 1024 * 1024 + 1),
            b"<!DOCTYPE i><i/>",
        ]:
            response = self.client.post(self.url, {"xml": SimpleUploadedFile("a.xml", raw)})
            self.assertEqual(response.status_code, 400)
        self.assertFalse(Video.objects.exists())
        self.assertEqual(
            self.client.post(self.url, {"example": "1", "peak_count": 11}).status_code, 400
        )

    def test_xml_and_excel_roundtrip(self):
        xml = '<i><d p="0.4,1">=2+2</d><d p="1">雪山 云海 好看</d><d p="2">云海 雪山 太吵</d></i>'
        data = self.client.post(
            self.url, {"xml": SimpleUploadedFile("相册.xml", xml.encode())}
        ).json()
        self.assertEqual(
            data["analysis"]["insights"]["sentiment"]["counts"], dict.fromkeys(LABELS, 1)
        )
        with tempfile.TemporaryDirectory() as folder, override_settings(DOWNLOAD_ROOT=folder):
            response = self.client.post(
                "/api/v1/exports/",
                json.dumps({"video_id": data["video"]["id"]}),
                content_type="application/json",
            )
            workbook = load_workbook(Path(folder) / response.json()["export"]["file_name"])
            self.assertEqual(len(workbook.sheetnames), 8)
            self.assertEqual(workbook["片段弹幕"]["D2"].data_type, "s")
            self.assertEqual(workbook["片段弹幕"]["D2"].value, "=2+2")
            self.assertEqual(workbook["情绪趋势"]["F2"].value, 3)
            self.assertEqual(workbook["关键词共现"]["C2"].value, 2)
            self.assertAlmostEqual(sum(c.value for c in workbook["情感占比"]["C"][1:]), 1)
            workbook.close()

    def test_old_history_still_exports_four_sheets(self):
        video = Video.objects.create(
            bvid="BV1xx411c7mD", source_url="https://www.bilibili.com/video/BV1xx411c7mD"
        )
        DanmakuSummary.objects.create(video=video)
        with tempfile.TemporaryDirectory() as folder, override_settings(DOWNLOAD_ROOT=folder):
            response = self.client.post(
                "/api/v1/exports/", data={"video_id": video.pk}, content_type="application/json"
            )
            w = load_workbook(Path(folder) / response.json()["export"]["file_name"])
            self.assertEqual(len(w.sheetnames), 4)
            w.close()

    @patch("myapp.tasks.BilibiliClient.fetch")
    def test_online_task_persists_insights(self, fetch):
        payload = example()
        payload["metadata"].update(bvid="BV1xx411c7mD", metadata={})
        fetch.return_value = payload
        task = AnalysisTask.objects.create(
            kind="analysis", source_url="https://www.bilibili.com/video/BV1xx411c7mD"
        )
        execute_task(task.pk)
        task.refresh_from_db()
        self.assertEqual(task.status, "success")
        self.assertEqual(task.result["analysis"]["insights"], DanmakuSummary.objects.get().insights)
        self.assertTrue(task.result["analysis"]["peak_segments"][0]["messages"])
