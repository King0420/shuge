"""Byte-accurate downloader that talks to the same EAPI endpoint as the CLI.

Why this exists: the bundled `zlib download` probes several mirrors before it
starts transferring (10-15 seconds of silence on a cold start) and then prints
progress only every 10%. For a 2 MB book that reads as "stuck at 0%, then 10%,
then done", which is exactly what users complained about.

Here we ask the book's own EAPI endpoint for the download link with the CLI's
saved session (usually ~1 second), stream the body ourselves and report
byte-level progress, speed and ETA. Every failure raises `NativeUnavailable`
so the caller can fall back to the CLI unchanged.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)
CHUNK = 65536


class NativeUnavailable(Exception):
    """Direct download isn't possible right now; use the CLI instead."""


class DownloadFailed(Exception):
    """Direct download started but could not finish."""


class Stalled(DownloadFailed):
    """The connection went quiet mid-transfer; carries what we already got."""

    def __init__(self, message: str, written: int = 0, total: int = 0):
        super().__init__(message)
        self.written = written
        self.total = total


class Cancelled(Exception):
    pass


# --------------------------------------------------------------------- session
def session_path() -> Path:
    override = os.environ.get("ZLIB_CONFIG_DIR")
    if override:
        return Path(override) / "session.json"
    candidates = [Path.home() / ".config" / "zlib" / "session.json"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "zlib" / "session.json")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def load_session() -> dict:
    path = session_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise NativeUnavailable("没有找到登录会话")
    if not isinstance(data, dict) or not data.get("cookies") or not data.get("domain"):
        raise NativeUnavailable("会话文件不完整")
    return data


def host_of(url: str) -> str:
    text = (url or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    try:
        return (urllib.parse.urlsplit(text).hostname or "").lower()
    except ValueError:
        return ""


def same_site(a: str, b: str) -> bool:
    """Compare domains loosely so zlib.bz and https://zlib.bz/ match."""
    ha, hb = host_of(a), host_of(b)
    if not ha or not hb:
        return False
    if ha == hb:
        return True
    return ha.removeprefix("www.") == hb.removeprefix("www.")


def _cookie_header(session: dict) -> str:
    cookies = session.get("cookies") or {}
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v is not None)


# ---------------------------------------------------------------------- network
def _opener(proxy: str = ""):
    if proxy:
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    else:
        handler = urllib.request.ProxyHandler()  # 沿用系统环境变量里的代理
    return urllib.request.build_opener(handler)


def _headers(domain: str, cookie: str = "") -> dict:
    headers = {
        "User-Agent": UA,
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }
    if domain:
        headers["Referer"] = domain.rstrip("/") + "/"
    if cookie:
        headers["Cookie"] = cookie
    return headers


