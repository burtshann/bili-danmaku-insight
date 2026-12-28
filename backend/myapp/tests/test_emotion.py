from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from openpyxl import load_workbook

from myapp.services.analysis import analyze_danmaku
from myapp.services.comparison import compare, comparison_xlsx
from myapp.services.emotion import CATEGORIES, decide
from myapp.services.export import create_excel_export
from myapp.tasks import analyze_payload


def predictions(texts):
    return {s: {"neutral": 0.9} for s in texts}, {"neutral": 0.5}


class EmotionTest(SimpleTestCase):
    def test_neutral_and_uncertainty_are_distinct(self):
        self.assertEqual(decide({"neutral": 0.2}, {}, "短句")[0], ["待判断"])
        self.assertEqual(decide({"neutral": 0.9}, {}, "打卡")[0], ["中性"])
        self.assertEqual(
            decide({"amusement": 0.95}, {"amusement": 0.2}, "一点也不好笑")[0], ["待判断"]
        )

    def test_supplement_and_multilabel(self):
        result, added = decide({"neutral": 0.85}, {}, "又心疼又好笑")
        self.assertEqual(set(result), {"悲伤", "欢乐"})
        self.assertEqual(added, result)
        self.assertEqual(
            decide(
                {"amusement": 0.86, "joy": 0.81, "surprise": 0.75},
                {"amusement": 0.3, "joy": 0.3, "surprise": 0.2},
                "例子",
            ),
            (["欢乐", "震惊"], []),
        )

    def test_feedback_does_not_imply_praise_or_a_specific_negative_emotion(self):
        scores = {"admiration": 0.51, "neutral": 0.39}
        thresholds = {"admiration": 0.4}
        for text in ("运镜 太快 有点头晕", "转场 太快了", "老师讲得太快了", "镜头太晃"):
            with self.subTest(text=text):
                self.assertEqual(decide(scores, thresholds, text), (["待判断"], []))
                self.assertEqual(decide(scores, thresholds, text, False)[0], ["赞叹"])
        self.assertEqual(decide({"neutral": 0.8}, {}, "声音 太小")[0], ["待判断"])
        self.assertEqual(decide(scores, thresholds, "运镜太快了，听不懂")[0], ["困惑"])
        self.assertEqual(decide({"amusement": 0.8}, {"amusement": 0.3}, "不 好笑")[0], ["待判断"])
        for text in ("手速太快了", "镜头并不太晃", "镜头太晃，但配乐封神"):
            self.assertEqual(decide(scores, thresholds, text)[0], ["赞叹"])

    @patch("myapp.services.emotion.available", return_value=True)
    @patch("myapp.services.emotion.infer", side_effect=predictions)
    def test_questions_without_punctuation_do_not_force_confusion(self, *_):
        texts = [
            "这里海拔多少",
            "星空拍了多久",
            "这是哪里呀",
            "Python 怎么安装",
            "没多少",
            "没过多久",
            "不知道",
            "听不懂",
        ]
        report = analyze_danmaku(list(enumerate(texts)), emotion_mode="fine", window_seconds=10)
        messages = report["peak_segments"][0]["messages"]
        self.assertEqual([m["text"] for m in messages if "提问" in m["behaviors"]], texts[:4])
        self.assertTrue(all(m["emotions"] == ["中性"] for m in messages[:4]))

    @patch("myapp.services.emotion.available", return_value=True)
    @patch("myapp.services.emotion.infer", side_effect=predictions)
    def test_repetition_is_local_normalized_and_independent_of_bin_boundaries(self, *_):
        items = [
            (19, "a"),
            (1, "Ａ"),
            (10, " A "),
            (11, "a"),
            (30, "a"),
            (1, "b"),
            (20, "b"),
            (40, "b"),
            (3, "c"),
            (3, "c"),
            (13.001, "c"),
        ]
        result = analyze_danmaku(items, emotion_mode="fine", bucket_seconds=5, window_seconds=60)
        fine = result["insights"]["emotion"]
        self.assertEqual(fine["behaviors"]["复读"], 4)
        self.assertEqual(fine["repeat_window_seconds"], 10)
        self.assertEqual(
            [m["time"] for m in result["peak_segments"][0]["messages"] if "复读" in m["behaviors"]],
            [1, 10, 11, 19],
        )

    @patch("myapp.services.emotion.infer", side_effect=predictions)
    @patch("myapp.services.emotion.available", return_value=True)
    def test_counts_heatmap_actions_and_peak_alignment(self, _, infer):
        data = [(16, "泪目"), (2, "打卡"), (1, "打卡"), (1, "打卡"), (2, "又心疼又好笑")]
        report = analyze_danmaku(data, duration_seconds=42, emotion_mode="fine")
        fine = report["insights"]["emotion"]
        self.assertEqual(len(infer.call_args.args[0]), 3)
        self.assertEqual(fine["behaviors"]["复读"], 3)
        self.assertEqual(fine["behaviors"]["打卡"], 3)
        self.assertEqual(fine["counts"]["感动"], 1)
        self.assertEqual(fine["multi"], 1)
        self.assertEqual(len(fine["series"]), 5)
        for k in CATEGORIES:
            self.assertEqual(fine["counts"][k], sum(r["counts"][k] for r in fine["series"]))
        peak = report["peak_segments"][0]
        self.assertEqual(peak["emotions"]["欢乐"], 1)
        self.assertEqual(peak["messages"][-1]["emotions"], ["欢乐", "悲伤"])
        self.assertEqual(peak["messages"][0]["behaviors"], ["打卡", "复读"])

    @patch("myapp.services.emotion.infer", side_effect=RuntimeError("internal"))
    @patch("myapp.services.emotion.available", return_value=True)
    def test_model_failure_is_disclosed(self, _, infer):
        data = [(1, "哈哈")]
        report = analyze_danmaku(data, emotion_mode="fine")
        self.assertIn("运行失败", report["insights"]["emotion"]["warning"])
        self.assertNotIn("emotions", report["peak_segments"][0]["messages"][0])
        self.assertEqual(report["insights"]["sentiment"]["counts"]["positive"], 1)
        self.assertNotIn("emotion", analyze_danmaku(data)["insights"])
        infer.assert_called_once()

    @patch("myapp.services.emotion.available", return_value=False)
    def test_uninstalled_model_is_safe(self, _):
        report = analyze_danmaku([(2, "太强了")], emotion_mode="fine")
        self.assertIn("未安装", report["insights"]["emotion"]["warning"])

    @patch("myapp.services.emotion.available", return_value=True)
    @patch("myapp.services.emotion.infer", side_effect=predictions)
    def test_long_video_bounded_bins(self, *_):
        report = analyze_danmaku([(0, "a"), (7200, "b")], emotion_mode="fine")
        self.assertLessEqual(len(report["insights"]["emotion"]["series"]), 120)


