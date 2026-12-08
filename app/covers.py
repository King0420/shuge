"""给下载历史补封面。

内核的 `history` 命令只返回 id / 书名 / 作者 / 格式 / 大小，没有 cover 字段，
所以历史页只能显示色块占位。搜索、推荐、榜单用的是另一套接口，自带 cover。

封面地址是内容哈希（如 s3proxy-*.cdn-zlib.sk/covers299/collections/genesis/<sha>.jpg），
无法由书名或 id 推算，只能回查一次书籍详情：`GET {domain}/eapi/book/{id}/{hash}`
（下载时已经用同一个接口取直链，会话 cookie 也是现成的）。

为避免每次翻页都发 50 个请求，这里把结果缓存到 `%APPDATA%\\Shuge\\covers.json`，
并给整批补全设一个总时限，没赶上的留空、下次再补。
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

CACHE_VERSION = 1
MAX_ENTRIES = 1500
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
# 内核用这个占位图表示"这本书没有封面"，别当成真封面
_PLACEHOLDER = "/img/cover-not-exists.png"


def _opener(proxy: str = ""):
    proxy = (proxy or "").strip()
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    # 没填代理就跟着系统走，别把系统代理（公司网络/代理软件）绕过去
    return urllib.request.build_opener()


def _cookie_header(session: dict) -> str:
    cookies = (session or {}).get("cookies") or {}
    if not isinstance(cookies, dict):
        return ""
    return "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v is not None)


def split_id(book_id: str) -> tuple[str, str]:
    """`3644725:958ae3:958ae3` → ("3644725", "958ae3")。"""
    parts = (book_id or "").split(":")
    if len(parts) >= 2 and parts[0] and parts[1]:
        return parts[0], parts[1]
    return "", ""


def fetch(session: dict, domain: str, book_id: str, proxy: str = "", timeout: float = 6.0) -> str:
    """取一本书的封面地址；失败或没有封面时返回空串。"""
    number, digest = split_id(book_id)
    if not number or not digest:
        return ""
    base = (domain or (session or {}).get("domain") or "").rstrip("/")
    if not base:
        return ""
    url = f"{base}/eapi/book/{urllib.parse.quote(number)}/{urllib.parse.quote(digest)}"
    request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    cookie = _cookie_header(session)
    if cookie:
        request.add_header("Cookie", cookie)
    try:
        with _opener(proxy).open(request, timeout=timeout) as response:
            raw = response.read(1 << 20)
    except (OSError, ValueError, urllib.error.URLError):
        return ""
    try:
        data = json.loads(raw)
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    book = data.get("book") if isinstance(data.get("book"), dict) else data
    cover = book.get("cover") or ""
    if not isinstance(cover, str):
        return ""
    cover = cover.strip()
    if not cover or cover.endswith(_PLACEHOLDER) or cover == _PLACEHOLDER:
        return ""
    if cover.startswith("/"):
        return base + cover
    if cover.startswith(("http://", "https://")):
        return cover
    return ""


def resolve(
    session: dict,
    domain: str,
    book_ids: list[str],
    proxy: str = "",
    workers: int = 4,
    deadline: float = 25.0,
) -> dict[str, str]:
    """并发补全一批封面，整体不超过 deadline 秒。返回 {book_id: cover}。"""
    todo = [bid for bid in dict.fromkeys(book_ids) if bid]
    if not todo:
        return {}
    found: dict[str, str] = {}
    pool = ThreadPoolExecutor(max_workers=min(workers, len(todo)), thread_name_prefix="cover")
    future_map = {pool.submit(fetch, session, domain, bid, proxy): bid for bid in todo}
    try:
        for future in as_completed(future_map, timeout=deadline):
            bid = future_map[future]
            try:
                cover = future.result()
            except Exception:  # noqa: BLE001 - 单本失败不影响整批
                continue
            if cover:
                found[bid] = cover
    except TimeoutError:
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return found


QUEUE_NAME = "covers.queue.json"


def enqueue(base: Path, domain: str, proxy: str, book_ids: list[str]) -> None:
    """把待补的书号写进队列文件，交给独立进程处理。"""
    path = base / QUEUE_NAME
    existing: list[str] = []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            existing = [item for item in raw.get("ids") or [] if isinstance(item, str)]
    except (OSError, ValueError):
        pass
    merged = list(dict.fromkeys([*existing, *book_ids]))
    payload = {"domain": domain, "proxy": proxy, "ids": merged}
    try:
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass


def _drain(base: Path) -> dict | None:
    path = base / QUEUE_NAME
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    try:
        path.unlink()
    except OSError:
        pass
    return raw if isinstance(raw, dict) else None


def run_worker(base: Path) -> int:
    """独立进程入口：把队列里的封面补完，写进缓存就退出。

    单独开进程是为了让主程序完全不参与批量联网 —— 之前在主进程里并发拉封面，
    累计几十次之后内核会突然起不来（瞬间退出、无输出），把搜索和历史一起拖坏。
    """
    from . import downloader  # 延迟导入，避免模块级循环依赖
    from . import coverstore

    job = _drain(base)
    if not job:
        return 0
    ids = [item for item in job.get("ids") or [] if split_id(item)[0]]
    if not ids:
        return 0
    store = coverstore.Store(base / "covers")
    try:
        session = downloader.load_session()
    except Exception:  # noqa: BLE001 - 没登录就没什么可补的
        return 0
    cache = Cache(base / "covers.json")
    domain = job.get("domain") or (session.get("domain") or "")
    proxy = job.get("proxy") or ""
    for start in range(0, len(ids), 8):
        chunk = [item for item in ids[start:start + 8] if not cache.get(item)]
        if not chunk:
            continue
        found = resolve(session, domain, chunk, proxy, workers=6, deadline=45)
        if found:
            # 先把快的图落盘再公布地址：界面拿到地址时本地常已经有图，
            # 不会出现"地址有了、图还在从 CDN 路上"的白块。
            # 只等 8 秒，慢图不拖累整页，交给页面按需再取。
            coverstore.warm(
                store,
                {f"id:{book_id}": cover for book_id, cover in found.items()},
                referer=domain,
                proxy=proxy,
                deadline=8,
            )
        cache.put(found, [item for item in chunk if item not in found])
    return 0


class Cache:
    """封面地址的本地缓存：命中记地址，没封面也记一笔（一段时间内不再重试）。

    写盘用临时文件替换，避免半截 JSON。
    """

    MISS_TTL = 30 * 60  # 暂时没取到的，半小时后再试，避免每次翻页都重问

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._items: dict[str, dict] = self._load()
        self._mtime = self._stat()

    def _stat(self) -> float:
        try:
            return self.path.stat().st_mtime
        except OSError:
            return 0.0

    def _reload_if_changed(self) -> None:
        """补封面是另一个进程写的，这里按文件修改时间重读，别拿旧快照当真理。"""
        mtime = self._stat()
        if mtime and mtime != self._mtime:
            self._mtime = mtime
            self._items = self._load()

    def _load(self) -> dict:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        items = raw.get("items") if isinstance(raw, dict) else None
        if not isinstance(items, dict):
            return {}
        clean: dict[str, dict] = {}
        for key, value in items.items():
            if isinstance(value, str):  # 旧格式：只有地址
                if value:
                    clean[key] = {"u": value, "t": 0}
            elif isinstance(value, dict):
                clean[key] = {"u": str(value.get("u") or ""), "t": float(value.get("t") or 0)}
        return clean

    def get(self, book_id: str) -> str:
        with self._lock:
            self._reload_if_changed()
            return (self._items.get(book_id) or {}).get("u", "")

    def ignored(self, book_id: str) -> bool:
        """最近确认过没有封面，先别再问。"""
        with self._lock:
            self._reload_if_changed()
            entry = self._items.get(book_id)
            if not entry or entry.get("u"):
                return False
            return time.time() - float(entry.get("t") or 0) < self.MISS_TTL

    def put(self, mapping: dict[str, str], misses: list[str] | None = None) -> None:
        if not mapping and not misses:
            return
        now = time.time()
        with self._lock:
            for book_id, cover in mapping.items():
                self._items[book_id] = {"u": cover, "t": now}
            for book_id in misses or []:
                self._items[book_id] = {"u": "", "t": now}
            if len(self._items) > MAX_ENTRIES:
                for key in list(self._items)[: len(self._items) - MAX_ENTRIES]:
                    self._items.pop(key, None)
            payload = {"version": CACHE_VERSION, "items": self._items}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix(".json.tmp")
            temp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            temp.replace(self.path)
        except OSError:
            pass

