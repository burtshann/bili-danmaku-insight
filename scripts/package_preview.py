"""Build a Windows development preview ZIP from tracked runtime files and a clean Vite build."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
FOLDER = "Bili-Danmaku-Insight"
FILES = (
    "Start-Insights.cmd",
    "Install-Insights.cmd",
    "Check-Insights.cmd",
    "Stop-Insights.cmd",
    "backend/local_preview.py",
    "backend/preview_urls.py",
    "backend/setup_emotion.py",
    "backend/requirements.txt",
    "backend/requirements-emotion.txt",
    "backend/myapp/data/stopwords_zh.txt",
    "docs/sample-danmaku.xml",
    "docs/windows-preview.md",
)


def runtime_files():
    yield from FILES
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "backend/djangoProject1", "backend/myapp"], cwd=ROOT
    )
    for name in tracked.decode().split("\0"):
        if name.endswith(".py") and not name.startswith("backend/myapp/tests/"):
            yield name


def package(output):
    version = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))["version"]
    output.mkdir(parents=True, exist_ok=True)
    path = output / f"{FOLDER}-{version}-windows.zip"
    with TemporaryDirectory() as temp:
        dist = Path(temp) / "dist"
        subprocess.run(
            [
                "node",
                "node_modules/vite/bin/vite.js",
                "build",
                "--mode",
                "localpreview",
                "--outDir",
                str(dist),
            ],
            cwd=FRONTEND,
            check=True,
        )
        if 'content="localpreview"' not in (dist / "index.html").read_text(encoding="utf-8"):
            raise RuntimeError("Incorrect preview build")
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
            for name in runtime_files():
                source = ROOT / name
                if name.endswith(".cmd"):
                    archive.writestr(f"{FOLDER}/{name}", source.read_text().replace("\n", "\r\n"))
                else:
                    dest = "README.txt" if name == "docs/windows-preview.md" else name
                    archive.write(source, f"{FOLDER}/{dest}")
            for asset in [
                dist / "index.html",
                dist / "img/about.png",
                *sorted((dist / "assets").glob("*")),
            ]:
                if asset.suffix in {".html", ".png", ".js", ".css"}:
                    archive.write(
                        asset, f"{FOLDER}/frontend/dist/{asset.relative_to(dist).as_posix()}"
                    )
    print(os.fspath(path))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build")
    package(parser.parse_args().output)
