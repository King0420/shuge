"""Local preferences for the desktop app (independent of the CLI's own config)."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .zlibcli import data_dir

DEFAULT_DOWNLOAD_DIR = str(Path.home() / "Downloads" / "Z-Library")
# 演示模式用的假路径：别把真实用户名/下载位置带到截图和演示里。
DEMO_DOWNLOAD_DIR = r"C:\Users\Reader\Downloads\Z-Library"

DEFAULTS = {
    "domain": "",
    "proxy": "",
    "download_dir": DEFAULT_DOWNLOAD_DIR,
    "ext": [],
    "lang": [],
    "order": "popular",
    "weread": False,
    "page_size": 30,
    "onboarded": False,
    # 线路（镜像域名）相关：用户手动添加的、自动发现的、以及最近一次测试结果
    "custom_domains": [],
    "discovered_domains": [],
    "domain_tests": {},
    # 最近一次「当前线路真挂了才自动换线」的记录，界面上用来解释为什么换了
    "last_autoswitch": {},
    # 上次成功取到的账号资料（不含密码/cookie），线路抖动时先用它撑住界面
    "last_profile": {},
}


class Prefs:
    def __init__(self, path: Path | None = None, persist: bool = True):
        self.path = path or (data_dir() / "config.json")
        self.persist = persist
        self._data = dict(DEFAULTS)
        if self.persist:
            self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = {}
        if isinstance(raw, dict):
            for key, value in raw.items():
                if key in DEFAULTS and value is not None:
                    self._data[key] = value
            # Kindle delivery is gone; drop the setting left by older builds.
            self._data.pop("kindle", None)
        if not self._data.get("download_dir"):
            self._data["download_dir"] = DEFAULT_DOWNLOAD_DIR

    def save(self) -> None:
        if not self.persist:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), "utf-8")
            os.replace(tmp, self.path)
        except OSError:
            pass

    def all(self) -> dict:
        return dict(self._data)

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def update(self, patch: dict) -> dict:
        for key, value in (patch or {}).items():
            if key in DEFAULTS:
                self._data[key] = value
        self.save()
        return self.all()

    def resolve_download_dir(self) -> str:
        return str(Path(self._data.get("download_dir") or DEFAULT_DOWNLOAD_DIR).expanduser())
