"""Exercise local_preview.py and the localpreview build with public fixtures only."""

import argparse
import shutil
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener

from openpyxl import load_workbook
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
URL = "http://127.0.0.1:8765/"


@contextmanager
def preview():
    # Never send --stop to a server already running in a user's checkout.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 8765))
    with TemporaryDirectory() as tmp:
        backend = Path(tmp) / "backend"
        backend.mkdir()
        for module in ("local_preview.py", "preview_urls.py", "setup_emotion.py"):
            shutil.copy(ROOT / "backend" / module, backend)
        for package in ("djangoProject1", "myapp"):
            source = ROOT / "backend" / package
            for file in source.rglob("*.py"):
                dest = backend / file.relative_to(ROOT / "backend")
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(file, dest)
        shutil.copytree(ROOT / "backend/myapp/data", backend / "myapp/data")
        shutil.copytree(ROOT / "frontend/dist", Path(tmp) / "frontend/dist")
        command = [sys.executable, "local_preview.py"]
        client = build_opener(ProxyHandler({}))
        server = subprocess.Popen(command, cwd=backend)
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("Preview exited during startup")
                try:
                    with client.open(URL + "preview/check", timeout=1) as response:
                        if b"Bili Danmaku Insight" in response.read(4096):
                            break
                except OSError:
                    pass
                time.sleep(0.2)
            else:
                raise TimeoutError("Preview did not start")
            yield
            subprocess.run([*command, "--stop"], cwd=backend, check=True, timeout=10)
            assert server.wait(timeout=10) == 0, "Preview failed to stop cleanly"
        finally:
            if server.poll() is None:
                server.kill()
                server.wait()


def check_layout(page, name, screenshots):
    for width in (320, 390, 768, 1280):
        page.set_viewport_size({"width": width, "height": 900})
        page.evaluate(
            "() => new Promise(resolve => requestAnimationFrame(() => "
            "requestAnimationFrame(() => resolve(true))))"
        )
        if screenshots and width in (390, 1280):
            page.screenshot(path=screenshots / f"{name}-{width}.png", full_page=True)
        content = page.evaluate("document.documentElement.scrollWidth")
        assert content <= width + 1, (name, width, content)


def workbook(page, label):
    with page.expect_download() as download:
        page.get_by_role("button", name=label).click()
    with download.value.path().open("rb") as stream:
        return load_workbook(stream, data_only=True)


def exercise(page, screenshots):
    errors = []

    def record_error(error):
        details = f"{page.url} {page.viewport_size} {error.stack or error.message}"
        print(details, flush=True)
        errors.append(details)

    page.on("pageerror", record_error)
    page.goto(URL)
    expect(page.get_by_role("button", name="词典 · 快速")).to_be_enabled()
    expect(page.get_by_role("button", name="本地 AI · 细粒度")).to_be_disabled()
    page.locator(".advanced-options summary").click()
    check_layout(page, "home", screenshots)
    page.get_by_role("button", name="体验模拟示例").click()
    title = page.locator(".video-identity h2")
    expect(title).to_contain_text("从海岸到星空", timeout=30000)
    expect(page.locator(".peak-choice")).to_have_count(5)
    page.locator(".peak-choice").nth(1).click()
    expect(page.locator(".message-line").first).to_be_visible()
    expect(page.locator(".timeline-panel canvas").first).to_be_visible()
    check_layout(page, "analysis", screenshots)
    # Exercise a second sequence after initial chart rendering has settled.
    check_layout(page, "analysis", None)
    book = workbook(page, "导出 Excel")
    assert len(book.sheetnames) == 8, book.sheetnames
    assert dict(book["视频概览"].values)["本次分析弹幕数"] == 374

    page.context.clear_cookies()
    upload = page.locator("#xml-file")
    upload.set_input_files({"name": "invalid.xml", "mimeType": "text/xml", "buffer": b"<i/>"})
    expect(page.locator(".error-banner")).to_contain_text("未获取到可分析的弹幕数据")
    expect(title).to_contain_text("从海岸到星空")
    upload.set_input_files(ROOT / "docs/sample-danmaku.xml")
    expect(title).to_have_text("sample-danmaku.xml")
    expect(page.locator(".history-item")).to_have_count(2)
    page.get_by_role("button", name="多视频对比").click()
    page.get_by_role("button", name="对比最近两项").click()
    expect(page.locator(".compare-report h1")).to_have_text("对比结果")
    expect(page.locator(".compare-stats")).to_contain_text("386")
    check_layout(page, "comparison", screenshots)
    book = workbook(page, "导出对比报告")
    assert len(book.sheetnames) == 3, book.sheetnames
    assert book["选中项汇总"]["B2"].value == 386
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with preview(), sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            for motion in ("reduce", "no-preference"):
                page = browser.new_page(reduced_motion=motion)
                try:
                    exercise(page, args.screenshots if motion == "reduce" else None)
                except Exception:
                    if args.screenshots:
                        page.screenshot(path=args.screenshots / f"failure-{motion}.png")
                    raise
                finally:
                    page.close()
        finally:
            browser.close()
    print("Preview startup, analysis, imports, exports, comparison and shutdown passed.")


if __name__ == "__main__":
    main()
