"""Thin, blocking wrapper around the bundled `zlib` CLI.

Every network operation the GUI performs goes through this module so that the
rest of the app only ever deals with Python dicts and Chinese error strings.
"""

from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

LANGUAGES = [
    ("chinese", "中文"),
    ("english", "英文"),
    ("japanese", "日文"),
    ("korean", "韩文"),
    ("french", "法文"),
    ("german", "德文"),
    ("spanish", "西班牙文"),
    ("russian", "俄文"),
    ("italian", "意大利文"),
    ("portuguese", "葡萄牙文"),
]

EXTENSIONS = ["epub", "pdf", "mobi", "azw3", "fb2", "txt", "djvu", "rtf"]

ORDERS = [
    ("popular", "最热门"),
    ("bestmatch", "最匹配"),
    ("date", "最新上传"),
    ("year", "出版年份"),
    ("titleA", "书名 A→Z"),
    ("filesize", "文件最大"),
]


class ZlibError(Exception):
    """A failure with a message that is safe to show to an end user."""

    def __init__(self, message: str, detail: str = "", kind: str = "error"):
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.kind = kind  # error | auth | network

    def as_dict(self) -> dict:
        return {"message": self.message, "detail": self.detail, "kind": self.kind}


def app_root() -> Path:
    """Directory that holds the shipped resources (works frozen and from source)."""
    frozen = getattr(sys, "frozen", False)
    if frozen:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def find_cli() -> Path:
    here = Path(sys.executable).parent if getattr(sys, "frozen", False) else app_root()
    candidates = [
        app_root() / "zlib.exe",
        here / "zlib.exe",
        here / "vendor" / "zlib.exe",
        app_root() / "vendor" / "zlib.exe",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise ZlibError(
        "找不到内置的 zlib 组件（zlib.exe）。请重新安装本软件。",
        "searched: " + ", ".join(str(c) for c in candidates),
    )


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    path = Path(base) / "Shuge"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _decode(raw: bytes) -> str:
    for encoding in ("utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _log_failure(exe: Path, args: list[str], proc, started: float, attempt: int) -> None:
    """内核非零退出时留一行现场：排查"错误码 5"这类无输出退出用。"""
    try:
        path = data_dir() / "kernel.log"
        if path.is_file() and path.stat().st_size > 262144:
            path.write_text("", encoding="utf-8")
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        line = (
            f"{stamp} rc={proc.returncode} {time.time() - started:.2f}s try={attempt} "
            f"exe={exe} exists={exe.is_file()} args={' '.join(args)[:200]} "
            f"stdout={_decode(proc.stdout)[:120]!r} stderr={_decode(proc.stderr)[:300]!r}\n"
        )
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line)
    except Exception:  # noqa: BLE001 - 日志失败不影响主流程
        pass


AUTH_HINTS = (
    "not logged in",
    "no session",
    "session expired",
    "unauthorized",
    "authorization failed",
    "invalid credentials",
    "login failed",
    "please log in",
)
NETWORK_HINTS = (
    "no domain",
    "no such host",
    "connection refused",
    "connection reset",
    "timeout",
    "timed out",
    "network is unreachable",
    "tls",
    "proxy",
    "challenged",
    "cloudflare",
    "dial tcp",
)


def classify(stderr: str) -> str:
    low = stderr.lower()
    if any(h in low for h in AUTH_HINTS):
        return "auth"
    if any(h in low for h in NETWORK_HINTS):
        return "network"
    return "error"


# 微信读书的拒绝理由：内核把服务端的「errCode + 原始文案」原样透传，这里翻成人话。
WEREAD_CODES = {
    "-2003": "不认这类设备导入本地书籍（服务端限制）",
    "-2041": "要求先在官方 App 里验证，自动导入走不通",
    "-2999": "导入次数用完了（没有会员时最多保留 200 本）",
    "-2014": "请求太频繁，过一会儿再试",
}


def weread_hint(text: str) -> str:
    """把「发送/导入到微信读书」的失败说成人话，认不出来的保留服务端那句中文。"""
    raw = (text or "").strip()
    low = raw.lower()
    for code, hint in WEREAD_CODES.items():
        if f"errcode {code}" in low:
            return hint
    if "not logged in" in low or "no weread" in low:
        return "还没有登录微信读书，请先在「设置 → 账号」里扫码登录。"
    if "expired" in low or "revoked" in low:
        return "微信读书的登录已失效，重新扫码登录一次。"
    if "does not accept this file type" in low:
        return "微信读书不接受这个文件格式。"
    if "too large" in low:
        return "文件超过了微信读书的导入大小上限。"
    if "could not read the file" in low:
        return "微信读书解析不了这个文件，确认它能正常打开，或转成 EPUB。"
    if "verification" in low:
        return "微信读书要求人工验证，只能改用官方 App 导入。"
    match = re.search(r"errCode (-?\d+)\)?\s*:\s*(.+)$", raw, re.S)
    if match:
        return f"微信读书没有接受这次导入（{match.group(1)}）：{match.group(2).strip()[:120]}"
    return raw[:160] if raw else "微信读书导入失败。"


def humanize(stderr: str, code: int | None = None) -> str:
    """Turn the CLI's English diagnostics into something a reader can act on."""
    low = stderr.lower()
    if any(h in low for h in ("incorrect email or password", "invalid credentials", "wrong password")):
        return "邮箱或密码不正确，请检查后重试。"
    if "captcha" in low or "verification" in low:
        return "该线路要求人机验证，请在网页端登录后用 cookies.txt 导入，或换一条线路。"
    if "login failed" in low or "authorization failed" in low:
        return "登录失败，请确认账号密码，或改用 cookies.txt 导入。"
    if "not logged in" in low or "no session" in low:
        return "登录状态已失效，请重新登录。"
    if "no domain" in low or "none of the known domains" in low:
        return "当前网络无法连接任何可用线路，请换一条线路或开启代理。"
    if "challenged" in low or "cloudflare" in low:
        return "该线路被人机验证拦截，请换一条线路。"
    if "proxy" in low:
        return "代理设置有问题，请检查代理地址。"
    if "timeout" in low or "timed out" in low:
        return "连接超时，请检查网络后重试。"
    if "permission denied" in low or "access is denied" in low:
        return "没有写入权限，请换一个下载文件夹。"
    if "cannot find the path specified" in low or "系统找不到指定的路径" in low:
        return "下载文件夹不存在或已被移动，请在设置里重新选一个。"
    if "no space" in low or "disk full" in low:
        return "磁盘空间不足。"
    if "unsupported" in low and "format" in low:
        return "该格式暂不支持。"
    if "quota" in low or "limit" in low:
        return "今日下载额度已用完。"
    if "invalid hash" in low or "book not found" in low or "no such book" in low:
        return "这本书在服务器上找不到了（可能已下架），请刷新列表后换一本。"
    # 优先展示真正的错误行，别把 “Downloading: xxx” 这种进度信息当成原因。
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    noise = ("Downloading:", "Traceback", "goroutine", "panic", "Warning")
    usable = [
        line for line in lines
        if not line.startswith(noise) and not PROGRESS_RE.search(line) and not BYTES_RE.match(line)
    ]
    first = ""
    for line in usable:
        if line.startswith(("✗", "Error", "error:", "failed", "Failed")):
            first = line
            break
    if not first and usable:
        first = usable[0]
    if first:
        first = re.sub(r"^[✗x×]\s*(Error:\s*)?", "", first)
        return f"下载失败：{first[:160]}"
    return f"操作失败（错误码 {code}）。" if code else "操作失败。"


class Zlib:
    """Stateless command runner; credentials live in the CLI's own session file."""

    def __init__(self, exe: Path | None = None):
        self.exe = exe or find_cli()
        self._lock = threading.Lock()
        self._version: str | None = None

    # ---------------------------------------------------------------- plumbing
    def env(self, domain: str = "", proxy: str = "", extra: dict | None = None) -> dict:
        env = os.environ.copy()
        env.setdefault("HOME", str(Path.home()))
        env["NO_COLOR"] = "1"
        env["CLICOLOR"] = "0"
        env["TERM"] = "dumb"
        # 线路不稳时多试几次，比让用户看到“下载失败”好。
        env.setdefault("ZLIB_DOWNLOAD_RETRIES", "4")
        if domain:
            env["ZLIB_DOMAIN"] = domain
        else:
            env.pop("ZLIB_DOMAIN", None)
        if proxy:
            env["ZLIB_PROXY"] = proxy
        else:
            env.pop("ZLIB_PROXY", None)
        if extra:
            env.update({k: v for k, v in extra.items() if v is not None})
        return env

    def run(
        self,
        args: list[str],
        *,
        domain: str = "",
        proxy: str = "",
        timeout: float = 90,
        extra_env: dict | None = None,
    ) -> tuple[int, str, str]:
        cmd = [str(self.exe), *args]
        attempt = 0
        started = time.time()
        while True:
            attempt += 1
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    timeout=timeout,
                    env=self.env(domain, proxy, extra_env),
                    creationflags=CREATE_NO_WINDOW,
                )
            except subprocess.TimeoutExpired:
                raise ZlibError("操作超时，请检查网络后重试。", "timeout: " + " ".join(args), "network")
            except OSError as exc:
                raise ZlibError("无法启动内置组件。", str(exc))
            # 内核偶尔会"瞬间退出 + 无任何输出"（错误码 5，耗时接近 0）：
            # 属于启动失败而非真正的业务错误，隔一会儿重试两三次基本就过了。
            if proc.returncode == 5 and not proc.stderr.strip() and attempt < 3:
                time.sleep(0.3 * attempt)
                continue
            if proc.returncode != 0:
                _log_failure(self.exe, args, proc, started, attempt)
            return proc.returncode, _decode(proc.stdout), _decode(proc.stderr)

    def popen(self, args: list[str], *, domain: str = "", proxy: str = "") -> subprocess.Popen:
        cmd = [str(self.exe), *args]
        return subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            env=self.env(domain, proxy),
            creationflags=CREATE_NO_WINDOW,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )

    def json_call(
        self,
        args: list[str],
        *,
        domain: str = "",
        proxy: str = "",
        timeout: float = 90,
        empty_ok: bool = False,
    ):
        code, out, err = self.run(args, domain=domain, proxy=proxy, timeout=timeout)
        out = out.strip()
        if code != 0:
            raise ZlibError(humanize(err, code), err.strip(), classify(err))
        if not out:
            if empty_ok:
                return None
            raise ZlibError(humanize(err, code), err.strip(), classify(err))
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            # The CLI prints a banner before JSON only in unexpected paths;
            # fall back to the last JSON-looking line.
            for line in reversed(out.splitlines()):
                line = line.strip()
                if line.startswith(("{", "[")):
                    try:
                        return json.loads(line)
                    except json.JSONDecodeError:
                        continue
            raise ZlibError("返回数据无法解析。", out[:400])

    # ---------------------------------------------------------------- commands
    def version(self) -> str:
        # 一次性超时不该被钉成永久的 "unknown"：只有真正解析出结果才缓存。
        if self._version and self._version != "unknown":
            return self._version
        try:
            _, out, _ = self.run(["version"], timeout=20)
            found = re.search(r"v?\d+\.\d+\.\d+", out)
            self._version = found.group(0) if found else "unknown"
        except ZlibError:
            return "unknown"
        return self._version

    def doctor(self, proxy: str = "") -> list[dict]:
        """Return reachable domains; never raises when the list is empty."""
        args = ["doctor", "--json"]
        if proxy:
            args += ["--proxy", proxy]
        try:
            data = self.json_call(args, proxy=proxy, timeout=100)
        except ZlibError as exc:
            if "none of the known domains" in (exc.detail or "").lower():
                return []
            # doctor prints nothing usable when offline: treat as "no lines"
            if exc.kind == "network":
                raise
            return []
        if isinstance(data, dict):
            data = [data]
        result = []
        for item in data or []:
            domain = (item.get("domain") or "").rstrip("/")
            if not domain:
                continue
            result.append({"domain": domain, "status": item.get("status", "healthy")})
        return result

    def login(self, domain: str, email: str, password: str) -> None:
        code, out, err = self.run(
            ["login", "--domain", domain, "--email", email, "--password", password],
            domain=domain,
            timeout=100,
        )
        if code != 0:
            raise ZlibError(humanize(err or out, code), (err or out).strip(), classify(err or out))

    def login_cookies(self, domain: str, cookie_path: str) -> None:
        code, out, err = self.run(
            ["login", "--domain", domain, "--cookies", cookie_path], domain=domain, timeout=100
        )
        if code != 0:
            raise ZlibError(humanize(err or out, code), (err or out).strip(), classify(err or out))

    def logout(self) -> None:
        code, out, err = self.run(["logout"], timeout=40)
        if code != 0:
            raise ZlibError(humanize(err, code), err.strip(), classify(err))

    def profile(self, domain: str = "", proxy: str = "") -> dict:
        return self.json_call(["profile", "--json"], domain=domain, proxy=proxy, timeout=60) or {}

    def search(
        self,
        query: str,
        *,
        page: int = 1,
        count: int = 30,
        exts: list[str] | None = None,
        langs: list[str] | None = None,
        from_year: int = 0,
        to_year: int = 0,
        order: str = "",
        exact: bool = False,
        domain: str = "",
        proxy: str = "",
    ) -> dict:
        args = ["search", query, "--json", "--page", str(page), "--count", str(count)]
        for ext in exts or []:
            args += ["--ext", ext]
        for lang in langs or []:
            args += ["--language", lang]
        if from_year:
            args += ["--from-year", str(from_year)]
        if to_year:
            args += ["--to-year", str(to_year)]
        if order:
            args += ["--order", order]
        if exact:
            args.append("--exact")
        data = self.json_call(args, domain=domain, proxy=proxy, timeout=90)
        return _normalize_books_page(data)

    def _page(self, command: str, page: int, domain: str, proxy: str) -> dict:
        data = self.json_call([command, "--json", "--page", str(page)], domain=domain, proxy=proxy)
        return _normalize_books_page(data)

    def favorites(self, page: int = 1, domain: str = "", proxy: str = "") -> dict:
        return self._page("favorites", page, domain, proxy)

    def history(self, page: int = 1, domain: str = "", proxy: str = "") -> dict:
        data = self.json_call(["history", "--json", "--page", str(page)], domain=domain, proxy=proxy)
        if not isinstance(data, dict):
            return {"books": [], "page": 1, "total_pages": 1}
        items = []
        for item in data.get("items") or []:
            book_id = item.get("id") or ""
            if book_id and item.get("hash"):
                book_id = f"{book_id}:{item['hash']}"
            items.append(
                {
                    "id": book_id,
                    "url": item.get("url", ""),
                    "name": item.get("name", ""),
                    "authors": item.get("authors") or [],
                    "year": (item.get("date") or "")[:4],
                    "extension": item.get("extension", ""),
                    "size": item.get("size", ""),
                    "date": item.get("date", ""),
                }
            )
        return {"books": items, "page": data.get("page", 1), "total_pages": data.get("total_pages", 1)}

    def recommended(self, domain: str = "", proxy: str = "") -> dict:
        return _normalize_books_page(
            self.json_call(["recommended", "--json"], domain=domain, proxy=proxy)
        )

    def most_popular(self, domain: str = "", proxy: str = "") -> dict:
        return _normalize_books_page(
            self.json_call(["most-popular", "--json"], domain=domain, proxy=proxy)
        )

    def weread_account(self) -> str:
        try:
            data = self.json_call(["weread", "whoami", "--json"], timeout=40)
        except ZlibError:
            return ""
        if isinstance(data, dict):
            return data.get("nickname") or data.get("name") or ""
        return ""

    def weread_logout(self) -> None:
        code, out, err = self.run(["weread", "logout"], timeout=40)
        if code != 0:
            raise ZlibError(humanize(err or out, code), (err or out).strip(), classify(err or out))


