"""Optional, CPU-only emotion recognition. Never download or transmit messages."""

import hashlib
import importlib.util
import json
import logging
import math
import re
import time
import unicodedata
from collections import Counter, OrderedDict, defaultdict, deque
from functools import lru_cache
from threading import Lock

from setup_emotion import MODEL, REVISION, ROOT, WEIGHTS

log = logging.getLogger(__name__)
METHOD = "mmbert-zh-dm-v2"
REPEAT_WINDOW_SECONDS = 10
# Native labels with diffuse meanings (e.g. realization) do not imply an emotion.
GROUPS = {
    "欢乐": ("joy", "amusement", "excitement"),
    "震惊": ("surprise",),
    "赞叹": ("admiration", "pride", "approval"),
    "感动": ("gratitude", "caring", "love"),
    "悲伤": ("sadness", "grief", "remorse"),
    "愤怒": ("anger", "annoyance"),
    "恐惧": ("fear", "nervousness"),
    "厌恶": ("disgust",),
    "困惑": ("confusion", "curiosity"),
    "失望": ("disappointment",),
    "期待": ("desire", "optimism"),
}
CATEGORIES = (*GROUPS, "中性", "待判断")
CUES = {
    "欢乐": "哈{2,}|笑死|好笑|绷不住了|乐死|😂|🤣",
    "震惊": "震惊|震撼|惊呆|目瞪口呆|居然这样|😱",
    "赞叹": "太强|太牛|好厉害|封神|绝绝子|牛[逼批]|yyds|^6{3,}$|👍",
    "感动": "泪目|感动|太暖|暖心|感人",
    "悲伤": "心疼|好难过|伤心|心碎|泪崩|😭",
    "愤怒": "气死|生气|愤怒|火大|😡",
    "恐惧": "吓死|害怕|吓人|好恐怖|好可怕",
    "厌恶": "恶心|厌恶|讨厌|反胃|🤮",
    "困惑": "[看听]不懂|没[看听搞]?懂|没[看听搞]明白|不理解|一脸[懵蒙]|迷惑|懵了",
    "失望": "失望|白期待|大失所望",
    "期待": "期待|等不及|坐等|终于等到|迫不及待",
}
PATTERNS = {label: re.compile(pattern) for label, pattern in CUES.items()}
NEGATED = re.compile(
    r"(?:不|没|无|别|并非|不是|没有|白|一点也不)(?:太|好|很|那么|怎么|觉得|是|会|再|真|特别|敢|想|大|可)?$"
)
# An editing or playback complaint does not by itself establish anger or sadness.
FEEDBACK = re.compile(
    r"(?:运镜|转场|镜头|节奏|语速|讲得|讲的|说得|说的)(?:速度|移动|切换)?太[快慢晃]"
    r"|(?:声音|音量|音乐|配乐|背景音|bgm)太[大小响吵]"
    r"|(?:有点|看得|晃得)头晕|听不清|看不清"
)
ACTIONS = {
    "打卡": re.compile(r"打卡|签到|报到|到此一游|前来学习"),
    "玩梗": re.compile(r"玩梗|什么梗|[这那]个梗|前方高能|梦回|名场面|爷青[回结]"),
    "剧透提示": re.compile(r"剧透|剧终|结局是|后面会"),
    "科普提示": re.compile(r"科普|补充一下|纠正一下|正确的做法|准确地说"),
    "提问": re.compile(
        r"[？?]|为什么|怎么(?:[办弄做写用]|安装|下载|解决|设置|运行)|有没有|是不是"
        r"|(?:[吗嘛]|哪里|哪儿|哪个地方|什么地方|什么时候|(?<!没)(?<!没过)(?<!不管)(?:多少|多久|多高|多长)"
        r"(?:米|秒|分钟|小时|天|钱|次)?)[啊呀呢哇]?[!。.]?$"
    ),
}
BEHAVIORS = (*ACTIONS, "复读")
LOCK = Lock()


def available():
    return all((ROOT / name.split("/")[-1]).is_file() for name in WEIGHTS) and all(
        importlib.util.find_spec(p) is not None for p in ("numpy", "onnxruntime", "tokenizers")
    )


