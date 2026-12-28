"""从本地单集报告准备盲标表，用同一批 ONNX 分数评估分组阈值与弹幕规则。"""

import argparse
import json
import re
from contextlib import closing
from pathlib import Path
from zipfile import BadZipFile

from myapp.services.emotion import (
    CATEGORIES,
    GROUPS,
    METHOD,
    REVISION,
    available,
    decide,
    infer,
    normalize,
)
from openpyxl import Workbook, load_workbook
from openpyxl.utils.exceptions import InvalidFileException

HEADERS = ("弹幕原文", "人工情绪")


def prepare(reports, output):
    book = Workbook()
    sheet = book.active
    sheet.title = "人工标注"
    sheet.append(HEADERS)
    sheet.freeze_panes = "A2"
    sheet.column_dimensions["A"].width = 66
    sheet.column_dimensions["B"].width = 32
    sheet.column_dimensions["D"].width = 65
    sheet["D1"] = "可选标签"
    sheet["D2"] = "、".join(GROUPS)
    sheet["D3"] = "最多选 3 类，用顿号分隔。中性、待判断只能单选。空白不评分。"
    seen = set()
    line = 2
    for path in reports:
        with closing(load_workbook(path, read_only=True)) as source:
            if "片段弹幕" not in source:
                raise ValueError("请使用含“片段弹幕”的单集报告")
            rows = source["片段弹幕"].iter_rows(min_col=4, max_col=5, values_only=True)
            if next(rows, ()) != ("弹幕原文", "原文截短"):
                raise ValueError("无法识别片段弹幕列")
            for text, truncated in rows:
                if truncated != "否" or not isinstance(text, str):
                    continue
                key = normalize(text)
                if key and key not in seen:
                    seen.add(key)
                    cell = sheet.cell(line, 1, text)
                    cell.data_type = "s"  # Never execute a comment as an Excel formula.
                    line += 1
    if not seen:
        raise ValueError("没有可用的完整弹幕")
    with output.open("xb") as target:
        book.save(target)
    return len(seen)


def read_labels(path):
    samples = {}
    with closing(load_workbook(path, read_only=True)) as book:
        if "人工标注" not in book:
            raise ValueError("缺少人工标注工作表")
        rows = book["人工标注"].iter_rows(max_col=2)
        if tuple(c.value for c in next(rows, ())) != HEADERS:
            raise ValueError("人工标注表头不匹配")
        for line, (text, labels) in enumerate(rows, 2):
            if labels.value is None:
                continue
            if text.data_type != "s" or labels.data_type != "s":
                raise ValueError(f"第 {line} 行的原文和标签须为文本")
            key = normalize(text.value)
            if not key or key in samples:
                raise ValueError(f"第 {line} 行原文为空或重复")
            tags = [t.strip() for t in re.split("[、,，]", labels.value)]
            if (
                len(tags) > 3
                or len(set(tags)) != len(tags)
                or not set(tags).issubset(CATEGORIES)
                or (len(tags) > 1 and not set(tags).issubset(GROUPS))
            ):
                raise ValueError(f"第 {line} 行标签无效，请检查名称、数量和互斥标签")
            samples[key] = (line, set(tags))
    if not samples:
        raise ValueError("请先填写人工情绪列")
    return samples


def metrics(tp, expected, predicted):
    return {
        "support": expected,
        "predicted": predicted,
        "precision": tp / predicted if predicted else 0,
        "recall": tp / expected if expected else 0,
        "f1": 2 * tp / (expected + predicted) if expected + predicted else 0,
    }


def evaluate(samples, predictions):
    per_label = {}
    totals = [0, 0, 0]
    for label in CATEGORIES:
        truth = {key for key, (_, tags) in samples.items() if label in tags}
        hits = {key for key, tags in predictions.items() if label in tags}
        counts = (len(truth & hits), len(truth), len(hits))
        per_label[label] = metrics(*counts)
        if label in GROUPS:
            totals = [a + b for a, b in zip(totals, counts, strict=True)]
    f1s = [per_label[k]["f1"] for k in GROUPS if per_label[k]["support"]]
    errors = [line for key, (line, tags) in samples.items() if tags != predictions[key]]
    return {
        "exact_match": 1 - len(errors) / len(samples),
        "undecided_rate": per_label["待判断"]["predicted"] / len(samples),
        "emotion_micro": metrics(*totals),
        "emotion_macro_f1": sum(f1s) / len(f1s) if f1s else None,
        "per_label": per_label,
        "mismatch_rows": errors,
    }


def score(path):
    samples = read_labels(path)
    if not available():
        raise ValueError("请先安装本地情绪模型与依赖，详见 docs/emotions.md")
    scores, thresholds = infer(sorted(samples, key=lambda s: (len(s), s)))
    report = {"method": METHOD, "revision": REVISION, "samples": len(samples)}
    for use_rules, name in [(False, "thresholds_only"), (True, "with_rules")]:
        predictions = {
            key: set(decide(scores[key], thresholds, key, use_rules)[0]) for key in samples
        }
        report[name] = evaluate(samples, predictions)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("prepare", help="从单集 Excel 生成空白标注表")
    create.add_argument("output", type=Path)
    create.add_argument("reports", nargs="+", type=Path)
    commands.add_parser("score", help="评估标注表并输出 JSON").add_argument("labels", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            print(f"已准备 {prepare(args.reports, args.output)} 条去重弹幕")
        else:
            print(json.dumps(score(args.labels), ensure_ascii=False, indent=2))
    except FileExistsError:
        parser.error("输出文件已存在，请换用新文件名")
    except (BadZipFile, InvalidFileException, OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