def resolve_link(
    session: dict, book_id: str, proxy: str = "", timeout: float = 20, domain: str = ""
) -> dict:
    """Return {url, filename, size, extension} for a book id:hash reference."""
    bid, _, digest = (book_id or "").partition(":")
    if not bid or not digest:
        raise NativeUnavailable("下载编号不完整")
    domain = (domain or session.get("domain") or "").rstrip("/")
    url = f"{domain}/eapi/book/{urllib.parse.quote(bid)}/{urllib.parse.quote(digest)}/file"
    request = urllib.request.Request(
        url,
        headers={
            **_headers(domain, _cookie_header(session)),
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    try:
        with _opener(proxy).open(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise DownloadFailed("登录状态已失效，请重新登录后再下载。")
        if exc.code == 429:
            raise DownloadFailed("请求太频繁了，请稍后再试。")
        raise NativeUnavailable(f"获取直链失败（HTTP {exc.code}）")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NativeUnavailable(f"获取直链失败：{exc}")

    try:
        data = json.loads(raw.decode("utf-8-sig", "replace"))
    except ValueError:
        raise NativeUnavailable("直链接口返回了无法识别的内容")

    if not isinstance(data, dict) or not data.get("success"):
        message = ""
        if isinstance(data, dict):
            message = str(data.get("error") or data.get("message") or "")
        raise NativeUnavailable(message or "服务器没有返回下载直链")

    file_info = data.get("file") or {}
    link = file_info.get("downloadLink") or ""
    if not link:
        raise NativeUnavailable(str(data.get("error") or "这本书暂时没有可用的下载地址"))
    if file_info.get("allowDownload") is False:
        raise DownloadFailed("这本书当前不允许下载（可能受版权限制或额度已用完）。")

    return {
        "url": link,
        "filename": _filename_from_link(link),
        "description": file_info.get("description") or "",
        "author": file_info.get("author") or "",
        "extension": (file_info.get("extension") or "").lower(),
        "size": int(file_info.get("filesize") or 0),
    }


def _filename_from_link(link: str) -> str:
    try:
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query)
    except ValueError:
        return ""
    values = query.get("filename") or query.get("file") or []
    return urllib.parse.unquote(values[0]) if values else ""


# --------------------------------------------------------------------- filename
_MIRROR_SUFFIX = re.compile(
    r"\s*\((?:[^()]*(?:z-library|1lib|z-lib|zlibrary)[^()]*)\)\s*$", re.IGNORECASE
)
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def clean_name(name: str, fallback: str = "book", extension: str = "epub") -> str:
    text = (name or "").strip()
    text = urllib.parse.unquote(text)
    text = _BAD_CHARS.sub("_", text).strip(" .")
    path = Path(text)
    stem = path.stem if path.suffix else text
    suffix = path.suffix or ("." + (extension or "epub").lstrip("."))
    # 线上文件名常带 “(z-library.sk, 1lib.sk, z-lib.sk)” 这类镜像尾巴，去掉更干净。
    previous = None
    while stem and stem != previous:
        previous = stem
        stem = _MIRROR_SUFFIX.sub("", stem).strip(" ._")
    if not stem:
        stem = fallback or "book"
    if len(stem) > 120:
        stem = stem[:120].rstrip(" .")
    return f"{stem}{suffix}"


def pick_name(link: dict, book: dict) -> str:
    extension = (book.get("extension") or link.get("extension") or "epub").lstrip(".")
    fallback = (book.get("name") or "book").strip()
    name = link.get("filename") or ""
    if not name:
        name = f"{fallback}.{extension}"
    cleaned = clean_name(name, fallback, extension)
    if not Path(cleaned).suffix:
        cleaned += "." + extension
    return cleaned


# --------------------------------------------------------------------- transfer
def stream(
    link: str,
    target: Path,
    *,
    domain: str,
    proxy: str = "",
    on_progress=None,
    is_cancelled=None,
    timeout: float = 15,
) -> int:
    """Stream `link` into `target`; returns the number of bytes written."""
    part = target.with_name(target.name + ".part")
    request = urllib.request.Request(link, headers={**_headers(domain), "Accept": "*/*"})
    written = 0
    total = 0
    started = time.time()
    try:
        response = _opener(proxy).open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 410):
            raise DownloadFailed("下载链接已过期，正在重新获取。")
        raise DownloadFailed(f"下载服务器返回 HTTP {exc.code}。")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise DownloadFailed(f"连接下载服务器失败：{exc}")

    with response:
        try:
            total = int(response.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            total = 0
        window: list[tuple[float, int]] = []
        with open(part, "wb") as handle:
            while True:
                if is_cancelled and is_cancelled():
                    raise Cancelled()
                try:
                    chunk = response.read(CHUNK)
                except (TimeoutError, OSError) as exc:
                    raise Stalled(f"下载过程中断：{exc}", written, total)
                if not chunk:
                    break
                handle.write(chunk)
                written += len(chunk)
                now = time.time()
                window.append((now, written))
                del window[:-16]
                speed = _speed(window)
                if on_progress:
                    on_progress(written, total, speed, now - started)
        handle_size = written

    if handle_size == 0:
        part.unlink(missing_ok=True)
        raise DownloadFailed("下载到的文件是空的，请重试。")
    if total and handle_size < total:
        part.unlink(missing_ok=True)
        raise Stalled("下载不完整", handle_size, total)
    os.replace(part, target)
    return handle_size


def _speed(window: list[tuple[float, int]]) -> float:
    if len(window) < 2:
        return 0.0
    (t0, b0), (t1, b1) = window[0], window[-1]
    span = t1 - t0
    if span <= 0:
        return 0.0
    return max(0.0, (b1 - b0) / span)


def fetch(
    session: dict,
    book: dict,
    target_dir: Path,
    *,
    proxy: str = "",
    domains: list[str] | None = None,
    on_progress=None,
    is_cancelled=None,
    on_phase=None,
    attempts: int = 2,
) -> Path:
    """Resolve, download and return the finished file path inside `target_dir`."""
    candidates = [d for d in (domains or []) if d] or [session.get("domain", "")]
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        if is_cancelled and is_cancelled():
            raise Cancelled()
        if on_phase:
            on_phase("link" if attempt == 1 else "retry")
        info = None
        for domain in candidates:
            try:
                info = resolve_link(session, book.get("id", ""), proxy, domain=domain)
                break
            except NativeUnavailable as exc:
                last_error = exc
                continue
        if info is None:
            raise last_error or NativeUnavailable("获取下载直链失败")
        try:
            name = pick_name(info, book)
            target = target_dir / name
            if on_phase:
                on_phase("transfer")
            stream(
                info["url"],
                target,
                domain=session.get("domain", ""),
                proxy=proxy,
                on_progress=on_progress,
                is_cancelled=is_cancelled,
            )
            return target
        except Cancelled:
            raise
        except Stalled as exc:
            last_error = exc
            # 刚连上就断流：再连一次通常还是同样的结果，省下时间直接交给内核兜底。
            early = not exc.total or exc.written < exc.total * 0.15
            if attempt >= attempts or early:
                break
            time.sleep(1.0)
        except DownloadFailed as exc:
            last_error = exc
            if attempt >= attempts:
                break
            time.sleep(1.0)
    raise DownloadFailed(str(last_error) if last_error else "下载失败")
