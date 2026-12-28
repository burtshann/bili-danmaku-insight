"""Local Windows demo. Run from an isolated checkout with frontend built in localpreview mode."""

import argparse
import os
import secrets
import shutil
import socket
import time
import webbrowser
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import ProxyHandler, build_opener

BASE = Path(__file__).resolve().parent
ADDRESS = ("127.0.0.1", 8765)
URL = "http://127.0.0.1:8765/"
STOP = BASE / ".preview-stop"


def running():
    try:
        client = build_opener(ProxyHandler({}))
        with client.open(URL + "preview/check", timeout=2) as response:
            return b"Bili Danmaku Insight" in response.read(4096)
    except OSError:
        return False


def check_frontend():
    index = BASE.parent / "frontend/dist/index.html"
    if not index.is_file() or 'name="build-mode" content="localpreview"' not in index.read_text(
        encoding="utf-8"
    ):
        raise SystemExit("缺少单端口前端，请运行 Install-Insights.cmd 或用 localpreview 模式重新构建。")


def diagnose(call_command):
    from myapp.services.emotion import available, runtime

    print("前端构建正常。")
    call_command("check")
    try:
        with NamedTemporaryFile(dir=BASE):
            pass
        if not running():
            with socket.create_server(ADDRESS):
                pass
            print("端口 8765 可用。")
        else:
            print("本机预览已启动。")
    except OSError as exc:
        raise SystemExit(f"请检查目录写入权限及 8765 端口占用情况。{exc}") from exc
    print("FFmpeg 已安装。" if shutil.which("ffmpeg") else "未找到 FFmpeg，部分视频无法合并音轨。")
    if available():
        try:
            runtime()
            print("本地模型校验和加载成功。")
        except Exception as exc:
            raise SystemExit("模型加载失败，请关闭服务并重新运行 backend/setup_emotion.py。") from exc
    else:
        print("本地模型或依赖未安装，可使用词典模式。")
    print("自检完成。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.stop:
        if running():
            STOP.touch()
            for _ in range(50):
                if not STOP.exists():
                    print("预览已停止。")
                    return
                time.sleep(0.1)
            STOP.unlink(missing_ok=True)
            raise SystemExit("预览没有响应。请确认使用的是启动服务的同一目录。")
        return
    check_frontend()
    if not args.check and running():
        if args.open:
            webbrowser.open(URL)
        return

    os.environ.update(
        DJANGO_SETTINGS_MODULE="djangoProject1.settings",
        POSTGRES_HOST="",
        REDIS_URL="",
        DJANGO_DEBUG="true",
        DJANGO_SECRET_KEY=secrets.token_urlsafe(48),
        DJANGO_DB_PATH=str(BASE / "preview.sqlite3"),
        DJANGO_ALLOWED_HOSTS="127.0.0.1",
        DOWNLOAD_ROOT=str(BASE / "download"),
        TASK_EXECUTION_MODE="thread",
        DJANGO_SECURE_SSL_REDIRECT="false",
        COOKIE_SECURE="false",
        REQUEST_VERIFY_SSL="true",
        CORS_ALLOWED_ORIGINS=URL.rstrip("/"),
        CSRF_TRUSTED_ORIGINS=URL.rstrip("/"),
    )
    import django
    from django.conf import settings
    from django.core.management import call_command
    from django.core.servers.basehttp import ThreadedWSGIServer, WSGIRequestHandler
    from django.core.wsgi import get_wsgi_application

    settings.ROOT_URLCONF = "preview_urls"
    django.setup()
    if args.check:
        diagnose(call_command)
        return
    try:
        listener = ThreadedWSGIServer(ADDRESS, WSGIRequestHandler)
    except OSError as exc:
        raise SystemExit("无法启动本机预览，请检查端口 8765 是否已被占用。") from exc
    with listener as server:
        call_command("migrate", interactive=False, verbosity=0)
        server.set_app(get_wsgi_application())
        STOP.unlink(missing_ok=True)
        server.timeout = 0.5
        print(f"Bili Danmaku Insight: {URL}  Ctrl+C to stop", flush=True)
        if args.open:
            webbrowser.open(URL)
        try:
            while not STOP.exists():
                server.handle_request()
        except KeyboardInterrupt:
            pass
        finally:
            STOP.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
