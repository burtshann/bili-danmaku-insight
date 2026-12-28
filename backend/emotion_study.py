"""Offline, source-disjoint emotion calibration and context experiments."""

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile

from evaluate_emotions import HEADERS, evaluate, read_labels
from myapp.services.emotion import GROUPS, METHOD, REVISION, decide, infer, normalize
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

SEED = 110
SHARED = {
    "happy": "欢乐",
    "surprise": "震惊",
    "angry": "愤怒",
    "fear": "恐惧",
    "sad": "悲伤",
    "neutral": "中性",
}
CPED = {
    "happy": "欢乐",
    "astonished": "震惊",
    "anger": "愤怒",
    "fear": "恐惧",
    "sadness": "悲伤",
    "neutral": "中性",
}
COLUMNS = (*HEADERS, "分组", "视频", "播放秒", "上一条", "下一条")


@dataclass(frozen=True)
class Sample:
    text: str
    source: str
    split: str
    before: str = ""
    after: str = ""
    seconds: float | None = None
    labels: frozenset = frozenset()

    def contextual(self):
        # Put the target first to preserve it under tokenizer truncation.
        if not (self.before or self.after):
            return self.text
        return f"{self.text}。上文：{self.before[:32]}。下文：{self.after[:32]}"


def check_split(rows):
    sources, texts = {}, set()
    for row in rows:
        if not row.source or row.split not in ("dev", "test"):
            raise ValueError("需要有效的视频标识和 dev/test 分组")
        if sources.setdefault(row.source, row.split) != row.split:
            raise ValueError("同一视频不能跨分组")
        if row.text in texts:
            raise ValueError("请去除规范化后重复的原文")
        texts.add(row.text)
    if set(sources.values()) != {"dev", "test"}:
        raise ValueError("开发集和测试集都需要样本")


def neighbor(data, dialogue, j):
    if 0 <= j < len(data) and data[j]["Dialogue_ID"] == dialogue:
        return normalize(data[j]["Utterance"])
    return ""


def cped_rows(folder, per_class=100):
    """Sample the six overlapping classes, keeping complete dialogue boundaries."""
    rng = random.Random(SEED)
    rows, seen = [], set()
    for filename, split in [("valid_split.csv", "dev"), ("test_split.csv", "test")]:
        with (folder / filename).open(encoding="utf-8-sig", newline="") as f:
            data = list(csv.DictReader(f))
        groups = defaultdict(list)
        for i, row in enumerate(data):
            text = normalize(row["Utterance"])
            label = CPED.get(row["Emotion"])
            if not text or not label or text in seen:
                continue
            seen.add(text)
            groups[label].append(i)
        for label in CPED.values():
            for i in rng.sample(groups[label], per_class):
                row = data[i]
                rows.append(
                    Sample(
                        normalize(row["Utterance"]),
                        row["TV_ID"],
                        split,
                        neighbor(data, row["Dialogue_ID"], i - 1),
                        neighbor(data, row["Dialogue_ID"], i + 1),
                        labels=frozenset([label]),
                    )
                )
    check_split(rows)
    return rows


def predict(rows, six_dir=None, *, all_context=False):
    inputs = {r.text for r in rows} | {
        r.contextual() for r in rows if all_context or r.split == "test"
    }
    scores, thresholds = infer(sorted(inputs, key=lambda s: (len(s), s)))
    six_scores = None
    if six_dir:
        from check_emotions import six

        test = sorted(
            (r.text for r in rows if all_context or r.split == "test"), key=lambda s: (len(s), s)
        )
        six_scores = six(six_dir, test, raw=True)()
        if set(next(iter(six_scores.values()))) != set(SHARED):
            raise ValueError("中文模型标签与六分类对照不匹配")
    return scores, thresholds, six_scores


def read_study(path, *, blind=False):
    annotations = {} if blind else read_labels(path)
    result = []
    with closing(load_workbook(path, read_only=True)) as book:
        rows = book["人工标注"].iter_rows(max_col=len(COLUMNS), values_only=True)
        if next(rows, ()) != COLUMNS:
            raise ValueError("需包含分组、视频、时间和上下文列")
        for line, (text, _, split, video, seconds, before, after) in enumerate(rows, 2):
            key = normalize(str(text or ""))
            if not key or (not blind and (key not in annotations or annotations[key][0] != line)):
                continue
            result.append(
                Sample(
                    key,
                    video,
                    split,
                    normalize(str(before or "")),
                    normalize(str(after or "")),
                    seconds,
                    frozenset() if blind else frozenset(annotations[key][1]),
                )
            )
    check_split(result)
    return result


