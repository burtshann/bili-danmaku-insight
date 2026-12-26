"""Local Windows demo. Run from an isolated checkout with frontend built in localpreview mode."""

import argparse
import os
import secrets
import webbrowser
from pathlib import Path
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    if args.stop:
        if running():
            STOP.touch()
        return
    if running():
        if args.open:
            webbrowser.open(URL)
        return
    if not (BASE.parent / "frontend/dist/index.html").is_file():
        raise SystemExit("Build the frontend with vite build --mode localpreview first.")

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
    with ThreadedWSGIServer(ADDRESS, WSGIRequestHandler) as server:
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