def normalize(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def cues(text):
    result = []
    negated = set()
    for label, pattern in PATTERNS.items():
        for m in pattern.finditer(text):
            if not NEGATED.search(text[max(0, m.start() - 10) : m.start()]):
                result.append(label)
                break
            negated.add(label)
    return result, negated.difference(result)


def decide(scores, thresholds, text, supplement=True):
    labels, added, _ = explain_decision(scores, thresholds, text, supplement)
    return labels, added


def explain_decision(scores, thresholds, text, supplement=True):
    """Independent sigmoid scores. Keep neutral and abstention mutually exclusive."""
    neutral = scores.get("neutral", 0)
    hits = {}
    for label, group in GROUPS.items():
        for k in group:
            score = scores.get(k, 0)
            if score >= max(thresholds.get(k, 1), 0.30, neutral * 0.85):
                hits[label] = max(hits.get(label, 0), score)
    # Keep the tokenizer input intact, but tolerate spaces in Chinese cue phrases.
    compact = text.replace(" ", "")
    additions, negated = cues(compact) if supplement else ([], set())
    feedback = supplement and "赞叹" not in additions and any(
        not NEGATED.search(compact[max(0, m.start() - 10) : m.start()])
        for m in FEEDBACK.finditer(compact)
    )
    if feedback:
        hits.pop("赞叹", None)
    for label in negated:
        hits.pop(label, None)
    if additions:
        hits = {k: v for k, v in hits.items() if k in additions or v >= 0.5}
    labels = list(dict.fromkeys(additions + sorted(hits, key=hits.get, reverse=True)))[:3]
    if labels:
        return labels, [k for k in labels if k in additions and k not in hits], ""
    if feedback:
        return ["待判断"], [], "有视听或节奏反馈，具体情绪不明确"
    if negated:
        return ["待判断"], [], "情绪词被否定"
    if neutral >= max(0.5, thresholds.get("neutral", 0.5), max(scores.values(), default=0)):
        return ["中性"], [], ""
    return ["待判断"], [], "情绪证据不足"


@lru_cache(maxsize=1)
def runtime():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    for name, expected in WEIGHTS.items():
        with (ROOT / name.split("/")[-1]).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("emotion model integrity check failed")
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 3
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(ROOT / "model_quantized.onnx"), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=96)
    tokenizer.enable_padding(pad_id=0)
    config = json.loads((ROOT / "config.json").read_text("utf-8"))
    names = [config["id2label"][str(i)] for i in range(28)]
    thresholds = json.loads((ROOT / "thresholds.json").read_text("utf-8"))
    return session, tokenizer, names, thresholds, OrderedDict()


def batch_scores(cache, texts, compute):
    # Quantized scores can depend on the other rows and padding. Never mix batches.
    # Only retain a digest and numeric scores, scoped to this loaded model.
    key = hashlib.sha256(json.dumps(texts, ensure_ascii=False).encode()).digest()
    if key not in cache:
        cache[key] = compute(texts)
        if len(cache) > 256:
            cache.popitem(last=False)
    else:
        cache.move_to_end(key)
    return cache[key]


def infer(unique):
    import numpy as np

    session, tokenizer, names, thresholds, cache = runtime()

    def compute(texts):
        enc = tokenizer.encode_batch(texts)
        logits = session.run(
            ["logits"],
            {
                "input_ids": np.array([e.ids for e in enc], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask for e in enc], dtype=np.int64),
            },
        )[0]
        if logits.shape != (len(texts), len(names)) or not np.isfinite(logits).all():
            raise ValueError("invalid emotion output")
        return 1 / (1 + np.exp(-np.clip(logits, -60, 60)))

    predictions = {}
    for i in range(0, len(unique), 24):
        texts = unique[i : i + 24]
        scores = batch_scores(cache, [s[:512] for s in texts], compute)
        for s, vec in zip(texts, scores, strict=True):
            predictions[s] = dict(zip(names, vec.tolist(), strict=True))
    return predictions, thresholds


def repeated_indices(items, texts, ordered):
    """Mark the union of all qualifying triples, including their first two messages."""
    recent = defaultdict(lambda: deque(maxlen=3))
    repeated = set()
    for idx in ordered:
        group = recent[texts[idx]]
        group.append(idx)
        if len(group) == 3 and items[idx][0] <= items[group[0]][0] + REPEAT_WINDOW_SECONDS:
            repeated.update(group)
    return repeated


