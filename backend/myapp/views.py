import json

from django.conf import settings
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import AnalysisTask, DanmakuSummary, Video
from .rate_limit import rate_limit
from .services.bilibili import BilibiliClient, BilibiliRequestError
from .services.comparison import compare, comparison_xlsx
from .services.emotion import available
from .services.export import create_excel_export
from .services.local_input import example, imported
from .services.validation import (
    InputValidationError,
    analysis_url,
    parse_bounded_int,
    validate_bilibili_url,
)
from .task_queue import submit_task
from .tasks import analyze_payload


def parse_json_body(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (ValueError, RecursionError) as exc:
        raise InputValidationError("请求体必须是有效的 JSON") from exc
    if not isinstance(body, dict):
        raise InputValidationError("请求体必须是 JSON 对象")
    return body


def task_payload(task):
    return {
        "id": str(task.pk),
        "kind": task.kind,
        "status": task.status,
        "progress": task.progress,
        "source_url": task.source_url,
        "video_id": task.video_id,
        "result": task.result if task.status == AnalysisTask.Status.SUCCESS else {},
        "file_url": task.file_url,
        "error": task.error_message if task.status == AnalysisTask.Status.FAILED else "",
        "created_at": task.created_at.isoformat(),
        "started_at": task.started_at.isoformat() if task.started_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


def create_task(kind, source_url, parameters=None):
    task = AnalysisTask.objects.create(
        kind=kind,
        source_url=source_url,
        parameters=parameters or {},
    )
    try:
        submit_task(task.pk)
    except Exception as exc:
        task.status = AnalysisTask.Status.FAILED
        task.error_message = "任务队列暂时不可用，请稍后重试"
        task.completed_at = timezone.now()
        task.save(update_fields=["status", "error_message", "completed_at"])
        raise RuntimeError("任务队列暂时不可用，请稍后重试") from exc
    task.refresh_from_db()
    return task


@require_GET
def index(request):
    return JsonResponse(
        {
            "name": "Bili Danmaku Insight API",
            "version": "1.0",
            "health": "/api/v1/health/",
        }
    )


@require_GET
def health(request):
    return JsonResponse(
        {
            "status": "ok",
            "emotion_available": available(),
            "task_execution_mode": settings.TASK_EXECUTION_MODE,
        }
    )


@require_GET
@ensure_csrf_cookie
def csrf_cookie(request):
    return JsonResponse({"detail": "CSRF cookie initialized."})


def analysis_parameters(body):
    mode = body.get("emotion_mode", "rules")
    if mode not in ("rules", "fine"):
        raise InputValidationError("情绪模式必须为 rules 或 fine")
    return {
        "emotion_mode": mode,
        "top_n": parse_bounded_int(body.get("top_n"), "top_n", 20, 5, 50),
        "bucket_seconds": parse_bounded_int(
            body.get("bucket_seconds"), "bucket_seconds", 10, 5, 60
        ),
        "window_seconds": parse_bounded_int(body.get("window_seconds"), "window_seconds", 3, 1, 15),
        "peak_count": parse_bounded_int(body.get("peak_count"), "peak_count", 5, 1, 10),
    }


@require_POST
@rate_limit("catalog", "ANALYSIS_RATE_LIMIT")
def video_parts(request):
    try:
        return JsonResponse(BilibiliClient().list_parts(parse_json_body(request).get("url")))
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except BilibiliRequestError as exc:
        return JsonResponse({"error": str(exc)}, status=502)


@require_POST
@rate_limit("comparison", "ANALYSIS_RATE_LIMIT")
def comparison(request):
    try:
        body = parse_json_body(request)
        report = compare(body.get("ids"))
        if body.get("export") is True:
            if body.get("versions") != [r["updated_at"] for r in report["rows"]]:
                return JsonResponse({"error": "记录已更新，请重新对比后导出"}, status=409)
            return HttpResponse(
                comparison_xlsx(report),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": 'attachment; filename="danmaku-comparison.xlsx"'},
            )
        return JsonResponse(report)
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc)}, status=400)


@require_POST
@rate_limit("analysis", "ANALYSIS_RATE_LIMIT")
def local_analysis(request):
    try:
        params = analysis_parameters(request.POST)
        if request.POST.get("example") == "1":
            payload = example()
        else:
            payload = imported(request.FILES.get("xml"))
        _, result = analyze_payload(payload, params)
        return JsonResponse(result)
    except (InputValidationError, BilibiliRequestError) as exc:
        return JsonResponse({"error": str(exc), "code": "invalid_input"}, status=400)


@require_POST
@rate_limit("analysis", "ANALYSIS_RATE_LIMIT")
def create_analysis(request):
    try:
        body = parse_json_body(request)
        source_url = analysis_url(body.get("url", ""))
        parameters = analysis_parameters(body)
        task = create_task(AnalysisTask.Kind.ANALYSIS, source_url, parameters)
        return JsonResponse({"task": task_payload(task)}, status=202)
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc), "code": "invalid_request"}, status=400)
    except RuntimeError as exc:
        return JsonResponse({"error": str(exc), "code": "queue_unavailable"}, status=503)


@require_POST
@rate_limit("download", "DOWNLOAD_RATE_LIMIT")
def create_download(request):
    try:
        body = parse_json_body(request)
        source_url = validate_bilibili_url(body.get("url", ""))
        task = create_task(AnalysisTask.Kind.DOWNLOAD, source_url)
        return JsonResponse({"task": task_payload(task)}, status=202)
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc), "code": "invalid_request"}, status=400)
    except RuntimeError as exc:
        return JsonResponse({"error": str(exc), "code": "queue_unavailable"}, status=503)


@require_GET
def task_detail(request, task_id):
    task = get_object_or_404(AnalysisTask, pk=task_id)
    return JsonResponse({"task": task_payload(task)})


@require_GET
def analysis_history(request):
    try:
        limit = parse_bounded_int(request.GET.get("limit"), "limit", 12, 1, 50)
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc), "code": "invalid_request"}, status=400)

    summaries = DanmakuSummary.objects.select_related("video").order_by("-updated_at")[:limit]
    if request.GET.get("compact") == "1":
        items = [
            {"video": summary.video.to_dict(), "analysis": {"total_danmaku": summary.total_danmaku}}
            for summary in summaries.only("video", "total_danmaku")
        ]
        return JsonResponse({"items": items, "count": len(items)})
    items = [
        {
            "video": summary.video.to_dict(),
            "analysis": summary.to_dict(),
        }
        for summary in summaries
    ]
    return JsonResponse({"items": items, "count": len(items)})


@require_GET
def analysis_detail(request, video_id):
    video = get_object_or_404(Video, pk=video_id)
    summary = get_object_or_404(DanmakuSummary, video=video)
    return JsonResponse({"video": video.to_dict(), "analysis": summary.to_dict()})


@require_POST
@rate_limit("export", "ANALYSIS_RATE_LIMIT")
def create_export(request):
    try:
        body = parse_json_body(request)
        video_id = parse_bounded_int(body.get("video_id"), "video_id", None, 1, 2_147_483_647)
        if video_id is None:
            raise InputValidationError("video_id 不能为空")
        video = get_object_or_404(Video, pk=video_id)
        summary = get_object_or_404(DanmakuSummary, video=video)
        export = create_excel_export(video, summary)
        return JsonResponse({"export": export}, status=201)
    except InputValidationError as exc:
        return JsonResponse({"error": str(exc), "code": "invalid_request"}, status=400)
