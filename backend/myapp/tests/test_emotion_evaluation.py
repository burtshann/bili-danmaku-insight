from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from evaluate_emotions import HEADERS, evaluate, prepare, read_labels, score
from openpyxl import Workbook, load_workbook

from myapp.services.emotion import METHOD


class EvaluationTest(SimpleTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.labels = Path(folder.name) / "labels.xlsx"

    @patch("evaluate_emotions.available", return_value=True)
    @patch("evaluate_emotions.infer")
    def test_blind_annotation_roundtrip(self, infer, _):
        report = self.labels.with_name("single.xlsx")
        book = Workbook()
        sheet = book.active
        sheet.title = "片段弹幕"
        sheet.append([None, None, None, "弹幕原文", "原文截短", "情绪"])
        for text, cut in [
            ("=2+2", "否"),
            ("Ａ", "否"),
            ("a", "否"),
            ("太长", "是"),
            ("泪目", "否"),
        ]:
            sheet.append([None, None, None, text, cut, "预测结果"])
            sheet.cell(sheet.max_row, 4).data_type = "s"
        book.save(report)
        self.assertEqual(prepare([report, report], self.labels), 3)
        with self.assertRaises(FileExistsError):
            prepare([report], self.labels)
        book = load_workbook(self.labels)
        sheet = book.active
        self.assertEqual(sheet["A2"].data_type, "s")
        self.assertEqual(sheet["A2"].value, "=2+2")
        self.assertIsNone(sheet["B2"].value)
        self.assertNotIn("预测结果", str(list(sheet.values)))
        sheet["B2"] = "中性"
        sheet["B4"] = "感动"
        book.save(self.labels)
        book.close()
        infer.return_value = ({"=2+2": {"neutral": 0.9}, "泪目": {"neutral": 0.9}}, {})
        result = score(self.labels)
        infer.assert_called_once_with(["泪目", "=2+2"])
        self.assertEqual(result["method"], METHOD)
        self.assertEqual(result["samples"], 2)
        self.assertEqual(result["thresholds_only"]["mismatch_rows"], [4])
        self.assertEqual(result["with_rules"]["exact_match"], 1)
        self.assertNotIn("泪目", str(result))

    def test_validation(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "人工标注"
        sheet.append(HEADERS)
        sheet.append(["打卡", None])
        book.save(self.labels)
        with self.assertRaisesRegex(ValueError, "先填写"):
            read_labels(self.labels)
        for tags in ("中性、感动", "待判断,中性", "困惑，困惑", "开心", "欢乐,困惑,感动,悲伤"):
            with self.subTest(tags=tags):
                sheet["B2"] = tags
                book.save(self.labels)
                with self.assertRaisesRegex(ValueError, "第 2 行"):
                    read_labels(self.labels)
        sheet["B2"] = "欢乐、悲伤"
        sheet.append([" 打卡 ", "中性"])
        book.save(self.labels)
        with self.assertRaisesRegex(ValueError, "第 3 行"):
            read_labels(self.labels)

    def test_multilabel_metrics_and_abstentions(self):
        samples = {"a": (2, {"欢乐", "赞叹"}), "b": (3, {"欢乐"}), "c": (4, {"中性"})}
        predictions = {"a": {"欢乐", "震惊"}, "b": {"待判断"}, "c": {"中性"}}
        result = evaluate(samples, predictions)
        self.assertAlmostEqual(result["exact_match"], 1 / 3)
        self.assertAlmostEqual(result["undecided_rate"], 1 / 3)
        self.assertEqual(result["emotion_micro"]["precision"], 1 / 2)
        self.assertEqual(result["emotion_micro"]["recall"], 1 / 3)
        self.assertEqual(result["emotion_micro"]["f1"], 2 / 5)
        self.assertAlmostEqual(result["emotion_macro_f1"], 1 / 3)
        self.assertEqual(result["per_label"]["震惊"]["support"], 0)
        self.assertIsNone(evaluate({"a": (2, {"中性"})}, {"a": {"中性"}})["emotion_macro_f1"])