def reduce_predictions(items, tokens, peaks, bucket_seconds, predictions, thresholds, duration=0):
    texts = [normalize(text) for _, text in items]
    ordered = sorted(range(len(items)), key=lambda i: items[i][0])
    repeated = repeated_indices(items, texts, ordered)
    counts = dict.fromkeys(CATEGORIES, 0)
    behaviors = dict.fromkeys(BEHAVIORS, 0)
    words = {k: Counter() for k in CATEGORIES}
    # Limit the public heatmap to 120 columns even for long videos.
    extent = max(duration, max(t for t, _ in items) + 0.001)
    span = max(bucket_seconds, math.ceil(extent / 120))
    series = {}
    peak_index = {p["start"]: p for p in peaks}
    for p in peaks:
        p["emotions"] = counts.copy()
    cursor = 0
    windows = sorted(peak_index.values(), key=lambda p: p["start"])
    filled = Counter()
    extra = multi = 0
    for idx in ordered:
        t, _ = items[idx]
        text = texts[idx]
        scores = predictions[text]
        labels, added, reason = explain_decision(scores, thresholds, text)
        extra += bool(added)
        multi += len(labels) > 1
        compact = text.replace(" ", "")
        actions = [k for k, rx in ACTIONS.items() if rx.search(compact)]
        if idx in repeated:
            actions.append("复读")
        for key in actions:
            behaviors[key] += 1
        start = int(t // span) * span
        bucket = series.setdefault(start, dict.fromkeys(CATEGORIES, 0))
        for k in labels:
            counts[k] += 1
            words[k].update(tokens[idx])
            bucket[k] += 1
        while cursor < len(windows) and t >= windows[cursor]["end"]:
            cursor += 1
        if cursor < len(windows) and t >= windows[cursor]["start"]:
            p = windows[cursor]
            for k in labels:
                p["emotions"][k] += 1
            j = filled[cursor]
            if j < len(p["messages"]):
                m = p["messages"][j]
                m.update(
                    emotions=labels,
                    rule_added=added,
                    review_reason=reason,
                    behaviors=actions,
                    model_top={
                        k: round(scores[k], 3)
                        for k in sorted(scores, key=scores.get, reverse=True)[:3]
                    },
                )
            filled[cursor] += 1
    return {
        "method": METHOD,
        "model": MODEL,
        "revision": REVISION,
        "counts": counts,
        "behaviors": behaviors,
        "repeat_window_seconds": REPEAT_WINDOW_SECONDS,
        "multi": multi,
        "rule_added": extra,
        "seconds": span,
        "series": [
            {"start": start, "counts": series.get(start, dict.fromkeys(CATEGORIES, 0))}
            for start in range(0, math.ceil(extent), span)
        ],
        "words": {k: [w for w, _ in v.most_common(5)] for k, v in words.items()},
    }


def recognize(items, tokens, peaks, bucket_seconds, duration=0):
    if not available():
        return {"warning": "本地模型或依赖未安装，当前仅显示词典三分类。"}
    if len(items) > 5000:
        return {"warning": "超过本机模型每次 5,000 条的上限，当前仅显示词典三分类。"}
    started = time.perf_counter()
    try:
        unique = sorted(
            dict.fromkeys(normalize(text) for _, text in items), key=lambda s: (len(s), s)
        )
        with LOCK:
            predictions, thresholds = infer(unique)
        result = reduce_predictions(
            items, tokens, peaks, bucket_seconds, predictions, thresholds, duration
        )
        result["elapsed_ms"] = round((time.perf_counter() - started) * 1000)
        result["unique"] = len(unique)
        return result
    except Exception as exc:
        log.warning("Emotion inference unavailable (%s)", type(exc).__name__)
        for p in peaks:
            p.pop("emotions", None)
            for m in p["messages"]:
                for key in ("emotions", "behaviors", "rule_added", "model_top", "review_reason"):
                    m.pop(key, None)
        return {
            "warning": "本地模型运行失败，当前仅显示词典三分类。请检查模型文件与 CPU 运行环境。"
        }
