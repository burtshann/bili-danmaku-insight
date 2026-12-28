"""Prepare a local, blind study from disjoint sets of timestamped danmaku XML files."""

import argparse
import random
import re
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from emotion_study import COLUMNS, SEED
from myapp.services.bilibili import BilibiliRequestError, parse_danmaku_xml
from myapp.services.emotion import normalize
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

# Skip likely contact details, including in the context columns.
CONTACT = re.compile(r"@|https?://|www\.|\d{6,}|(?:微信|qq)[:号 ]", re.I)


def sample(videos, size=1200):
    rng = random.Random(SEED)
    seen, groups = set(), {"dev": [], "test": []}
    for split, source, items in videos:
        if source in seen or not source:
            raise ValueError("请为每个视频使用唯一的文件名")
        seen.add(source)
        ordered = sorted(items, key=lambda x: x[0])
        candidates = {}
        for i, (seconds, text) in enumerate(ordered):
            key = normalize(text)
            if not key or CONTACT.search(key) or key in candidates:
                continue
            neighbors = []
            for j in (i - 1, i + 1):
                value = ""
                if 0 <= j < len(ordered):
                    t, other = ordered[j]
                    if abs(t - seconds) <= 5 and not CONTACT.search(normalize(other)):
                        value = other
                neighbors.append(value)
            candidates[key] = (text, None, split, source, seconds, *neighbors)
        groups[split].append(candidates)
    if size < 2 or any(not sources for sources in groups.values()):
        raise ValueError("开发集和测试集都需要视频")
    # Exclude common phrases from both splits before sampling, then rotate sources.
    dev, test = (set().union(*part) for part in groups.values())
    shared = dev & test
    result = []
    for split, sources in groups.items():
        pools = []
        for candidate in sources:
            pool = [v for k, v in candidate.items() if k not in shared]
            rng.shuffle(pool)
            pools.append(pool)
        unique = {}
        limit = size // 2 + int(split == "test" and size % 2)
        for batch in zip_longest(*pools):
            for row in batch:
                if row and len(unique) < limit:
                    unique.setdefault(normalize(row[0]), row)
            if len(unique) == limit:
                break
        if not unique:
            raise ValueError("分组没有可用的独立文本")
        result.extend(unique.values())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dev", type=Path, nargs="+", required=True)
    parser.add_argument("--test", type=Path, nargs="+", required=True)
    parser.add_argument("--size", type=int, default=1200)
    args = parser.parse_args()
    try:
        rows = sample(
            (
                (part, p.stem, parse_danmaku_xml(p.read_text("utf-8-sig")))
                for part in ("dev", "test")
                for p in getattr(args, part)
            ),
            args.size,
        )
        # Same annotation columns as evaluate_emotions.py, with split and context metadata.
        book = Workbook()
        sheet = book.active
        sheet.title = "人工标注"
        sheet.append(COLUMNS)
        sheet.freeze_panes = "C2"
        for col, width in zip("ABCDEFG", (46, 26, 10, 24, 12, 38, 38), strict=True):
            sheet.column_dimensions[col].width = width
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="135B70")
        for index, row in enumerate(rows, 2):
            sheet.append(row)
            for col in range(1, len(COLUMNS) + 1):
                cell = sheet.cell(index, col)
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                    cell.alignment = Alignment(wrap_text=True)
            sheet.cell(index, 2).fill = PatternFill("solid", fgColor="FFF2CF")
        with args.output.open("xb") as f:
            book.save(f)
        print(len(rows), dict(Counter(r[2] for r in rows)))
    except (BilibiliRequestError, ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
