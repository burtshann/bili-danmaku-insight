"""Offline timing and coverage check. Read only the specified preview records."""

import argparse
import json
import random
import sqlite3
import time
import unicodedata
from collections import Counter
from pathlib import Path


def sample(path, keys, size):
    uri = path.resolve().as_uri() + "?mode=ro"
    db = sqlite3.connect(uri, uri=True)
    try:
        records = db.execute(
            "SELECT bvid,peak_segments FROM myapp_video JOIN myapp_danmakusummary "
            "ON video_id=myapp_video.id WHERE bvid IN ("
            + ",".join("?" for _ in keys)
            + ") ORDER BY bvid",
            keys,
        )
        texts = [
            m["text"]
            for _, segments in records
            for p in json.loads(segments)
            for m in p.get("messages", [])
        ]
    finally:
        db.close()
    if not 1 <= size <= len(texts):
        raise SystemExit(f"Only {len(texts)} stored peak messages available, adjust --size")
    return random.Random(110).sample(texts, size)


def six(directory, batch, *, raw=False):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(3)
    tok = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        directory, local_files_only=True, use_safetensors=True
    ).eval()

    def predict():
        scores = {}
        with torch.inference_mode():
            for i in range(0, len(batch), 24):
                group = batch[i : i + 24]
                inputs = tok(
                    group, truncation=True, padding=True, max_length=96, return_tensors="pt"
                )
                for text, row in zip(group, model(**inputs).logits.sigmoid(), strict=True):
                    if raw:
                        scores[text] = {
                            model.config.id2label[k]: value for k, value in enumerate(row.tolist())
                        }
                        continue
                    scores[text] = [
                        model.config.id2label[int(k)]
                        for k in torch.argsort(row, descending=True)[:5]
                        if row[k] >= 0.4
                    ]
        return scores

    return predict


def report(output):
    print(
        "labels",
        dict(Counter(k for result in output for k in result)),
        "multi",
        sum(len(r) > 1 for r in output),
        "empty",
        sum(not r for r in output),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(__file__).with_name("preview.sqlite3"))
    parser.add_argument(
        "--keys", nargs="+", default=["BV1et411b73Z", "BV1qW4y1a7fU", "BV1qW4y1a7fU-P2"]
    )
    parser.add_argument("--size", type=int, default=400)
    parser.add_argument("--six", type=Path, help="optional local directory for six-label baseline")
    args = parser.parse_args()
    texts = sample(args.db, args.keys, args.size)
    norm = [" ".join(unicodedata.normalize("NFKC", x).casefold().split()) for x in texts]
    unique = sorted(set(norm), key=lambda s: (len(s), s))
    print("messages", len(texts), "unique", len(unique))
    if args.six:
        predict = six(args.six, unique)
        for _ in range(2):
            start = time.perf_counter()
            result = predict()
            print("six-label inference", round(time.perf_counter() - start, 3))
            report([result[x] for x in norm])
        return
    from myapp.services.emotion import decide, infer
    from myapp.services.insights import classify

    print("dictionary", dict(Counter(map(classify, texts))))
    for _ in range(2):
        start = time.perf_counter()
        scores, thresholds = infer(unique)
        print("ONNX inference", round(time.perf_counter() - start, 3))
        for supplement in (False, True):
            print("with rule supplements", supplement)
            report([decide(scores[x], thresholds, x, supplement)[0] for x in norm])


if __name__ == "__main__":
    main()