@override_settings(ANALYSIS_RATE_LIMIT=100)
class EmotionApiTest(TestCase):
    def test_bad_mode(self):
        self.assertEqual(
            self.client.post(
                "/api/v1/analyses/local/", {"example": "1", "emotion_mode": "other"}
            ).status_code,
            400,
        )

    @patch("myapp.services.emotion.available", return_value=True)
    @patch("myapp.services.emotion.infer", side_effect=predictions)
    def test_compare_and_excel(self, *_):
        videos = []
        for i, mode in enumerate(["fine", "fine", "rules"]):
            v, _ = analyze_payload(
                {
                    "metadata": {
                        "bvid": f"TEST-{i}",
                        "title": str(i),
                        "source_url": "",
                        "duration_seconds": 15,
                    },
                    "danmaku": [(1, "泪目"), (2, "打卡")],
                },
                {"emotion_mode": mode},
            )
            videos.append(v)
        ids = [v.pk for v in videos]
        report = compare(ids[:2])
        self.assertEqual(report["overall"]["fine"]["counts"]["感动"], 2)
        self.assertIsNone(compare(ids)["overall"]["fine"])
        workbook = load_workbook(BytesIO(comparison_xlsx(report)))
        self.assertIn("细粒度对比", workbook.sheetnames)
        workbook.close()
        with TemporaryDirectory() as folder, override_settings(DOWNLOAD_ROOT=folder):
            video = videos[0]
            saved = create_excel_export(video, video.danmaku_summary)
            workbook = load_workbook(Path(folder) / saved["file_name"])
            self.assertEqual(len(workbook.sheetnames), 11)
            self.assertEqual(workbook["片段弹幕"]["H2"].value, "感动")
            self.assertEqual(workbook["片段弹幕"]["I2"].value, "感动")
            workbook.close()

    @patch("myapp.services.emotion.available", return_value=True)
    @patch("myapp.services.emotion.infer", side_effect=predictions)
    def test_old_and_new_reports_remain_readable_without_mixing_methods(self, *_):
        videos = []
        for i in range(2):
            video, _ = analyze_payload(
                {
                    "metadata": {"bvid": f"V-{i}", "title": "示例", "source_url": ""},
                    "danmaku": [(1, "声音太小")],
                },
                {"emotion_mode": "fine"},
            )
            videos.append(video)
        old = videos[0].danmaku_summary
        fine = old.insights["emotion"]
        fine["method"] = "mmbert-zh-dm-v1"
        del fine["repeat_window_seconds"]
        del old.peak_segments[0]["messages"][0]["review_reason"]
        old.save()
        report = compare([v.pk for v in videos])
        self.assertIsNone(report["overall"]["fine"])
        workbook = load_workbook(BytesIO(comparison_xlsx(report)))
        rows = list(workbook["细粒度对比"].values)[1:]
        self.assertEqual({row[6] for row in rows}, {"mmbert-zh-dm-v1", "mmbert-zh-dm-v2"})
        self.assertNotIn("合计", {row[0] for row in rows})
        workbook.close()
        with TemporaryDirectory() as folder, override_settings(DOWNLOAD_ROOT=folder):
            for i, video in enumerate(videos):
                export = create_excel_export(video, video.danmaku_summary)
                workbook = load_workbook(Path(folder) / export["file_name"])
                reason = workbook["片段弹幕"]["L2"].value
                if i:
                    self.assertIn("具体情绪不明确", reason)
                else:
                    self.assertIsNone(reason)
                workbook.close()
