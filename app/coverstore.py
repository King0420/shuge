"""封面图片的磁盘缓存。

封面地址是「内容哈希 + 镜像域名」，同一本书在不同线路上会给出不同域名
（s3proxy-alp2-covers / cdn-zlib / 当前线路自己的域名…）。
以前缓存按 URL 的 sha1 存，换个线路就整批失效，同一张图要再从网上拉一次。

所以这里改成按「书籍 id」存：只要还是这本书，换哪个镜像都命中本地文件。
文件名是 sha1(key).img，内容类型靠文件头嗅探，不需要索引文件，
查找 O(1)，缓存涨到几千张也不会变慢。
"""

from __future__ import annotations

import hashlib
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

MAX_BYTES = 4 * 1024 * 1024
# 下载失败的书（源站 404、图片被墙）短时间内不再重试，免得每次重绘都卡在这里
MISS_TTL = 10 * 60
# 超过这个数量就按最久未使用的删一批，封面很小，4000 张大约 60–120 MB
KEEP_FILES = 4000
TRIM_EVERY = 200


def sniff(data: bytes) -> str:
    """按文件头判断图片类型：省掉一份"文件名 → Content-Type"的索引。"""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    return "image/jpeg"


def _opener(proxy: str = ""):
    proxy = (proxy or "").strip()
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    # 没填代理就跟着系统走：公司网络、代理软件都靠这个，不能硬关。
    return urllib.request.build_opener()


def download(url: str, *, referer: str = "", proxy: str = "", timeout: float = 10.0) -> bytes | None:
    """取一张封面图；失败返回 None。不参与内核，纯图片 CDN 请求。"""
    headers = {
        "User-Agent": UA,
        "Accept": "image/avif,image/webp,image/jpeg,image/png,*/*",
    }
    if referer:
        headers["Referer"] = referer.rstrip("/") + "/"
    request = urllib.request.Request(url, headers=headers)
    try:
        with _opener(proxy).open(request, timeout=timeout) as response:
            data = response.read(MAX_BYTES)
    except (OSError, ValueError, urllib.error.URLError):
        return None
    if not data or len(data) < 512:
        return None
    return data


class Store:
    """按 key 存放封面文件的目录缓存，带并发去重和失败冷却。"""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._miss: dict[str, float] = {}
        self._inflight: dict[str, threading.Event] = {}
        self._recent: dict[str, tuple[bytes, str]] = {}
        self._puts = 0

    # ---------------------------------------------------------------- plumbing
    def path_for(self, key: str) -> Path:
        return self.folder / (hashlib.sha1(key.encode("utf-8")).hexdigest() + ".img")

    def get(self, key: str) -> tuple[bytes, str] | None:
        try:
            data = self.path_for(key).read_bytes()
        except OSError:
            return None
        if len(data) < 512:
            return None
        return data, sniff(data)

    def put(self, key: str, data: bytes) -> None:
        if not data or len(data) < 512:
            return
        target = self.path_for(key)
        temp = target.with_suffix(".part")
        try:
            temp.write_bytes(data)
            temp.replace(target)
        except OSError:
            try:
                temp.unlink()
            except OSError:
                pass
            return
        self._puts += 1
        if self._puts % TRIM_EVERY == 0:
            self.trim()

    def trim(self) -> None:
        try:
            files = [item for item in self.folder.glob("*.img") if item.is_file()]
        except OSError:
            return
        if len(files) <= KEEP_FILES:
            return
        files.sort(key=lambda item: item.stat().st_mtime)
        for item in files[: len(files) - KEEP_FILES]:
            try:
                item.unlink()
            except OSError:
                pass

    # ------------------------------------------------------------------ misses
    def recent_miss(self, key: str) -> bool:
        with self._lock:
            stamp = self._miss.get(key) or 0.0
        if stamp and time.time() - stamp < MISS_TTL:
            return True
        if stamp:
            with self._lock:
                self._miss.pop(key, None)
        return False

    def mark_miss(self, key: str) -> None:
        with self._lock:
            self._miss[key] = time.time()
            if len(self._miss) > 2000:
                self._miss.clear()

    # ------------------------------------------------------------------ lookup
    def read(self, key: str, url: str = "", *, referer: str = "", proxy: str = "") -> tuple[bytes, str] | None:
        """先查本地，没有再下载；同一张图同时被多次请求只下载一次。"""
        hit = self.get(key)
        if hit:
            return hit

        if url:
            legacy = self._adopt_legacy(key, url)
            if legacy:
                return legacy

        if self.recent_miss(key):
            return None

        # 按 URL 去重：两本书指向同一张图时只发一个请求
        slot = url or key
        with self._lock:
            waiting = self._inflight.get(slot)
            mine = threading.Event()
            if waiting is None:
                self._inflight[slot] = mine
        if waiting is not None:
            waiting.wait(timeout=25)
            hit = self.get(key) or self._recent.get(slot)
            if hit:
                self.put(key, hit[0])
            return hit

        try:
            data = download(url, referer=referer, proxy=proxy) if url else None
            if data:
                ctype = sniff(data)
                self._remember(slot, (data, ctype))
                self.put(key, data)
                return data, ctype
            self.mark_miss(key)
            return None
        finally:
            with self._lock:
                self._inflight.pop(slot, None)
            mine.set()

    def _remember(self, slot: str, item: tuple[bytes, str]) -> None:
        """刚下好的图留一份在内存里，供同一 URL 的其他 key 直接复用。"""
        with self._lock:
            self._recent[slot] = item
            if len(self._recent) > 64:
                self._recent.pop(next(iter(self._recent)))

    def _adopt_legacy(self, key: str, url: str) -> tuple[bytes, str] | None:
        """同一张图以前按 URL 存过：搬到 id 名下一份，别为换域名再下一次。"""
        reused = self.get(f"url:{url}")
        if reused:
            self.put(key, reused[0])
            return reused
        digest = hashlib.sha1(url.encode("utf-8")).hexdigest()
        try:
            matches = list(self.folder.glob(digest + ".*"))
        except OSError:
            return None
        for item in matches:
            if item.suffix == ".img":
                continue
            try:
                data = item.read_bytes()
            except OSError:
                continue
            if len(data) < 512:
                continue
            self.put(key, data)
            try:
                item.unlink()
            except OSError:
                pass
            return data, sniff(data)
        return None


def warm(
    store: Store,
    mapping: dict[str, str],
    *,
    referer: str = "",
    proxy: str = "",
    workers: int = 6,
    deadline: float = 30.0,
) -> int:
    """把一批封面提前落盘（history 补到地址后立刻用得上）。

    放到 worker 进程里跑：主程序不参与批量图片下载，界面不会卡；
    下载完成的图存在 store 里，前端要图时就是一次本地文件读。
    用 as_completed 而不是按顺序等：一张慢图不该拖住后面所有图。
    """
    todo = [(key, url) for key, url in mapping.items() if key and url]
    if not todo:
        return 0
    done = 0

    def one(pair: tuple[str, str]) -> int:
        key, url = pair
        return 1 if store.read(key, url, referer=referer, proxy=proxy) else 0

    pool = ThreadPoolExecutor(max_workers=min(workers, len(todo)), thread_name_prefix="cover-img")
    futures = {pool.submit(one, pair): pair for pair in todo}
    try:
        for future in as_completed(futures, timeout=deadline):
            try:
                done += future.result()
            except Exception:  # noqa: BLE001 - 单张失败不影响整批
                continue
    except Exception:  # noqa: BLE001 - 到达总时限，剩下的交给页面按需再取
        pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return done
