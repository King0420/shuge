"""Local HTTP API + static file server backing the desktop UI."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import covers
from . import coverstore
from . import domains as lines
from . import downloader
from . import nativedlg
from . import sessions
from . import zlibcli
from .jobs import DownloadManager
from .prefs import DEMO_DOWNLOAD_DIR, Prefs
from .weread import WeReadLogin
from .zlibcli import (
    CREATE_NO_WINDOW,
    EXTENSIONS,
    LANGUAGES,
    ORDERS,
    Zlib,
    ZlibError,
    data_dir,
    find_cli,
)

APP_NAME = "书阁"
APP_SUBTITLE = "Z-Library 桌面客户端"
APP_VERSION = "1.0.5"
# 微信读书导入支持的上传格式（与内核 weread import 一致）
IMPORTABLE = {".epub", ".pdf", ".mobi", ".azw3", ".txt"}
# 缓存下来的账号资料字段（给"线路抖动时不弹登录框"用）
_PROFILE_KEEP = (
    "id", "name", "email", "premium", "confirmed",
    "daily_amount", "daily_allowed", "daily_remaining",
)


def _bool(value) -> bool:
    return str(value).lower() in ("1", "true", "yes", "on")


def _cover_command() -> list[str]:
    """补封面子进程的启动命令：打包后是自己，源码模式是同目录的 main.py。"""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--covers-worker"]
    return [sys.executable, str(zlibcli.app_root() / "main.py"), "--covers-worker"]


def _select_in_explorer(target: Path) -> bool:
    """Open the folder holding `target` and highlight the file itself.

    Shelling out to `explorer /select,<path>` looks tempting but Explorer parses
    that switch by splitting on spaces, so any path with a space silently opens
    the "Documents" folder instead — and book filenames always have spaces.
    SHOpenFolderAndSelectItems takes a PIDL, so spaces, commas and CJK are fine.
    """
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        ole32 = ctypes.WinDLL("ole32", use_last_error=True)

        shell32.ILCreateFromPathW.restype = ctypes.c_void_p
        shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
        shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long
        shell32.SHOpenFolderAndSelectItems.argtypes = [
            ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint
        ]
        shell32.ILFree.argtypes = [ctypes.c_void_p]
        ole32.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        ole32.CoInitializeEx.restype = ctypes.c_long
        ole32.CoUninitialize.argtypes = []

        hr_init = ole32.CoInitializeEx(None, 0x2)  # STA
        owns_com = hr_init in (0, 1)  # S_OK / S_FALSE
        pidl = shell32.ILCreateFromPathW(str(target))
        if not pidl:
            if owns_com:
                ole32.CoUninitialize()
            return False
        try:
            hr = shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
        finally:
            shell32.ILFree(pidl)
            if owns_com:
                ole32.CoUninitialize()
        return hr == 0
    except Exception:
        return False


class App:
    def __init__(self, demo: bool = False, picker=None):
        self.demo = demo
        # 演示模式绝不动用户真实配置：否则截图和试玩会把设置改掉。
        self.prefs = Prefs(persist=not demo)
        if demo:
            self.prefs.update({"download_dir": DEMO_DOWNLOAD_DIR, "onboarded": True})
        self.cli = Zlib()
        self.cover_dir = data_dir() / "covers"
        self.cover_dir.mkdir(parents=True, exist_ok=True)
        self.cover_cache = covers.Cache(data_dir() / "covers.json")
        self.cover_store = coverstore.Store(self.cover_dir)
        self._cover_proc: subprocess.Popen | None = None
        self.profile_cache: tuple[float, dict] | None = None
        self.weread_cache: tuple[float, str] | None = None
        self.weread_login = WeReadLogin(self.cli)
        self.picker = picker
        self.jobs = DownloadManager(self.cli, self.prefs.all, lambda _event: None)
        candidates = [Path(__file__).resolve().parent / "ui", zlibcli.app_root() / "app" / "ui", zlibcli.app_root() / "ui"]
        self.ui_dir = next((path for path in candidates if path.is_dir()), candidates[0])

    # ------------------------------------------------------------------ helpers
    def domain(self) -> str:
        return self.prefs.get("domain", "") or ""

    def proxy(self) -> str:
        return self.prefs.get("proxy", "") or ""

    def prepare_covers(self, books: list[dict]) -> None:
        """历史记录没有封面字段：先贴缓存里的，缺的交给后台线程慢慢补。

        详情接口一次要两秒左右，一页 50 本，绝不能卡在请求里等。
        """
        if self.demo or not books:
            return
        pending: list[str] = []
        for book in books:
            if book.get("cover"):
                continue
            book_id = book.get("id") or ""
            if not covers.split_id(book_id)[0]:
                continue
            cached = self.cover_cache.get(book_id)
            if cached:
                book["cover"] = cached
            elif not self.cover_cache.ignored(book_id):
                pending.append(book_id)
        if pending:
            self.prefetch_covers(pending)

    def cached_covers(self, book_ids: list[str]) -> dict[str, str]:
        found: dict[str, str] = {}
        for book_id in book_ids:
            cover = self.cover_cache.get(book_id)
            if cover:
                found[book_id] = cover
        return found

    def prefetch_covers(self, book_ids: list[str]) -> None:
        """补封面交给独立进程：主程序不参与批量联网，避免把内核拖坏。

        实测在主进程里并发拉几十张封面之后，内核会突然"瞬间退出、无输出"
        （错误码 5），连搜索、翻页都跟着失灵；放到子进程里就互不影响。
        """
        if self.demo:
            return
        todo = [
            book_id for book_id in dict.fromkeys(book_ids)
            if covers.split_id(book_id)[0]
            and not self.cover_cache.get(book_id)
            and not self.cover_cache.ignored(book_id)
        ]
        if not todo:
            return
        covers.enqueue(data_dir(), self.domain(), self.proxy(), todo)
        if self._cover_proc and self._cover_proc.poll() is None:
            return  # 上一批还在跑，它会顺带处理新排进来的
        try:
            self._cover_proc = subprocess.Popen(
                _cover_command(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        except OSError:
            self._cover_proc = None

    def profile(self, force: bool = False) -> dict | None:
        if self.demo:
            from .demo import DEMO_PROFILE

            return DEMO_PROFILE
        if not force and self.profile_cache and time.time() - self.profile_cache[0] < 60:
            return self.profile_cache[1]
        try:
            profile = self.cli.profile(self.domain(), self.proxy())
        except ZlibError:
            return None
        self.profile_cache = (time.time(), profile)
        if profile:
            # 记一份最近的资料：内核一时答不上来时，界面还能显示账号名，
            # 不至于因为一次抖动就弹出"请登录"。
            keep = {key: profile.get(key) for key in _PROFILE_KEEP if key in profile}
            if keep:
                self.prefs.update({"last_profile": keep})
        return profile

    def stored_login(self) -> bool:
        """本机还留着内核的登录 cookie 吗？（不联网，只读文件）"""
        try:
            raw = json.loads(downloader.session_path().read_text("utf-8"))
            cookies = raw.get("cookies") if isinstance(raw, dict) else None
            return bool(isinstance(cookies, dict) and cookies.get("remix_userid"))
        except (OSError, ValueError):
            return False

    def weread_account(self, force: bool = False, logged_in: bool = True) -> str:
        if self.demo:
            return "微信读书用户"
        if not logged_in:
            return ""
        if not force and self.weread_cache and time.time() - self.weread_cache[0] < 120:
            return self.weread_cache[1]
        name = self.cli.weread_account()
        self.weread_cache = (time.time(), name)
        return name

    def pick_folder(self, initial: str) -> str:
        if self.picker:
            try:
                return self.picker(initial) or ""
            except Exception:
                pass
        try:
            return nativedlg.pick_folder("选择下载文件夹", initial)
        except Exception as exc:  # noqa: BLE001
            _warn_dialog("pick_folder 原生对话框失败：%r" % (exc,))
        try:
            return _tk_folder(initial)
        except Exception as exc:  # noqa: BLE001
            _warn_dialog("pick_folder 兜底失败：%r" % (exc,))
            return ""

    def pick_file(self, kind: str = "cookies") -> str:
        if kind == "ebook":
            title, filters = "选择要导入微信读书的书籍", nativedlg.EBOOK_FILTERS
        else:
            title, filters = "选择 cookies.txt", nativedlg.COOKIE_FILTERS
        try:
            return nativedlg.open_file(title, filters)
        except Exception as exc:  # noqa: BLE001
            _warn_dialog("pick_file 原生对话框失败：%r" % (exc,))
        try:
            return _tk_file(kind)
        except Exception as exc:  # noqa: BLE001
            _warn_dialog("pick_file 兜底失败：%r" % (exc,))
            return ""

    # ------------------------------------------------------------------- lines
    def _line_entry(self, line: str, source: str, tests: dict) -> dict:
        test = tests.get(line) if isinstance(tests.get(line), dict) else {}
        return {
            "domain": line,
            "host": lines.host_of(line),
            "source": source,
            "current": line == self.domain(),
            "status": "ok" if test.get("ok") else ("fail" if test else "unknown"),
            "ms": int(test.get("ms") or 0),
            "http_status": int(test.get("http_status") or 0),
            "error": test.get("error") or "",
            "tested": test.get("at") or 0,
        }

    def line_inventory(self) -> list[dict]:
        """Built-in + discovered + custom lines, deduped, with the last test result."""
        tests = self.prefs.get("domain_tests")
        if not isinstance(tests, dict):
            tests = {}
        sources: list[tuple[str, str]] = [(item, "builtin") for item in lines.BUILTIN]
        sources += [(item, "discovered") for item in self.prefs.get("discovered_domains") or []]
        sources += [(item, "custom") for item in self.prefs.get("custom_domains") or []]
        seen: set[str] = set()
        items: list[dict] = []
        for raw, source in sources:
            line = lines.normalize(raw)
            if not line or line in seen:
                continue
            seen.add(line)
            items.append(self._line_entry(line, source, tests))
        current = self.domain()
        if current and current not in seen:
            items.insert(0, self._line_entry(current, "manual", tests))
        return items

    def lines_payload(self, items: list[dict] | None = None) -> dict:
        items = self.line_inventory() if items is None else items
        # 可用的排前面（按响应时间），未测过的居中，连不上的沉底：
        # 打开设置第一眼就能看到该点哪一条，而不用在十几条里找绿色的。
        def rank(item: dict) -> tuple:
            status = item["status"]
            if status == "ok":
                return (0, item["ms"], item["host"])
            if status == "unknown":
                return (1, 0, item["host"])
            return (2, 0, item["host"])

        ordered = sorted(items, key=rank)
        healthy = [item for item in ordered if item["status"] == "ok"]
        return {
            "current": self.domain(),
            "domains": ordered,
            "healthy": len(healthy),
            "best": healthy[0]["domain"] if healthy else "",
        }

    def _remember_tests(self, results: list[dict]) -> None:
        tests = dict(self.prefs.get("domain_tests") or {})
        now = time.time()
        for result in results:
            line = result.get("domain")
            if not line:
                continue
            tests[line] = {
                "ok": bool(result.get("ok")),
                "ms": int(result.get("ms") or 0),
                "http_status": int(result.get("http_status") or 0),
                "error": result.get("error") or "",
                "at": now,
            }
        # Keep the file small: keep the 40 most recent entries.
        if len(tests) > 40:
            ordered = sorted(tests.items(), key=lambda kv: kv[1].get("at") or 0, reverse=True)[:40]
            tests = dict(ordered)
        self.prefs.update({"domain_tests": tests})

    def test_line(self, domain: str, proxy: str | None = None) -> dict:
        line = lines.normalize(domain)
        if not line:
            raise ZlibError("线路地址格式不对，请填完整地址，例如 https://zlib.bz", "", "error")
        result = lines.probe(line, self.proxy() if proxy is None else proxy)
        self._remember_tests([result])
        return {"result": result, **self.lines_payload()}

    def scan_lines(self, proxy: str | None = None) -> dict:
        """Test every known line, pick up newly published mirrors, remember results."""
        proxy = self.proxy() if proxy is None else proxy
        known = self.line_inventory()
        results = lines.probe_all([item["domain"] for item in known], proxy)

        discovered: list[str] = []
        for result in results:
            for mirror in result.get("mirrors") or []:
                if mirror not in discovered:
                    discovered.append(mirror)
        extra_pending = [m for m in discovered if m not in {item["domain"] for item in known}]
        extra = lines.probe_all(extra_pending[:6], proxy) if extra_pending else []

        merged = results + extra
        merged.sort(key=lambda item: (0 if item["ok"] else 1, item["ms"] if item["ok"] else 0, item["domain"]))
        self._remember_tests(merged)

        stored = [lines.normalize(d) for d in self.prefs.get("discovered_domains") or []]
        for mirror in discovered:
            if mirror not in stored:
                stored.append(mirror)
        self.prefs.update({"discovered_domains": [d for d in stored if d][-40:]})
        return self.lines_payload()

    def _carry_session(self, line: str) -> None:
        """Move the saved cookies onto the new line so the login form stays shut.

        Mirrors share one backend, so the remix cookies obtained on one line work
        on the others; only the `domain` field of session.json makes the CLI treat
        them as foreign. Replaying the cookie pair under the new domain is enough.
        """
        if self.demo:
            return
        snap = sessions.snapshot(line) or sessions.latest(exclude=line)
        if not snap:
            return
        current = sessions.read_session()
        if current and current.get("domain") == line and current["cookies"] == snap["cookies"]:
            return
        sessions.write_session(line, snap["cookies"])
        self.profile_cache = None

    def select_line(self, domain: str) -> dict:
        line = lines.normalize(domain)
        if not line:
            raise ZlibError("线路地址格式不对，请填完整地址，例如 https://zlib.bz", "", "error")
        previous = self.domain()
        if line != previous:
            if previous:
                sessions.remember(previous)
            self.prefs.update({"domain": line})
            self.profile_cache = None
            self.weread_cache = None
            self._carry_session(line)
        return self.lines_payload()

    def add_line(self, domain: str, proxy: str | None = None) -> dict:
        line = lines.normalize(domain)
        if not line:
            raise ZlibError("线路地址格式不对，请填完整地址，例如 https://zlib.bz", "", "error")
        known = {item["domain"] for item in self.line_inventory()}
        if line not in known:
            custom = [d for d in self.prefs.get("custom_domains") or [] if d]
            custom.append(line)
            self.prefs.update({"custom_domains": custom})
        result = lines.probe(line, self.proxy() if proxy is None else proxy)
        self._remember_tests([result])
        return {"result": result, **self.lines_payload()}

    def remove_line(self, domain: str) -> dict:
        line = lines.normalize(domain)
        custom = [d for d in self.prefs.get("custom_domains") or [] if lines.normalize(d) != line]
        discovered = [d for d in self.prefs.get("discovered_domains") or [] if lines.normalize(d) != line]
        self.prefs.update({"custom_domains": custom, "discovered_domains": discovered})
        if self.domain() == line:
            sessions.remember(line)
            healthy = sorted(
                (item for item in self.line_inventory() if item["status"] == "ok"), key=lambda item: item["ms"]
            )
            target = healthy[0]["domain"] if healthy else ""
            self.prefs.update({"domain": target})
            self.profile_cache = None
            if target:
                self._carry_session(target)
        return self.lines_payload()

    def autofix_line(self) -> None:
        """Move away only when the saved line is really unreachable.

        A cold DNS lookup or one dropped probe used to look like a dead mirror:
        the app jumped to another line at startup and the user was asked to log
        in again. Now the current line is probed twice, with a longer timeout,
        and the switch only happens when both attempts fail.
        """
        if self.demo or not self.prefs.get("onboarded"):
            return
        current = self.domain()
        if not current:
            return
        for attempt in range(2):
            if attempt:
                time.sleep(1.5)
            result = lines.probe(current, self.proxy(), timeout=9)
            self._remember_tests([result])
            if result["ok"]:
                return
        payload = self.scan_lines()
        best = payload.get("best") or ""
        if not best or best == current:
            return
        self.select_line(best)
        self.prefs.update({"last_autoswitch": {"from": current, "to": best, "at": time.time()}})

    def state(self, force: bool = False) -> dict:
        if self.demo and not self.prefs.get("domain"):
            self.prefs.update({"domain": "https://z-lib.gd"})
        profile = self.profile(force=force)
        logged_in = bool(profile)
        if not logged_in and self.stored_login():
            # 本机确实存着登录凭据，只是这次没问到资料（线路抖动/内核瞬时退出）。
            # 先当作已登录，别让用户对着登录框再输一遍密码。
            profile = self.prefs.get("last_profile") or {}
            logged_in = True
        weread = self.weread_account(force=force, logged_in=logged_in)
        return {
            "app": {
                "name": APP_NAME,
                "subtitle": APP_SUBTITLE,
                "appVersion": APP_VERSION,
                "version": self.cli.version(),
            },
            "loggedIn": logged_in,
            "profile": profile or {},
            "weread": weread,
            "prefs": self.prefs.all(),
            "downloadDir": self.prefs.resolve_download_dir(),
            "options": {
                "extensions": EXTENSIONS,
                "languages": LANGUAGES,
                "orders": ORDERS,
            },
            "demo": self.demo,
        }


class Handler(BaseHTTPRequestHandler):
    app: App
    server_version = "Shuge/1.0.5"
    # keep-alive：一页 30 张封面，HTTP/1.0 每张都要新开一次连接，
    # 光握手就够慢的；这里统一用 1.1（每个响应都带 Content-Length）。
    protocol_version = "HTTP/1.1"

    # -------------------------------------------------------------- transport
    def log_message(self, fmt, *args):  # keep the console quiet
        pass

    def _send(self, status: int, body: bytes, content_type: str, extra: dict | None = None, cache: str = ""):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache or "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError):
            pass

    def json(self, data, status: int = 200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send(status, payload, "application/json; charset=utf-8")

    def fail(self, message: str, detail: str = "", kind: str = "error", status: int = 400):
        self.json({"error": message, "detail": detail, "kind": kind}, status)

    def body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}

    def query(self) -> dict[str, list[str]]:
        parsed = urllib.parse.urlparse(self.path)
        return urllib.parse.parse_qs(parsed.query)

    # ------------------------------------------------------------------- routes
    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if path.startswith("/api/"):
                self.route_get(path)
            else:
                self.serve_static(path)
        except ZlibError as exc:
            self.fail(exc.message, exc.detail, exc.kind)
        except Exception:
            traceback.print_exc()
            self.fail("内部错误，请重试。", traceback.format_exc()[-600:])

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            self.route_post(path)
        except ZlibError as exc:
            self.fail(exc.message, exc.detail, exc.kind)
        except Exception:
            traceback.print_exc()
            self.fail("内部错误，请重试。", traceback.format_exc()[-600:])

    def route_get(self, path: str):
        app = self.app
        q = self.query()

        def one(name: str, default: str = "") -> str:
            values = q.get(name) or []
            return values[0] if values else default

        if path == "/api/state":
            self.json(app.state(force=_bool(one("refresh"))))
        elif path == "/api/search":
            query = one("q").strip()
            if not query:
                self.fail("请输入要搜索的书名、作者或 ISBN。")
                return
            if app.demo:
                from .demo import demo_search

                self.json(demo_search(query, int(one("page", "1") or 1)))
                return
            exts = [e for e in one("ext").split(",") if e]
            langs = [l for l in one("lang").split(",") if l]
            page = max(1, int(one("page", "1") or 1))
            count = max(1, min(50, int(one("count", "30") or 30)))
            result = app.cli.search(
                query,
                page=page,
                count=count,
                exts=exts,
                langs=langs,
                from_year=int(one("from", "0") or 0),
                to_year=int(one("to", "0") or 0),
                order=one("order"),
                exact=_bool(one("exact")),
                domain=app.domain(),
                proxy=app.proxy(),
            )
            self.json(result)
        elif path == "/api/feed":
            kind = one("kind", "favorites")
            page = max(1, int(one("page", "1") or 1))
            if app.demo:
                from .demo import demo_feed

                self.json(demo_feed(kind, page))
                return
            if kind == "favorites":
                self.json(app.cli.favorites(page, app.domain(), app.proxy()))
            elif kind == "history":
                payload = app.cli.history(page, app.domain(), app.proxy())
                app.prepare_covers(payload.get("books") or [])
                self.json(payload)
            elif kind == "recommended":
                self.json(app.cli.recommended(app.domain(), app.proxy()))
            elif kind == "popular":
                self.json(app.cli.most_popular(app.domain(), app.proxy()))
            else:
                self.fail("未知的列表类型。")
        elif path == "/api/weread/login":
            self.json(app.weread_login.snapshot())
        elif path == "/api/jobs":
            if app.demo:
                from .demo import DEMO_JOBS

                self.json({"jobs": DEMO_JOBS})
                return
            self.json({"jobs": app.jobs.snapshot()})
        elif path == "/api/domains":
            if app.demo:
                from .demo import DEMO_DOMAINS

                self.json({
                    "current": app.domain(),
                    "domains": [
                        {
                            "domain": item["domain"],
                            "host": lines.host_of(item["domain"]),
                            "source": "builtin",
                            "current": item["domain"] == app.domain(),
                            "status": "ok",
                            "ms": 420,
                            "http_status": 200,
                            "error": "",
                            "tested": time.time(),
                        }
                        for item in DEMO_DOMAINS
                    ],
                    "healthy": len(DEMO_DOMAINS),
                    "best": DEMO_DOMAINS[0]["domain"] if DEMO_DOMAINS else "",
                })
                return
            self.json(app.lines_payload())
        elif path == "/api/cover":
            self.serve_cover(one("u"), one("ref") or one("id"))
        elif path == "/api/cover-b64":
            self.serve_cover_b64(one("u"), one("ref") or one("id"))
        elif path == "/api/covers":
            ids = [item for item in (one("ids") or "").split(",") if item][:80]
            self.json({"covers": app.cached_covers(ids)})
        else:
            self.fail("接口不存在。", path, status=404)

    def route_post(self, path: str):
        app = self.app
        body = self.body()
        if path == "/api/domains/scan":
            if app.demo:
                self.json(app.lines_payload())
                return
            self.json(app.scan_lines((body.get("proxy") or "").strip() or None))
        elif path == "/api/domains/test":
            if app.demo:
                self.json(app.lines_payload())
                return
            self.json(app.test_line(body.get("domain") or "", (body.get("proxy") or "").strip() or None))
        elif path == "/api/domains/select":
            self.json(app.select_line(body.get("domain") or ""))
        elif path == "/api/domains/auto":
            if app.demo:
                self.json(app.lines_payload())
                return
            payload = app.scan_lines((body.get("proxy") or "").strip() or None)
            if payload.get("best"):
                payload = app.select_line(payload["best"])
            self.json(payload)
        elif path == "/api/domains/add":
            if app.demo:
                self.json(app.lines_payload())
                return
            self.json(app.add_line(body.get("domain") or "", (body.get("proxy") or "").strip() or None))
        elif path == "/api/domains/remove":
            self.json(app.remove_line(body.get("domain") or ""))
        elif path == "/api/doctor":
            proxy = (body.get("proxy") or "").strip()
            if app.demo:
                from .demo import DEMO_DOMAINS

                self.json({"domains": DEMO_DOMAINS})
                return
            domains = app.cli.doctor(proxy)
            self.json({"domains": domains})
        elif path == "/api/login":
            domain = (body.get("domain") or "").strip().rstrip("/")
            email = (body.get("email") or "").strip()
            password = body.get("password") or ""
            if not domain or not email or not password:
                self.fail("请填写线路、邮箱和密码。")
                return
            if app.demo:
                self.json({"ok": True})
                return
            app.cli.login(domain, email, password)
            app.prefs.update({"domain": domain, "onboarded": True})
            app.profile_cache = None
            sessions.remember(domain)
            self.json({"ok": True, "state": app.state(force=True)})
        elif path == "/api/login-cookies":
            domain = (body.get("domain") or "").strip().rstrip("/")
            cookie_path = (body.get("path") or "").strip()
            if not domain or not cookie_path:
                self.fail("请选择 cookies.txt 文件。")
                return
            app.cli.login_cookies(domain, cookie_path)
            app.prefs.update({"domain": domain, "onboarded": True})
            app.profile_cache = None
            sessions.remember(domain)
            self.json({"ok": True, "state": app.state(force=True)})
        elif path == "/api/logout":
            app.cli.logout()
            app.profile_cache = None
            app.weread_cache = None
            app.prefs.update({"last_profile": {}})
            self.json({"ok": True})
        elif path == "/api/weread/login":
            self.json(app.weread_login.restart() if body.get("restart") else app.weread_login.start())
        elif path == "/api/weread/cancel":
            app.weread_login.cancel()
            self.json({"ok": True})
        elif path == "/api/weread/logout":
            app.weread_login.logout()
            app.weread_cache = None
            self.json({"ok": True})
        elif path == "/api/weread/import":
            file_path = (body.get("path") or "").strip().strip('"')
            if not file_path:
                self.fail("请先选择一个电子书文件。")
                return
            target = Path(file_path)
            if not target.is_file():
                self.fail("找不到这个文件，可能已被移动或删除。")
                return
            if target.suffix.lower() not in IMPORTABLE:
                self.fail("微信读书只接受 EPUB、PDF、MOBI、AZW3、TXT 这几种格式。")
                return
            if app.demo:
                self.json({"ok": True, "message": f"演示模式：已跳过导入《{target.stem}》。"})
                return
            if not app.weread_account():
                raise ZlibError("微信读书还没登录，请先点「扫码登录」。", "", "weread")
            code, out, err = app.cli.run(["weread", "import", str(target), "--json"], timeout=900)
            if code != 0:
                raise ZlibError(
                    zlibcli.humanize(err or out, code), (err or out).strip(), zlibcli.classify(err or out)
                )
            self.json({"ok": True, "message": f"已导入《{target.stem}》到微信读书书架。"})
        elif path == "/api/settings":
            patch = body.get("patch") or {}
            clean = {}
            if "domain" in patch:
                clean["domain"] = (patch.get("domain") or "").strip().rstrip("/")
            if "proxy" in patch:
                clean["proxy"] = (patch.get("proxy") or "").strip()
            if "download_dir" in patch:
                clean["download_dir"] = (patch.get("download_dir") or "").strip()
            if "ext" in patch:
                clean["ext"] = [e for e in patch.get("ext") or [] if e in EXTENSIONS]
            if "lang" in patch:
                clean["lang"] = [l for l in patch.get("lang") or [] if l in dict(LANGUAGES)]
            if "order" in patch:
                clean["order"] = patch.get("order") or "popular"
            if "weread" in patch:
                clean["weread"] = bool(patch.get("weread"))
            if "page_size" in patch:
                clean["page_size"] = max(10, min(50, int(patch.get("page_size") or 30)))
            app.prefs.update(clean)
            app.profile_cache = None
            if "domain" in clean or "proxy" in clean:
                app.weread_cache = None
            self.json({"ok": True, "state": app.state()})
        elif path == "/api/download":
            book = body.get("book") or {}
            if not book.get("id"):
                self.fail("这本书缺少下载编号，请刷新列表后重试。")
                return
            directory = (body.get("dir") or app.prefs.resolve_download_dir()).strip()
            if app.demo:
                job = {
                    "id": "demo",
                    "book_id": book.get("id"),
                    "title": book.get("name", ""),
                    "authors": book.get("authors", []),
                    "cover": book.get("cover", ""),
                    "extension": book.get("extension", ""),
                    "size": book.get("size", ""),
                    "status": "running",
                    "percent": 42.0,
                    "mb_done": "4.2",
                    "mb_total": "10.0",
                    "path": "",
                    "error": "",
                    "detail": "",
                    "note": "演示模式",
                    "created": time.time(),
                    "finished": None,
                }
                self.json({"job": job})
                return
            want_weread = bool(body.get("weread")) or bool(app.prefs.get("weread"))
            if want_weread and not app.weread_account():
                raise ZlibError("微信读书还没登录，请先在「设置 → 账号」里扫码登录。", "", "weread")
            job = app.jobs.add(book, directory, weread=want_weread)
            self.json({"job": job})
        elif path == "/api/jobs/cancel":
            app.jobs.cancel(body.get("id") or "")
            self.json({"ok": True})
        elif path == "/api/jobs/clear":
            app.jobs.clear_finished()
            self.json({"ok": True})
        elif path == "/api/pick-folder":
            self.json({"path": app.pick_folder((body.get("initial") or app.prefs.resolve_download_dir()))})
        elif path == "/api/pick-file":
            self.json({"path": app.pick_file((body.get("kind") or "cookies").strip())})
        elif path == "/api/open":
            self.open_path(body.get("path") or "", reveal=_bool(body.get("reveal")))
        elif path == "/api/open-url":
            url = body.get("url") or ""
            if not url.startswith(("http://", "https://")):
                self.fail("链接无效。")
                return
            os.startfile(url)  # noqa: S606 - opening the user's browser is the intent
            self.json({"ok": True})
        elif path == "/api/quit":
            self.json({"ok": True})
            threading.Timer(0.3, lambda: os._exit(0)).start()
        else:
            self.fail("接口不存在。", path, status=404)

    # ------------------------------------------------------------------- assets
    def serve_static(self, path: str):
        if path in ("/", ""):
            path = "/index.html"
        rel = path.lstrip("/")
        base = self.app.ui_dir.resolve()
        target = (base / rel).resolve()
        if not str(target).startswith(str(base)) or not target.is_file():
            self._send(404, b"Not found", "text/plain; charset=utf-8")
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if target.suffix in (".js", ".css", ".html"):
            content_type += "; charset=utf-8"
        self._send(200, target.read_bytes(), content_type)

    def serve_cover(self, url: str, ref: str):
        if not url:
            self._send(404, b"", "text/plain")
            return
        if url.startswith("/"):
            url = (self.app.domain() or "").rstrip("/") + url
        if not url.startswith(("http://", "https://")):
            self._send(404, b"", "text/plain")
            return
        # 按书籍 id 缓存：同一本书换了镜像域名也还是同一张图，不该重下。
        key = f"id:{ref}" if ref and ":" in ref else f"url:{url}"
        got = self.app.cover_store.read(
            key, url, referer=self.app.domain(), proxy=self.app.proxy()
        )
        if not got:
            self._send(404, b"", "text/plain")
            return
        data, ctype = got
        etag = '"%s"' % hashlib.sha1(data).hexdigest()
        if self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", "public, max-age=604800, immutable")
            self.end_headers()
            return
        self._send(
            200,
            data,
            ctype,
            extra={"ETag": etag},
            # 封面内容是固定的，交给 WebView 自己缓存，来回翻页不再走本地服务
            cache="public, max-age=604800, immutable",
        )

    def serve_cover_b64(self, url: str, ref: str):
        """手机端兜底：WebView 没拦住 file:///api/cover 时，改由 JS 取回字节画成 data URI。"""
        data = b""
        try:
            if url and url.startswith("/"):
                url = (self.app.domain() or "").rstrip("/") + url
            if url.startswith(("http://", "https://")):
                key = f"id:{ref}" if ref and ":" in ref else f"url:{url}"
                got = self.app.cover_store.read(
                    key, url, referer=self.app.domain(), proxy=self.app.proxy()
                )
                if got:
                    data = got[0]
        except Exception:
            traceback.print_exc()
        self.json({"data": base64.b64encode(data).decode("ascii") if data else ""})

    # ------------------------------------------------------------------ actions
    def open_path(self, path: str, reveal: bool = False):
        if not path:
            self.fail("路径为空。")
            return
        target = Path(path)
        if not target.exists():
            # 书被移走/删掉时，至少把人带到它原本所在的文件夹，而不是干瞪一条报错。
            if reveal and target.parent.is_dir():
                try:
                    os.startfile(str(target.parent))  # noqa: S606
                except OSError as exc:
                    self.fail("文件已不在原处，打开所在文件夹也失败：%s" % exc, str(exc))
                    return
                self.json({"ok": True, "note": "文件已不在原处，已打开所在文件夹。"})
                return
            self.fail("文件或文件夹不存在。", path)
            return
        try:
            if reveal and target.is_file():
                if not _select_in_explorer(target):
                    # 兜底：至少把文件所在的文件夹打开，别把人丢到“文档”里。
                    os.startfile(str(target.parent))  # noqa: S606
            else:
                os.startfile(str(target))  # noqa: S606
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1155:
                self.fail("系统里没有能打开 .%s 文件的程序，建议点「打开位置」找到文件后自己选阅读器。"
                          % (target.suffix.lstrip(".") or "这种"), str(exc))
                return
            self.fail("无法打开：%s" % exc, str(exc))
            return
        self.json({"ok": True})


