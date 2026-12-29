"""开发用：无头 Edge + CDP 截图/交互探针（不随软件发布）。

用法：
    python tools/preview.py http://127.0.0.1:18081 out.png --wait 6000
    python tools/preview.py http://127.0.0.1:18081 out.png --js "document.querySelector('#nav .nav-item[data-view=settings]').click()"
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websocket

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]


def find_browser() -> str:
    for path in EDGE_PATHS:
        if Path(path).exists():
            return path
    raise SystemExit("找不到 Edge/Chrome")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Session:
    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"
        for _ in range(80):
            try:
                with urllib.request.urlopen(self.base + "/json/version", timeout=1):
                    break
            except Exception:
                time.sleep(0.25)
        pages = json.loads(urllib.request.urlopen(self.base + "/json", timeout=5).read())
        page = next((p for p in pages if p.get("type") == "page"), pages[0])
        self.ws = websocket.create_connection(page["webSocketDebuggerUrl"], timeout=40)
        self.seq = 0
        self.send("Page.enable")
        self.send("Runtime.enable")

    def send(self, method: str, **params):
        self.seq += 1
        self.ws.send(json.dumps({"id": self.seq, "method": method, "params": params}))
        while True:
            message = json.loads(self.ws.recv())
            if message.get("id") == self.seq:
                if "error" in message:
                    raise RuntimeError(message["error"])
                return message.get("result", {})

    def goto(self, url: str):
        self.send("Page.navigate", url=url)

    def js(self, expression: str):
        result = self.send("Runtime.evaluate", expression=expression, awaitPromise=True, returnByValue=True)
        return result.get("result", {}).get("value")

    def shot(self, path: Path):
        data = self.send("Page.captureScreenshot", format="png")["data"]
        path.write_bytes(base64.b64decode(data))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("url")
    parser.add_argument("out")
    parser.add_argument("--wait", type=int, default=4000, help="首屏等待毫秒")
    parser.add_argument("--js", action="append", default=[], help="加载后执行的脚本（可多次）")
    parser.add_argument("--after", type=int, default=2500, help="每个脚本执行后等待毫秒")
    parser.add_argument("--width", type=int, default=1240)
    parser.add_argument("--height", type=int, default=840)
    parser.add_argument("--dark", action="store_true", help="模拟系统深色模式")
    args = parser.parse_args()

    port = free_port()
    profile = tempfile.mkdtemp(prefix="shuge-cdp-")
    proc = subprocess.Popen(
        [
            find_browser(),
            "--headless=new",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={profile}",
            f"--window-size={args.width},{args.height}",
            "--no-first-run",
            "--disable-extensions",
            "--hide-scrollbars",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        session = Session(port)
        session.send("Emulation.setDeviceMetricsOverride", width=args.width, height=args.height,
                     deviceScaleFactor=1, mobile=False)
        if args.dark:
            session.send("Emulation.setEmulatedMedia",
                         features=[{"name": "prefers-color-scheme", "value": "dark"}])
        session.goto(args.url)
        time.sleep(args.wait / 1000)
        for script in args.js:
            value = session.js(script)
            if value is not None:
                print(json.dumps(value, ensure_ascii=False)[:2000])
            time.sleep(args.after / 1000)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        session.shot(out)
        print(f"saved {out}")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
