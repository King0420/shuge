"""线路（镜像域名）管理：候选清单、可用性探测、自动挑选最快的一条。

Z-Library 的入口域名经常变动，同一时刻通常只有少数几条能用。这里把
「有哪些线路」「哪条能用」「用哪条」三件事拆开：

* 内置一份常见线路清单；
* 任何一条线路探测成功时，会顺手把对方公布的官方镜像列表捞回来（自动扩充）；
* 用户可以手动添加自己的线路，添加时立即测试；
* 测试结果带 HTTP 状态、耗时和中文错误原因，直接给界面展示。
"""

from __future__ import annotations

import concurrent.futures
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

PROBE_PATH = "/eapi/info/domains"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
MAX_TIMEOUT = 8.0

# 内置候选：zlib.bz 是当前常用的入口，其余是官方公布过的镜像域名。
BUILTIN = [
    "https://zlib.bz",
    "https://z-library.sk",
    "https://1lib.sk",
    "https://article.sk",
    "https://articles.sk",
    "https://z-lib.gd",
    "https://z-lib.fm",
    "https://z-lib.io",
    "https://singlelogin.re",
]

_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9\-.]*[a-z0-9])?$", re.I)


def normalize(raw: str) -> str:
    """Turn user input into a bare https://host line, or "" when unusable."""
    text = (raw or "").strip()
    if not text:
        return ""
    text = text.split()[0].strip("\"'<>")
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    if not host or not _HOST_RE.match(host):
        return ""
    if "." not in host and host != "localhost":
        return ""
    netloc = host
    if parsed.port and parsed.port not in (80, 443):
        netloc = f"{host}:{parsed.port}"
    scheme = (parsed.scheme or "https").lower()
    return f"{scheme}://{netloc}"


def host_of(domain: str) -> str:
    return re.sub(r"^https?://", "", domain or "").rstrip("/")


def _opener(proxy: str):
    if proxy:
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        return urllib.request.build_opener(handler)
    return urllib.request.build_opener()


def explain(exc: Exception, status: int = 0) -> str:
    text = str(exc)
    low = text.lower()
    if isinstance(exc, urllib.error.HTTPError) or status:
        code = status or getattr(exc, "code", 0)
        if code in (401, 403):
            return f"被对方拒绝访问（HTTP {code}）"
        if code == 404:
            return "该地址不是 Z-Library 接口（HTTP 404）"
        if code >= 500:
            return f"对方服务器出错（HTTP {code}）"
        return f"HTTP {code}"
    if "timed out" in low or "timeout" in low:
        return "连接超时"
    if "tunnel connection failed" in low or "proxy" in low:
        return "代理连不上这条线路"
    if "getaddrinfo" in low or "name or service not known" in low or "nodename" in low:
        return "域名解析失败（DNS）"
    if "certificate" in low or "ssl" in low:
        return "证书校验失败"
    if "connection refused" in low:
        return "连接被拒绝"
    if "reset" in low or "remote end closed" in low or "aborted" in low:
        return "连接被重置"
    if "unreachable" in low:
        return "网络不可达"
    return text[:120]


def probe(domain: str, proxy: str = "", timeout: float = 6.0) -> dict:
    """Check one line by hitting its public API. Never raises."""
    line = normalize(domain) or (domain or "").strip()
    result = {
        "domain": line,
        "ok": False,
        "ms": 0,
        "http_status": 0,
        "error": "",
        "mirrors": [],
    }
    if not line:
        result["error"] = "地址格式不对"
        return result

    started = time.time()
    request = urllib.request.Request(
        line + PROBE_PATH,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with _opener(proxy).open(request, timeout=min(timeout, MAX_TIMEOUT)) as response:
            status = getattr(response, "status", 200) or 200
            body = response.read(70000)
        result["http_status"] = status
        data = json.loads(body.decode("utf-8", "replace"))
        if not isinstance(data, dict) or "domains" not in data:
            result["error"] = "返回内容不是 Z-Library 接口"
        else:
            result["ok"] = status == 200
            mirrors = []
            for item in data.get("domains") or []:
                if isinstance(item, dict):
                    mirror = normalize(item.get("domain") or "")
                else:
                    mirror = normalize(str(item))
                if mirror and mirror != line and mirror not in mirrors:
                    mirrors.append(mirror)
            result["mirrors"] = mirrors
    except urllib.error.HTTPError as exc:
        result["http_status"] = exc.code
        result["error"] = explain(exc, exc.code)
    except Exception as exc:  # noqa: BLE001 - network probing is best-effort
        result["error"] = explain(exc)
    result["ms"] = int((time.time() - started) * 1000)
    return result


def probe_all(domains: list[str], proxy: str = "", timeout: float = 6.0, workers: int = 8) -> list[dict]:
    """Probe many lines in parallel; healthy ones first, fastest first."""
    unique: list[str] = []
    for raw in domains:
        line = normalize(raw)
        if line and line not in unique:
            unique.append(line)
    if not unique:
        return []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(workers, len(unique)))) as pool:
        results = list(pool.map(lambda item: probe(item, proxy, timeout), unique))
    results.sort(key=lambda item: (0 if item["ok"] else 1, item["ms"] if item["ok"] else 0, item["domain"]))
    return results


def best_of(results: list[dict]) -> str:
    for item in results:
        if item.get("ok"):
            return item["domain"]
    return ""
