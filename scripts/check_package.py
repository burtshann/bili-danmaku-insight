"""Unpack a locally built preview and check installation, startup, history and stop."""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import ProxyHandler, build_opener
from zipfile import ZipFile

from package_preview import FOLDER

URL = "http://127.0.0.1:8765/"


def exercise(folder):
    env = dict(os.environ, INSIGHTS_UNATTENDED="1", PYTHONUTF8="1")

    def command(action):
        if os.name == "nt":
            return ["cmd.exe", "/d", "/c", f"{action}-Insights.cmd"]
        flags = {"Start": [], "Stop": ["--stop"], "Check": ["--check"]}
        return [sys.executable, "backend/local_preview.py", *flags[action]]

    client = build_opener(ProxyHandler({}))
    with socket.create_server(("127.0.0.1", 8765)):
        pass
    if os.name == "nt":
        subprocess.run(command("Install"), cwd=folder, env=env, check=True, timeout=360)
    subprocess.run(command("Check"), cwd=folder, env=env, check=True, timeout=60)
    for attempt in range(2):
        server = subprocess.Popen(command("Start"), cwd=folder, env=env)
        try:
            for _ in range(150):
                if server.poll() is not None:
                    raise RuntimeError("Preview exited unexpectedly")
                try:
                    with client.open(URL + "api/v1/health/", timeout=2) as result:
                        assert json.load(result)["status"] == "ok"
                        break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError("Preview did not become ready")
            with client.open(URL, timeout=5) as result:
                assert b'content="localpreview"' in result.read()
            with client.open(URL + "api/v1/analyses/history/", timeout=5) as result:
                assert json.load(result)["items"] == []
            assert (folder / "backend/preview.sqlite3").is_file()
            print(f"Packaged preview startup {attempt + 1} passed.")
        finally:
            try:
                subprocess.run(command("Stop"), cwd=folder, env=env, check=True, timeout=15)
                assert server.wait(timeout=15) == 0
            finally:
                if server.poll() is None:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="insight test ") as tmp, ZipFile(args.archive) as archive:
        for name in archive.namelist():
            assert name.startswith(FOLDER + "/") and ".." not in Path(name).parts
            assert Path(name).suffix in {
                ".cmd",
                ".py",
                ".txt",
                ".html",
                ".js",
                ".css",
                ".png",
                ".xml",
            }
            assert all(
                part not in name for part in ("cookie/", "download/", "emotion-model/", ".venv/")
            )
        archive.extractall(tmp)
        exercise(Path(tmp) / FOLDER)


if __name__ == "__main__":
    main()