def _tk_folder(initial: str) -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        chosen = filedialog.askdirectory(initialdir=initial or str(Path.home()), title="选择下载文件夹")
    finally:
        root.destroy()
    return chosen or ""


def _tk_file(kind: str = "cookies") -> str:
    import tkinter as tk
    from tkinter import filedialog

    if kind == "ebook":
        title = "选择要导入微信读书的书籍"
        types = [
            ("电子书", "*.epub *.pdf *.mobi *.azw3 *.txt"),
            ("EPUB", "*.epub"),
            ("PDF", "*.pdf"),
            ("所有文件", "*.*"),
        ]
    else:
        title = "选择 cookies.txt"
        types = [("Cookies 文本文件", "*.txt"), ("所有文件", "*.*")]

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        chosen = filedialog.askopenfilename(title=title, filetypes=types)
    finally:
        root.destroy()
    return chosen or ""


def _warn_dialog(reason: str) -> None:
    """选择框打不开时要留下痕迹，否则界面看起来就是“点了没反应”。"""
    try:
        base = Path(os.environ.get("APPDATA") or Path.home()) / "Shuge"
        base.mkdir(parents=True, exist_ok=True)
        with open(base / "app.log", "a", encoding="utf-8") as fh:
            fh.write("%s [dialog] %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), reason))
    except Exception:  # noqa: BLE001
        pass


def create_server(demo: bool = False, picker=None, port: int = 0) -> tuple[ThreadingHTTPServer, App, int]:
    app = App(demo=demo, picker=picker)
    handler = type("BoundHandler", (Handler,), {"app": app})
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler)
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, name="api", daemon=True)
    thread.start()

    # 上一次用的线路可能已经失效：启动时在后台悄悄换一条能用的，不拖慢启动。
    def _warm() -> None:
        try:
            app.autofix_line()
        except Exception:
            pass

    threading.Thread(target=_warm, name="lines-autofix", daemon=True).start()
    return httpd, app, port
