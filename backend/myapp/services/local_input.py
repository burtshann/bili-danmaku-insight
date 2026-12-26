"""Bounded local inputs. Neither option makes a request to Bilibili."""

import hashlib
import math
import random

from .bilibili import parse_danmaku_xml
from .validation import InputValidationError

# Synthetic comments. Peaks and sentiment must be derived by the same pipeline as live input.
SCENES = [
    [
        "海岸 日出 太美了",
        "日出 光影 好漂亮",
        "海岸 航拍 这是什么地方",
        "海浪 声音 好舒服",
        "日出 镜头 绝美",
        "看到日出了",
        "航拍 镜头 好稳",
        "海岸 光影 真好看",
    ],
    [
        "公路 镜头 太晃",
        "运镜 太快 有点头晕",
        "公路 航拍 高度多少",
        "镜头 转场 有点卡顿",
        "路上几辆车",
        "转场 太快了",
        "这里公路很漂亮",
        "镜头 晃得难受",
    ],
    [
        "雪山 云海 太震撼了",
        "雪山 航拍 封神",
        "云海 光影 绝美",
        "雪山 云海 好喜欢",
        "这里海拔多少",
        "航拍 云海 丝滑",
        "雪山 镜头 太美",
        "雪山还有积雪吗",
    ],
    [
        "海岸 音乐 太吵了",
        "音乐 节奏 挺好听",
        "海浪 声音 太小",
        "音乐 声音 刺耳",
        "海岸 风声",
        "音乐 换了吗",
        "海浪 节奏 好舒服",
        "海浪 声音 好听",
    ],
    [
        "星空 延时 太美了",
        "星空 镜头 绝了",
        "银河 延时 震撼",
        "喜欢 星空 银河",
        "星空 拍了多久",
        "镜头 银河 绝美",
        "延时 拍摄 参数",
        "收藏了 谢谢分享",
    ],
]


def example():
    rng = random.Random(109)
    rows = []
    for i, scene in enumerate(SCENES):
        for _ in range(50):
            rows.append((round(i * 60 + rng.uniform(0, 59.9), 3), rng.choice(scene)))
        for j in range([18, 23, 37, 15, 31][i]):
            rows.append((round(i * 60 + 31.125 + j * 0.072, 3), rng.choice(scene)))
    return {
        "metadata": {
            "bvid": "DEMO",
            "source_url": "",
            "title": "从海岸到星空 · 五分钟风光旅程",
            "duration_seconds": 300,
            "owner_name": "模拟弹幕",
            "metadata": {"local": "demo"},
        },
        "danmaku": sorted(rows),
    }


def imported(upload):
    if not upload or upload.size > 2 * 1024 * 1024:
        raise InputValidationError("请选择不超过 2 MiB 的 XML 文件")
    raw = upload.read()
    try:
        xml = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputValidationError("请使用 UTF-8 编码的弹幕 XML") from exc
    if "\x00" in xml:
        raise InputValidationError("请使用 UTF-8 编码的弹幕 XML")
    rows = parse_danmaku_xml(xml)
    if len(rows) > 20000 or any(len(text) > 1000 for _, text in rows):
        raise InputValidationError("本地导入最多 2 万条弹幕，每条不超过 1000 字")
    return {
        "metadata": {
            "bvid": "XML-" + hashlib.sha256(raw).hexdigest()[:16],
            "source_url": "",
            "title": upload.name[:250],
            "owner_name": "本地 XML",
            "duration_seconds": math.ceil(max(t for t, _ in rows)),
            "metadata": {"local": "xml"},
        },
        "danmaku": rows,
    }
