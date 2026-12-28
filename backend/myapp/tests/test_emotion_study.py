import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase
from emotion_study import (
    SHARED,
    Sample,
    audit,
    calibrate,
    check_split,
    neighbor,
    read_study,
    report,
)
from openpyxl import load_workbook
from sample_emotions import main, sample


class EmotionStudyTest(SimpleTestCase):
    def test_timestamped_neighbors_and_balanced_sampling(self):
        videos = [
            ("dev", "one", [(5, "A"), (0, "hello"), (10, "世界"), (11, "@别人"), (12, "AA")]),
            ("dev", "two", [(2, "HELLO"), (3, "12345678"), (5, "另一个")]),
            ("test", "three", [(0, "ａ"), (1, "B"), (7, "C")]),
        ]
        data = sample(videos)
        self.assertEqual(data, sample(videos))
        by_text = {r[0].casefold(): r for r in data}
        self.assertEqual(len(data), 6)
        self.assertEqual(set(by_text), {"hello", "世界", "aa", "另一个", "b", "c"})
        self.assertEqual(by_text["世界"][5:], ("A", ""))
        self.assertEqual(by_text["c"][5:], ("", ""))
        self.assertNotIn("@别人", str(data))
        self.assertNotIn("12345678", str(data))
        self.assertEqual(len(sample(videos, size=4)), 4)
        with self.assertRaisesRegex(ValueError, "唯一"):
            sample([videos[0], videos[0]])

    def test_workbook_supports_blind_audit_and_then_labels(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "study.xlsx"
            args = ["sample_emotions.py", str(target)]
            for split, text in [("dev", "=1+2"), ("test", "这里海拔多少")]:
                path = root / (split + ".xml")
                path.write_text(f'<i><d p="0.7">{text}</d></i>', encoding="utf-8")
                args.extend(["--" + split, str(path)])
            with patch("sys.argv", args), patch("builtins.print"):
                main()
            self.assertEqual(read_study(target, blind=True)[0].text, "=1+2")
            with self.assertRaisesRegex(ValueError, "请先填写"):
                read_study(target)
            book = load_workbook(target)
            sheet = book.active
            self.assertEqual(sheet["A2"].data_type, "s")
            sheet["B2"] = "待判断"
            sheet["B3"] = "中性"
            book.save(target)
            book.close()
            self.assertEqual(read_study(target)[1].labels, {"中性"})

    def test_boundaries_and_leakage_guards(self):
        lines = [
            {"Dialogue_ID": "a", "Utterance": "前文"},
            {"Dialogue_ID": "b", "Utterance": "其他"},
        ]
        self.assertEqual(neighbor(lines, "a", 0), "前文")
        self.assertEqual(neighbor(lines, "a", 1), "")
        self.assertEqual(neighbor(lines, "a", -1), "")
        dev = Sample("x", "A", "dev")
        for test in [Sample("y", "A", "test"), Sample("x", "B", "test")]:
            with self.assertRaises(ValueError):
                check_split([dev, test])
        with self.assertRaises(ValueError):
            calibrate([Sample("x", "A", "test")], {}, {})

    def test_threshold_uses_dev_only_and_keeps_defaults_on_ties(self):
        dev = [
            Sample(str(i), "A", "dev", labels=frozenset(["恐惧" if i < 10 else "中性"]))
            for i in range(20)
        ]
        scores = {r.text: {"fear": 0.8 if i < 10 else 0.45} for i, r in enumerate(dev)}
        defaults = {"fear": 0.4}
        self.assertEqual(calibrate(dev, scores, defaults), {"恐惧": 0.5})
        self.assertEqual(calibrate(dev, scores, {"fear": 0.6}), {"恐惧": None})
        self.assertEqual(calibrate(dev[:-1], scores, defaults), {})
        self.assertEqual(defaults, {"fear": 0.4})

    def test_shared_comparison_and_context_use_target_rules_only(self):
        rows = [
            Sample("dev", "A", "dev", labels=frozenset(["中性"])),
            Sample("打卡", "B", "test", "笑死", "", labels=frozenset(["中性"])),
            Sample("泪目", "B", "test", labels=frozenset(["感动"])),
        ]
        scores = {r.text: {"neutral": 0.9} for r in rows}
        scores[rows[1].contextual()] = {"neutral": 0.9}
        self.assertEqual(audit(rows, scores, {}, None)["changed"], 0)
        scores[rows[1].contextual()] = {"fear": 0.8}
        self.assertEqual(audit(rows, scores, {"fear": 0.4}, None)["changed"], 1)
        scores["打卡"].update(
            dict.fromkeys(
                [
                    "joy",
                    "amusement",
                    "excitement",
                    "surprise",
                    "anger",
                    "annoyance",
                    "fear",
                    "nervousness",
                    "sadness",
                    "grief",
                    "remorse",
                ],
                0,
            )
        )
        six = {"打卡": {**dict.fromkeys(SHARED, 0), "happy": 0.8}}
        result = report(rows, scores, {"fear": 0.4}, six)
        self.assertEqual(result["shared_top1"]["samples"], 1)
        self.assertEqual(result["shared_top1"]["onnx"]["accuracy"], 1)
        self.assertEqual(result["shared_top1"]["chinese_bert"]["confusion"]["中性"]["欢乐"], 1)
        self.assertEqual(result["current"]["exact_match"], 1)
        self.assertNotIn("打卡", json.dumps(result, ensure_ascii=False))
