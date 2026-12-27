from datetime import datetime
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from myapp.models import ExportRecord
from myapp.services.insights import LABELS

HEADER_FILL = PatternFill("solid", fgColor="135B70")


def append_rows(worksheet, headers, rows):
    worksheet.append(headers)
    for cell in worksheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEADER_FILL
    worksheet.row_dimensions[1].height = 23
    worksheet.sheet_view.showGridLines = False
    worksheet.sheet_properties.pageSetUpPr.fitToPage = True
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    for row in rows:
        worksheet.append(
            [ILLEGAL_CHARACTERS_RE.sub("", v) if isinstance(v, str) else v for v in row]
        )
    for line in worksheet.iter_rows(min_row=2):
        for cell in line:
            if isinstance(cell.value, str):
                cell.data_type = (
                    "s"  # Treat user-supplied text as literal, even if it starts with '='.
                )
    worksheet.freeze_panes = "A2"
    worksheet.auto_filter.ref = worksheet.dimensions


def create_excel_export(video, summary):
    output_dir = Path(settings.DOWNLOAD_ROOT)
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    identity = video.bvid or f"video_{video.pk}"
    file_name = f"analysis_{identity}_{timestamp}_{uuid4().hex[:8]}.xlsx"
    output_path = output_dir / file_name

    workbook = Workbook()
    overview = workbook.active
    overview.title = "视频概览"
    metadata = video.metadata or {}
    append_rows(
        overview,
        ["字段", "值"],
        [
            ["标题", video.title],
            [
                "分析编号" if metadata.get("local") else "BV号",
                metadata.get("video_bvid", video.bvid) or "",
            ],
            [
                "数据来源",
                {"demo": "模拟弹幕", "xml": "本地 XML"}.get(metadata.get("local"), "Bilibili"),
            ],
            ["链接", video.source_url],
            ["UP主", video.owner_name],
            ["UP主ID", video.owner_id],
            ["时长（秒）", video.duration_seconds],
            ["播放量", metadata.get("views")],
            ["历史弹幕", metadata.get("historical_danmaku")],
            ["点赞", metadata.get("likes")],
            ["投币", metadata.get("coins")],
            ["收藏", metadata.get("favorites")],
            ["分享", metadata.get("shares")],
            ["本次分析弹幕数", summary.total_danmaku],
            ["每分钟平均弹幕", summary.metrics.get("average_per_minute")],
            ["峰值每秒弹幕", summary.metrics.get("peak_per_second")],
            ["时间轴分段（秒）", summary.metrics.get("bucket_seconds")],
            ["高峰窗口（秒）", summary.metrics.get("window_seconds")],
            ["高峰片段数", len(summary.peak_segments)],
            ["摘要更新时间", summary.updated_at.isoformat()],
        ],
    )

    keywords = workbook.create_sheet("高频词")
    append_rows(
        keywords,
        ["排名", "关键词", "出现次数"],
        [
            [index, item.get("word"), item.get("count")]
            for index, item in enumerate(summary.top_words, start=1)
        ],
    )

    timeline = workbook.create_sheet("弹幕时间轴")
    append_rows(
        timeline,
        ["开始秒", "结束秒", "弹幕数"],
        [[item.get("start"), item.get("end"), item.get("count")] for item in summary.timeline],
    )

    peaks = workbook.create_sheet("精彩片段")
    append_rows(
        peaks,
        ["排名", "开始秒", "结束秒", "弹幕数"],
        [
            [index, item.get("start"), item.get("end"), item.get("count")]
            for index, item in enumerate(summary.peak_segments, start=1)
        ],
    )

    insights = summary.insights or {}
    fine = insights.get("emotion", {})
    if fine.get("warning"):
        overview.append(["情绪识别", fine["warning"]])
    if fine.get("method"):
        overview.append(["本地情绪模型", fine["model"]])
        overview.append(["模型版本", fine["revision"]])
        overview.append(["统计方法", fine["method"]])
        if fine.get("repeat_window_seconds"):
            overview.append(["复读窗口（秒，至少 3 条同文）", fine["repeat_window_seconds"]])
        overview.append(["规则补充（条）", fine["rule_added"]])
        overview.append(["多情绪（条）", fine["multi"]])
        append_rows(
            workbook.create_sheet("细粒度情绪"),
            ["情绪（可多选）", "弹幕数", "占总弹幕比例", "高频词"],
            (
                [k, n, n / max(1, summary.total_danmaku), "、".join(fine["words"][k])]
                for k, n in fine["counts"].items()
            ),
        )
        for cell in workbook["细粒度情绪"]["C"][1:]:
            cell.number_format = "0.0%"
        append_rows(
            workbook.create_sheet("情绪热力图"),
            ["开始秒", "结束秒", *fine["counts"]],
            (
                [
                    r["start"],
                    r["start"] + fine["seconds"],
                    *(r["counts"][k] for k in fine["counts"]),
                ]
                for r in fine["series"]
            ),
        )
        append_rows(
            workbook.create_sheet("互动行为"),
            ["行为（规则估计）", "弹幕数"],
            fine["behaviors"].items(),
        )
    if "sentiment" in insights:
        sentiment = insights["sentiment"]
        counts = sentiment["counts"]
        ratios = workbook.create_sheet("情感占比")
        append_rows(
            ratios,
            ["倾向", "弹幕数", "占比", "方法"],
            [
                [
                    label,
                    counts[k],
                    counts[k] / max(summary.total_danmaku, 1),
                    "本地词典估计，未识别及冲突计入中性",
                ]
                for k, label in LABELS.items()
            ],
        )
        for cell in ratios["C"][1:]:
            cell.number_format = "0.0%"
        append_rows(
            workbook.create_sheet("情绪趋势"),
            ["开始秒", "结束秒", *LABELS.values(), "合计"],
            (
                [p["start"], p["end"], *(p[k] for k in LABELS), sum(p[k] for k in LABELS)]
                for p in sentiment["series"]
            ),
        )
        append_rows(
            workbook.create_sheet("片段弹幕"),
            [
                "片段排名",
                "时间（秒）",
                "倾向",
                "弹幕原文",
                "原文截短",
                "片段总条数",
                "展示条数",
                *(
                    ["情绪", "规则补充", "互动行为", "模型原始前三项（独立分数）", "待判断原因"]
                    if fine.get("method")
                    else []
                ),
            ],
            (
                [
                    rank,
                    m["time"],
                    LABELS[m["sentiment"]],
                    m["text"],
                    "是" if m["truncated"] else "否",
                    peak["count"],
                    len(peak["messages"]),
                    *(
                        [
                            "、".join(m["emotions"]),
                            "、".join(m["rule_added"]),
                            "、".join(m["behaviors"]),
                            " / ".join(f"{k} {v}" for k, v in m["model_top"].items()),
                            m.get("review_reason", ""),
                        ]
                        if fine.get("method")
                        else []
                    ),
                ]
                for rank, peak in enumerate(summary.peak_segments, 1)
                for m in peak["messages"]
            ),
        )
        append_rows(
            workbook.create_sheet("关键词共现"),
            ["关键词 A", "关键词 B", "同条弹幕共现数"],
            ([p["source"], p["target"], p["count"]] for p in insights["cooccurrence"]["edges"]),
        )
    for worksheet in workbook.worksheets:
        for i, column in enumerate(worksheet.columns, 1):
            width = max(
                len(str(cell.value or "").encode("gb18030", errors="replace")) for cell in column
            )
            worksheet.column_dimensions[get_column_letter(i)].width = min(max(width + 5, 14), 90)

    workbook.save(output_path)
    file_url = settings.DOWNLOAD_URL + file_name
    ExportRecord.objects.create(
        video=video,
        file_name=file_name,
        file_url=file_url,
        format="xlsx",
    )
    return {"file_name": file_name, "file_url": file_url}
