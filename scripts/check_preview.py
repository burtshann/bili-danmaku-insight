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
def preview(with_model=False):
    # Never send --stop to a server already running in a user's checkout.
    # On POSIX, allow a previous run's TIME_WAIT sockets but reject live listeners.
    with socket.create_server(("127.0.0.1", 8765)):
        pass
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
        if with_model:
            import setup_emotion

            model_dir = setup_emotion.ROOT
            target = backend / model_dir.relative_to(ROOT / "backend")
            target.mkdir(parents=True)
            for name in setup_emotion.WEIGHTS:
                shutil.copy(model_dir / Path(name).name, target)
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
            # A sticky header otherwise covers the selected panel in full-page captures.
            page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
            page.screenshot(path=screenshots / f"{name}-{width}.png", full_page=True)
        content = page.evaluate("document.documentElement.scrollWidth")
        assert content <= width + 1, (name, width, content)


def workbook(page, label):
    with page.expect_download() as download:
        page.get_by_role("button", name=label).click()
    with download.value.path().open("rb") as stream:
        return load_workbook(stream, data_only=True)


def check_fine_export(book):
    overview = dict(book["视频概览"].values)
    assert overview["统计方法"] == "mmbert-zh-dm-v2"
    assert overview["复读窗口（秒，至少 3 条同文）"] == 10
    assert "待判断原因" in next(book["片段弹幕"].values)
    counts = {row[0]: row[1] for row in list(book["细粒度情绪"].values)[1:]}
    assert len(counts) == 13 and {"中性", "待判断"} <= counts.keys()
    header, *buckets = book["情绪热力图"].values
    for column, label in enumerate(header[2:], start=2):
        assert sum(row[column] for row in buckets) == counts[label], label


def exercise(page, screenshots, with_model=False):
    errors = []

    def record_error(error):
        details = f"{page.url} {page.viewport_size} {error.stack or error.message}"
        print(details, flush=True)
        errors.append(details)

    page.on("pageerror", record_error)
    page.goto(URL)
    expect(page.get_by_role("button", name="词典 · 快速")).to_be_enabled()
    fine = page.get_by_role("button", name="本地 AI · 细粒度")
    if with_model:
        expect(fine).to_be_enabled()
        fine.click()
    else:
        expect(fine).to_be_disabled()
    page.locator(".advanced-options summary").click()
    check_layout(page, "home", screenshots)
    page.get_by_role("button", name="体验模拟示例").click()
    title = page.locator(".video-identity h2")
    expect(title).to_contain_text("从海岸到星空", timeout=30000)
    expect(page.locator(".peak-choice")).to_have_count(5)
    page.locator(".peak-choice").nth(1).click()
    expect(page.locator(".message-line").first).to_be_visible()
    timeline = page.locator(".timeline-panel canvas").first
    expect(timeline).to_be_visible()
    # The strongest demo peak is near 151 s, halfway through the five-minute video.
    timeline.click()
    expect(page.locator(".peak-choice").first).to_have_attribute("aria-pressed", "true")
    if with_model:
        expect(page.locator(".heat-row")).to_have_count(13)
        page.locator(".fine-map").get_by_role("button", name="待判断").click()
        expect(page.locator(".fine-explore b")).to_contain_text("待判断")
        page.locator(".heat-row.current .heat-track").click()
        page.get_by_role("button", name="定位最高峰").click()
    check_layout(page, "analysis", screenshots)
    # Exercise a second sequence after initial chart rendering has settled.
    check_layout(page, "analysis", None)
    book = workbook(page, "导出 Excel")
    assert len(book.sheetnames) == (11 if with_model else 8), book.sheetnames
    if with_model:
        check_fine_export(book)
    overview = dict(book["视频概览"].values)
    assert overview["本次分析弹幕数"] == 374
    assert overview["时间轴分段（秒）"] == 10
    assert overview["高峰窗口（秒）"] == 3
    assert overview["高峰片段数"] == 5

    page.context.clear_cookies()
    upload = page.locator("#xml-file")
    upload.set_input_files({"name": "invalid.xml", "mimeType": "text/xml", "buffer": b"<i/>"})
    expect(page.locator(".error-banner")).to_contain_text("未获取到可分析的弹幕数据")
    expect(title).to_contain_text("从海岸到星空")
    upload.set_input_files(ROOT / "docs/sample-danmaku.xml")
    expect(title).to_have_text("sample-danmaku.xml", timeout=30000)
    expect(page.locator(".history-item")).to_have_count(2)
    search = page.get_by_role("searchbox", name="搜索最近分析")
    search.fill("SAMPLE")
    expect(page.locator(".history-item")).to_have_count(1)
    expect(page.locator(".history-item")).to_contain_text("sample-danmaku.xml")
    mode = page.get_by_label("筛选历史情绪模式")
    mode.select_option("rules" if with_model else "fine")
    expect(page.locator(".history-empty")).to_have_text("没有匹配的分析记录")
    mode.select_option("")
    search.fill("")
    expect(page.locator(".history-item")).to_have_count(2)
    page.get_by_role("button", name="多视频对比").click()
    page.get_by_role("button", name="对比最近两项").click()
    expect(page.locator(".compare-report h1")).to_have_text("对比结果")
    expect(page.locator(".compare-stats")).to_contain_text("386")
    check_layout(page, "comparison", screenshots)
    book = workbook(page, "导出对比报告")
    assert len(book.sheetnames) == (4 if with_model else 3), book.sheetnames
    if with_model:
        expect(page.locator(".compare-fine h2")).to_have_text("细粒度情绪对比")
        rows = list(book["细粒度对比"].values)[1:]
        assert any(row[0] == "合计" for row in rows)
        assert all(row[6] == "mmbert-zh-dm-v2" for row in rows)
    assert book["选中项汇总"]["B2"].value == 386
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--with-model", action="store_true", help="Use installed ONNX weights")
    parser.add_argument("--chromium", type=Path, help="Use an existing Chromium executable")
    args = parser.parse_args()
    if args.with_model:
        sys.path.insert(0, str(ROOT / "backend"))
    with preview(args.with_model), sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=args.chromium)
        try:
            for motion in ("reduce", "no-preference"):
                page = browser.new_page(reduced_motion=motion)
                try:
                    exercise(page, args.screenshots if motion == "reduce" else None, args.with_model)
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
