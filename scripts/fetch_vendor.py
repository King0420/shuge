"""下载并解压内置内核 vendor/zlib.exe（来自上游 heartleo/zlib 官方发布）。

仓库里不放 19 MB 的二进制，克隆后先跑一次这个脚本即可构建：

    python scripts/fetch_vendor.py            # 取最新版
    python scripts/fetch_vendor.py v0.0.16    # 指定版本
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO = "heartleo/zlib"
ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "vendor" / "zlib.exe"
UA = "shuge-fetch-vendor/1.0"
ASSET_HINTS = ("windows_x86_64.zip", "windows_amd64.zip")


def api(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def find_asset(tag: str = "") -> tuple[str, str]:
    suffix = f"tags/{tag}" if tag else "latest"
    release = api(f"https://api.github.com/repos/{REPO}/releases/{suffix}")
    name = release.get("tag_name", "")
    for asset in release.get("assets", []):
        label = asset.get("name", "")
        if any(hint in label for hint in ASSET_HINTS):
            return name, asset["browser_download_url"]
    raise SystemExit(
        f"发布 {name} 里没找到 Windows x86_64 包，可手动下载后放到 {DEST}"
    )


def main() -> int:
    tag = sys.argv[1] if len(sys.argv) > 1 else ""
    version, url = find_asset(tag)
    print(f"上游版本 {version}")
    print(f"下载 {url}")
    DEST.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "zlib.zip"
        request = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(request, timeout=120) as response, archive.open("wb") as handle:
            shutil.copyfileobj(response, handle)
        print(f"已下载 {archive.stat().st_size / 1048576:.1f} MB")
        with zipfile.ZipFile(archive) as bundle:
            member = next(
                (item for item in bundle.namelist() if item.lower().endswith("zlib.exe")),
                None,
            )
            if not member:
                raise SystemExit("压缩包里没有 zlib.exe")
            with bundle.open(member) as src, DEST.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    if os.name != "nt":
        DEST.chmod(0o755)
    print(f"完成：{DEST} ({DEST.stat().st_size / 1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
