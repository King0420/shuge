"""QR-code login for WeRead, driven by the bundled CLI.

`zlib weread login` prints a block-character QR code to stdout and then blocks
until WeChat confirms it. We run it as a child process, turn its block art into
a module matrix the UI can draw as SVG, and forward the login state.
"""

from __future__ import annotations

import subprocess
import threading
import time

from .zlibcli import Zlib, ZlibError, clean_text, humanize

# The block characters the CLI uses: two stacked modules per cell.
TOP = "\u2580"     # ▀
BOTTOM = "\u2584"  # ▄
FULL = "\u2588"    # █
ART_CHARS = {" ", TOP, BOTTOM, FULL}

READY_HINT = "scan this code with wechat"
SCANNED_HINT = "scanned"
SESSION_LIMIT = 330.0  # the CLI gives up on its own after five minutes


class WeReadLogin:
    """One QR login attempt at a time, polled by the UI."""

    def __init__(self, cli: Zlib):
        self.cli = cli
        self.lock = threading.Lock()
        self.state = "idle"  # idle | starting | waiting | scanned | done | failed
        self.rows: list[str] = []
        self.account = ""
        self.error = ""
        self.detail = ""
        self._proc: subprocess.Popen | None = None
        self._started = 0.0

    # ---------------------------------------------------------------- public
    def snapshot(self) -> dict:
        with self.lock:
            return {
                "state": self.state,
                "qr": {"rows": list(self.rows)} if self.rows else None,
                "account": self.account,
                "error": self.error,
                "detail": self.detail,
            }

    def start(self) -> dict:
        with self.lock:
            if self.state in ("starting", "waiting", "scanned"):
                # Already waiting for a scan: hand back the same code.
                return {
                    "state": self.state,
                    "qr": {"rows": list(self.rows)} if self.rows else None,
                    "account": self.account,
                    "error": self.error,
                    "detail": self.detail,
                }
            self.rows, self.error, self.detail, self.account = [], "", "", ""
            self.state = "starting"
            self._started = time.time()
            threading.Thread(target=self._run, name="weread-login", daemon=True).start()
            return {
                "state": self.state,
                "qr": None,
                "account": "",
                "error": "",
                "detail": "",
            }

    def cancel(self) -> None:
        with self.lock:
            proc = self._proc
            self._proc = None
            if self.state in ("starting", "waiting", "scanned"):
                self.state = "idle"
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass

    def logout(self) -> None:
        self.cancel()
        self.cli.weread_logout()
        with self.lock:
            self.rows, self.error, self.detail, self.account = [], "", "", ""
            self.state = "idle"

    # --------------------------------------------------------------- internals
    def _set(self, **changes) -> None:
        with self.lock:
            for key, value in changes.items():
                setattr(self, key, value)

    def _run(self) -> None:
        try:
            proc = self.cli.popen(["weread", "login"])
        except (ZlibError, OSError) as exc:
            self._set(
                state="failed",
                error=getattr(exc, "message", "") or "无法启动登录组件。",
                detail=str(exc),
            )
            return

        with self.lock:
            cancelled = self.state == "idle"
            self._proc = proc
        if cancelled:
            try:
                proc.kill()
            except OSError:
                pass
            return

        notes: list[str] = []
        start = time.time()

        def read_stderr() -> None:
            for raw in proc.stderr or []:
                line = clean_text(raw).strip()
                if not line:
                    continue
                notes.append(line)
                if SCANNED_HINT in line.lower():
                    self._set(state="scanned")

        err_thread = threading.Thread(target=read_stderr, name="weread-stderr", daemon=True)
        err_thread.start()

        art: list[str] = []
        seen_text = False
        for raw in proc.stdout or []:
            line = clean_text(raw.rstrip("\r\n"))
            stripped = line.strip()
            if not seen_text:
                # Blank cells belong to the code's quiet zone, so keep them.
                if not stripped or all(ch in ART_CHARS for ch in line):
                    art.append(line)
                    continue
                seen_text = True
                rows = _matrix(art)
                if rows:
                    self._set(rows=rows, state="waiting")
            if not stripped:
                continue
            if READY_HINT in stripped.lower():
                continue
            if SCANNED_HINT in stripped.lower():
                self._set(state="scanned")
                continue
            notes.append(stripped)

        if art and not seen_text:
            rows = _matrix(art)
            if rows:
                self._set(rows=rows, state="waiting")

        try:
            code = proc.wait(timeout=SESSION_LIMIT)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except OSError:
                pass
            proc.wait()
            self._set(state="failed", error="二维码已过期，请刷新后重新扫码。", detail="timeout")
            return

        err_thread.join(timeout=3)
        elapsed = time.time() - start
        with self.lock:
            cancelled = self.state == "idle"
            self._proc = None
        if cancelled:
            return

        if code == 0:
            account = ""
            try:
                account = self.cli.weread_account()
            except ZlibError:
                pass
            self._set(state="done", account=account or "已登录", rows=[])
            return

        detail = clean_text("\n".join(notes))[-600:]
        message = humanize(detail, code)
        low = detail.lower()
        if "expired" in low or elapsed >= SESSION_LIMIT - 5:
            message = "二维码已过期，请刷新后重新扫码。"
        elif "cancel" in low:
            message = "已取消登录。"
        self._set(state="failed", error=message, detail=detail)

    def restart(self) -> dict:
        self.cancel()
        return self.start()


def _matrix(art: list[str]) -> list[str]:
    """Turn the block art into one string of '0'/'1' per QR module row."""
    width = max((len(line) for line in art), default=0)
    if width < 8:
        return []
    rows: list[str] = []
    for line in art:
        line = line.ljust(width)
        rows.append("".join("1" if ch in (TOP, FULL) else "0" for ch in line))
        rows.append("".join("1" if ch in (BOTTOM, FULL) else "0" for ch in line))
    return rows