def _normalize_books_page(data) -> dict:
    """Coerce any book-list payload into {books, page, total_pages}."""
    if isinstance(data, list):
        return {"books": [_normalize_book(b) for b in data], "page": 1, "total_pages": 1}
    if not isinstance(data, dict):
        return {"books": [], "page": 1, "total_pages": 1}
    raw = data.get("books")
    if raw is None:
        raw = data.get("items") or []
    books = [_normalize_book(b) for b in raw]
    page = data.get("page") or 1
    total = data.get("total_pages") or data.get("totalPages") or 1
    try:
        page, total = int(page), int(total)
    except (TypeError, ValueError):
        page, total = 1, 1
    return {"books": books, "page": page, "total_pages": total}


def _normalize_book(raw: dict) -> dict:
    book_id = str(raw.get("id") or "")
    if book_id and raw.get("hash") and ":" not in book_id:
        book_id = f"{book_id}:{raw['hash']}"
    authors = raw.get("authors") or []
    if isinstance(authors, str):
        authors = [authors]
    return {
        "id": book_id,
        "url": raw.get("url") or "",
        "name": (raw.get("name") or "").strip(),
        "authors": [a.strip() for a in authors if a and a.strip()],
        "publisher": raw.get("publisher") or "",
        "year": str(raw.get("year") or ""),
        "language": raw.get("language") or "",
        "extension": (raw.get("extension") or "").lower(),
        "size": raw.get("size") or "",
        "rating": raw.get("rating") or "",
        "quality": raw.get("quality") or "",
        "pages": str(raw.get("pages") or ""),
        "isbn": raw.get("isbn") or raw.get("isbn_13") or "",
        "categories": raw.get("categories") or "",
        "edition": raw.get("edition") or "",
        "description": raw.get("description") or "",
        "cover": raw.get("cover") or "",
    }


PROGRESS_RE = re.compile(r"(\d{1,3})%\s*\(([\d.]+)\s*MB\s*/\s*([\d.]+)\s*MB\)")
BYTES_RE = re.compile(r"^([\d.]+)\s*MB$")


def clean_text(value: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", value or "")
