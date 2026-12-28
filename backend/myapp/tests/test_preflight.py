from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from myapp.models import AnalysisTask, Video
from myapp.services.analysis import analyze_danmaku, tokenize_message
from myapp.tasks import analyze_payload


class KeywordAndFallbackTests(SimpleTestCase):
    def test_mixed_technical_terms_and_links(self):
        self.assertEqual(
            tokenize_message("Ｐｙｔｈｏｎ Python pip install C++ C# node.js for 123 https://x.test/pip"),
            ["Python", "Python", "pip", "install", "C++", "C#", "Node.js", "for"],
        )
        self.assertIn("Python", tokenize_message("学习Python循环"))
        self.assertEqual(tokenize_message("这个 视频 弹幕 666"), [])

    def test_pairs_vote_once_per_message_after_normalization(self):
        result = analyze_danmaku([(1, "Python PYTHON api"), (2, "python API")])
        self.assertEqual(result["top_words"][0], {"word": "Python", "count": 3})
        self.assertEqual(
            result["insights"]["cooccurrence"]["edges"],
            [{"source": "API", "target": "Python", "count": 2}],
        )

    @patch("myapp.services.emotion.available", return_value=True)
    def test_large_batch_retains_all_counts_and_limits_examples(self, available):
        with patch("myapp.services.emotion.infer") as infer:
            result = analyze_danmaku([(0, "Python")] * 5001, emotion_mode="fine")
        infer.assert_not_called()
        insights = result["insights"]
        self.assertIn("5,000", insights["emotion"]["warning"])
        self.assertEqual(sum(insights["sentiment"]["counts"].values()), 5001)
        self.assertEqual(result["peak_segments"][0]["count"], 5001)
        self.assertEqual(len(result["peak_segments"][0]["messages"]), 100)


@override_settings(ANALYSIS_RATE_LIMIT=100)
class RequestAndStorageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def post_analysis(self, **options):
        return self.client.post(
            "/api/v1/analyses/",
            {"url": "BV1xx411c7mD", **options},
            content_type="application/json",
        )

    @patch("myapp.views.submit_task")
    def test_bad_parameters_never_reach_queue(self, submit):
        for value in ([], {}, 5.5, True):
            with self.subTest(value=value):
                response = self.post_analysis(top_n=value)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["code"], "invalid_request")
        self.assertEqual(self.post_analysis(window_seconds=True).status_code, 400)
        submit.assert_not_called()
        self.assertFalse(AnalysisTask.objects.exists())

    @patch("myapp.views.submit_task", side_effect=RuntimeError("offline"))
    def test_queue_failure_has_completion_time(self, submit):
        response = self.post_analysis(top_n="10")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "queue_unavailable")
        task = AnalysisTask.objects.get()
        self.assertEqual(task.status, AnalysisTask.Status.FAILED)
        self.assertIsNotNone(task.completed_at)

    def test_failed_summary_preserves_previous_metadata(self):
        payload = {
            "metadata": {"bvid": "TEST", "source_url": "", "title": "原记录"},
            "danmaku": [(1, "hello")],
        }
        video, _ = analyze_payload(payload, {})
        payload["metadata"]["title"] = "新记录"
        with patch(
            "myapp.tasks.DanmakuSummary.objects.update_or_create", side_effect=RuntimeError
        ), self.assertRaises(RuntimeError):
            analyze_payload(payload, {})
        self.assertEqual(Video.objects.get(pk=video.pk).title, "原记录")
