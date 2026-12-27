"""Benchmark deterministic synthetic inputs without a database or network."""

import argparse
import gc
import hashlib
import json
import statistics
import time
import tracemalloc

from myapp.services.analysis import analyze_danmaku
from myapp.services.local_input import SCENES


def fixture(count, distinct):
    phrases = [phrase for scene in SCENES for phrase in scene]
    return [
        ((i * 137 % count) / 10, f"{phrases[i % distinct % len(phrases)]} Python {i % distinct}")
        for i in range(count)
    ]


def measure(items, mode, runs):
    def once():
        start = time.perf_counter()
        result = analyze_danmaku(items, emotion_mode=mode)
        duration = time.perf_counter() - start
        if mode == "fine":
            fine = result["insights"]["emotion"]
            if not fine.get("method"):
                raise RuntimeError(fine["warning"])
            fine.pop("elapsed_ms")
        data = json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()
        return duration, hashlib.sha256(data).hexdigest()

    first, expected = once()
    samples = []
    for _ in range(runs):
        duration, digest = once()
        if digest != expected:
            raise RuntimeError("Output changed between runs")
        samples.append(duration)
    gc.collect()
    tracemalloc.start()
    try:
        analyze_danmaku(items, emotion_mode=mode)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {
        "first_s": round(first, 4),
        "median_s": round(statistics.median(samples), 4),
        "python_peak_mib": round(peak / 1024**2, 2),
        "sha256": expected,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-model", action="store_true")
    parser.add_argument("--runs", type=int, default=3)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    analyze_danmaku([(0, "加载词典")])
    cases = [(20000, 200, "rules"), (20000, 20000, "rules")]
    if args.with_model:
        cases.append((1200, 200, "fine"))
    for count, distinct, mode in cases:
        result = measure(fixture(count, distinct), mode, args.runs)
        print(json.dumps(dict(mode=mode, rows=count, distinct=distinct, **result)), flush=True)


if __name__ == "__main__":
    main()
