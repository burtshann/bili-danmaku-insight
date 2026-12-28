"""Local, explainable sentiment cues and within-comment keyword co-occurrence."""

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from itertools import combinations

LABELS = {"positive": "正面", "neutral": "中性", "negative": "负面"}
MAX_EXAMPLES = 100
MAX_TEXT = 500
MAX_EDGES = 30

POSITIVE = frozenset(
    """
好看 好听 喜欢 好评 有趣 有意思 漂亮 可爱 太美 美哭 绝美 惊艳 丝滑 感动 暖心
舒服 优秀 细腻 好棒 太棒 超棒 厉害 太强 牛逼 牛批 牛啊 牛哇 绝了 绝绝子 震撼
精彩 完美 高能 高燃 燃爆 好燃 封神 神作 神仙 无敌 经典 帅气 好帅 太帅 好笑
笑死 哈哈 开心 快乐 感谢 谢谢 辛苦 爱了 爱死 真香 好耶 支持 加油 点赞 三连
收藏 学到了 懂了 清晰 清楚 易懂 干货 有用 期待 推荐 值得 靠谱 不错 可以啊
666 yyds nice amazing awesome love 👍 ❤ 😍 😂
""".split()
)
NEGATIVE = frozenset(
    """
难看 难听 讨厌 失望 无聊 无语 尴尬 垃圾 烂透 太烂 好烂 够烂 烂片 太差 差劲
差评 离谱 恶心 难受 头晕 难过 伤心 心疼 心碎 糟糕 破防 崩溃 烦人 太烦 生气
愤怒 浪费 坑人 骗人 夸张过头 刺耳 太吵 太响 太小 模糊 卡顿 掉帧 穿帮 翻车
太快 太慢 拖沓 太长 太短 看不懂 听不懂 看不清 听不清 受不了 拉胯 可惜
失误 出错 错误 太暗 太亮 晃眼 太晃 弃了 取关 👎 😡 🤮
""".split()
)
CUES = re.compile("|".join(map(re.escape, sorted(POSITIVE | NEGATIVE, key=lambda s: (-len(s), s)))))
NEGATION = re.compile(
    r"(?:(?:并不|不|没|没有|无|未|非|别|不是)(?:那么|太|很|够|怎么|特别|再|算|真|大|是)*)+$"
)
NEGATORS = re.compile("不是|没有|不|没|无|未|非|别")
CLAUSES = re.compile(r"[，。！？,.!?；;\n]+|不过|但是|可是|然而")


def classify(text):
    """A distinct cue votes once per clause. Unknowns and ties stay neutral."""
    normalized = re.sub(r"[ \t]+", "", unicodedata.normalize("NFKC", text).casefold())
    score = 0
    for clause in CLAUSES.split(normalized):
        seen = set()
        cursor = 0
        for match in CUES.finditer(clause):
            cue = match.group()
            before = clause[max(cursor, match.start() - 8) : match.start()]
            cursor = match.end()
            # "不错" has positive polarity, while "不太好看" negates 好看.
            neg = NEGATION.search(before)
            inverted = bool(neg and len(NEGATORS.findall(neg.group())) % 2)
            key = (cue, inverted)
            if key not in seen:
                seen.add(key)
                score += 1 if (cue in POSITIVE) != inverted else -1
    return "positive" if score > 0 else "negative" if score < 0 else "neutral"


def cooccurrence(token_lists, top_words):
    vocabulary = {x["word"] for x in top_words}
    counts, pairs = Counter(), Counter()
    for tokens in token_lists:
        # One vote per distinct, unordered pair per danmaku, never across messages.
        unique = sorted(set(tokens) & vocabulary)
        counts.update(unique)
        pairs.update(combinations(unique, 2))
    strongest = sorted(pairs.items(), key=lambda x: (-x[1], x[0]))[:MAX_EDGES]
    used = {word for pair, _ in strongest for word in pair}
    return {
        "nodes": [
            {"name": w, "count": counts[w]} for w in sorted(used, key=lambda k: (-counts[k], k))
        ],
        "edges": [{"source": a, "target": b, "count": n} for (a, b), n in strongest],
        "pair_count": len(pairs),
    }


def summarize(items, timeline, peaks, bucket_seconds):
    classify_once = lru_cache(maxsize=1024)(classify)
    totals = dict.fromkeys(LABELS, 0)
    series = [dict(start=p["start"], end=p["end"], **totals) for p in timeline]
    for peak in peaks:
        peak.update(messages=[], sentiment=totals.copy())
    ordered = sorted(peaks, key=lambda p: p["start"])
    i = 0
    for t, text in sorted(items, key=lambda row: row[0]):
        label = classify_once(text)
        totals[label] += 1
        series[int(t // bucket_seconds)][label] += 1
        while i < len(ordered) and t >= ordered[i]["end"]:
            i += 1
        if i < len(ordered) and ordered[i]["start"] <= t:
            peak = ordered[i]
            peak["sentiment"][label] += 1
            if len(peak["messages"]) < MAX_EXAMPLES:
                peak["messages"].append(
                    {
                        "time": t,
                        "text": text[:MAX_TEXT],
                        "sentiment": label,
                        "truncated": len(text) > MAX_TEXT,
                    }
                )
    return {"method": "zh-rules-v1", "counts": totals, "series": series}
