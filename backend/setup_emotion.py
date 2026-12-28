"""Fetch a pinned CPU model once. The application never downloads weights."""

import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

MODEL = "Horizon-Labs/multilingual-emotions-small"
REVISION = "15d0dcbd7a1bf94af6449a98215e479926e97cdd"
ROOT = Path(__file__).parent / "emotion-model" / REVISION
WEIGHTS = {
    "thresholds.json": "a223fa19044ebe23d49bf0a123ba4e5ce0c3433ae1f55e694b3ec628a9289761",
    "config.json": "eefc10c623f645fae334fb2e25d6b7d342cfaa1f6347d12bf432d2ad0edf4e58",
    "onnx/model_quantized.onnx": "7fed4f82f2e1c4039452876e87ef948f5eedfdcf45f351470010e0ed65f1e9ee",
    "tokenizer.json": "4379fe7f4a7af10b1ac15ffc8ae90f446f92082393699e9dd54b8c3b5ec0abad",
}
FILES = ["NOTICE", "LICENSE", *WEIGHTS]


def fetch(name):
    path = ROOT / Path(name).name
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and (
        name not in WEIGHTS or hashlib.sha256(path.read_bytes()).hexdigest() == WEIGHTS[name]
    ):
        return
    tmp = path.with_suffix(path.suffix + ".part")
    for attempt in range(3):
        try:
            with requests.get(
                f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}",
                timeout=(12, 60),
                stream=True,
            ) as response:
                response.raise_for_status()
                digest = hashlib.sha256()
                with tmp.open("wb") as out:
                    for chunk in response.iter_content(1024 * 256):
                        out.write(chunk)
                        digest.update(chunk)
            if name in WEIGHTS and digest.hexdigest() != WEIGHTS[name]:
                raise ValueError("checksum mismatch")
            tmp.replace(path)
            print(name, path.stat().st_size, digest.hexdigest(), flush=True)
            return
        except (requests.RequestException, ValueError) as exc:
            print(
                name,
                type(exc).__name__,
                getattr(getattr(exc, "response", None), "status_code", None),
                flush=True,
            )
            if attempt == 2:
                raise RuntimeError("Failed to download " + name) from None
            time.sleep(2 + attempt)


if __name__ == "__main__":
    with ThreadPoolExecutor(max_workers=3) as executor:
        list(executor.map(fetch, FILES))