def calibrate(dev, scores, defaults):
    """Only vary the native thresholds for groups with enough examples of both outcomes."""
    if not dev or any(r.split != "dev" for r in dev):
        raise ValueError("校准只接受开发集")
    selected = {}
    for label, keys in GROUPS.items():
        positive = {r.text for r in dev if label in r.labels}
        if min(len(positive), len(dev) - len(positive)) < 10:
            continue
        best_f1 = -1
        for cutoff in [None, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80]:
            trial = defaults if cutoff is None else {**defaults, **dict.fromkeys(keys, cutoff)}
            hits = {r.text for r in dev if label in decide(scores[r.text], trial, r.text)[0]}
            f1 = 2 * len(positive & hits) / (len(positive) + len(hits))
            if f1 > best_f1:
                best_f1 = f1
                selected[label] = cutoff
    return selected


def top_label(values, model):
    if model == "onnx":
        scores = {
            label: max(values[n] for n in GROUPS.get(label, ("neutral",)))
            for label in SHARED.values()
        }
    else:
        scores = {label: values[name] for name, label in SHARED.items()}
    return max(scores, key=scores.get)


def audit(rows, scores, thresholds, six_scores):
    """Unlabelled data can reveal sensitivity, never accuracy."""
    stats = {
        "samples": len(rows),
        "with_neighbors": 0,
        "changed": 0,
        "current": Counter(),
        "context": Counter(),
        "method": METHOD,
        "revision": REVISION,
    }
    if six_scores:
        stats["top1_disagreements"] = 0
    for r in rows:
        stats["with_neighbors"] += int(bool(r.before or r.after))
        base = set(decide(scores[r.text], thresholds, r.text)[0])
        context = set(decide(scores[r.contextual()], thresholds, r.text)[0])
        stats["changed"] += int(base != context)
        stats["current"].update(sorted(base))
        stats["context"].update(sorted(context))
        if six_scores:
            stats["top1_disagreements"] += int(
                top_label(scores[r.text], "onnx") != top_label(six_scores[r.text], "chinese_bert")
            )
    return stats


def report(rows, scores, defaults, six_scores):
    check_split(rows)
    dev = [r for r in rows if r.split == "dev"]
    test = [r for r in rows if r.split == "test"]
    cutoffs = calibrate(dev, scores, defaults)
    tuned = dict(defaults)
    for label, value in cutoffs.items():
        if value is not None:
            tuned.update(dict.fromkeys(GROUPS[label], value))
    result = {
        "method": METHOD,
        "revision": REVISION,
        "dev": len(dev),
        "test": len(test),
        "sources": {
            part: len({r.source for r in rows if r.split == part}) for part in ("dev", "test")
        },
        "cutoffs": cutoffs,
        "with_neighbors": sum(bool(r.before or r.after) for r in test),
    }
    targets = {r.text: (n, r.labels) for n, r in enumerate(test)}
    for name, thresholds, context in [
        ("current", defaults, False),
        ("calibrated", tuned, False),
        ("context", defaults, True),
    ]:
        pred = {}
        for row in test:
            values = scores[row.contextual() if context else row.text]
            pred[row.text] = set(decide(values, thresholds, row.text)[0])
        metrics = evaluate(targets, pred)
        errors = Counter(
            ("、".join(sorted(r.labels)), "、".join(sorted(pred[r.text])))
            for r in test
            if pred[r.text] != r.labels
        )
        metrics["mismatches"] = len(metrics.pop("mismatch_rows"))
        metrics["common_errors"] = [[*pair, count] for pair, count in errors.most_common(10)]
        result[name] = metrics
    if six_scores:
        # Force one choice from the same six classes for both models.
        categories = list(SHARED.values())
        subset = [r for r in test if len(r.labels) == 1 and r.labels.issubset(categories)]
        result["shared_top1"] = {"samples": len(subset)}
        if subset:
            for name, source in [("onnx", scores), ("chinese_bert", six_scores)]:
                confusion = {k: dict.fromkeys(categories, 0) for k in categories}
                for r in subset:
                    outcome = top_label(source[r.text], name)
                    confusion[next(iter(r.labels))][outcome] += 1
                f1s = []
                for k in categories:
                    actual = sum(confusion[k].values())
                    if actual:
                        f1s.append(
                            2 * confusion[k][k] / (actual + sum(v[k] for v in confusion.values()))
                        )
                result["shared_top1"][name] = {
                    "accuracy": sum(confusion[k][k] for k in categories) / len(subset),
                    "macro_f1": sum(f1s) / len(f1s),
                    "confusion": confusion,
                }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--cped", type=Path, help="CPED data/CPED 目录")
    source.add_argument("--labels", type=Path, help="人工标注工作簿")
    source.add_argument("--audit", type=Path, help="仅比较未标注样本的预测变化，不计算准确率")
    parser.add_argument("--six", type=Path, help="可选，本地中文六标签模型目录")
    args = parser.parse_args()
    try:
        if args.audit:
            rows = read_study(args.audit, blind=True)
            stats = audit(rows, *predict(rows, args.six, all_context=True))
        else:
            rows = cped_rows(args.cped) if args.cped else read_study(args.labels)
            stats = report(rows, *predict(rows, args.six))
        stats["dataset"] = "CPED" if args.cped else "danmaku"
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    except (OSError, ValueError, InvalidFileException, BadZipFile, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
