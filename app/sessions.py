"""Per-line login snapshots.

The bundled CLI keeps exactly one `session.json`: the two remix cookies plus the
domain they were obtained from. Switching lines therefore makes the app look
logged out even though the cookies are the very same account — Z-Library mirrors
share one backend — so the user used to be asked for the password again after
every automatic line change.

We archive the cookie pair per line in the app's own config directory and replay
it when the user switches back or moves on. No password ever touches this file:
it only copies what the CLI already stores, and only the two cookies.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .downloader import session_path
from .zlibcli import data_dir

KEEP = 12


def store_path() -> Path:
    return data_dir() / "sessions.json"


def _load() -> dict:
    try:
        raw = json.loads(store_path().read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _save(data: dict) -> None:
    try:
        path = store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


def _cookies(raw) -> dict | None:
    if not isinstance(raw, dict):
        return None
    cookies = raw.get("cookies")
    if not isinstance(cookies, dict):
        return None
    userid = str(cookies.get("remix_userid") or "").strip()
    userkey = str(cookies.get("remix_userkey") or "").strip()
    if not userid or not userkey:
        return None
    return {"remix_userid": userid, "remix_userkey": userkey}


def read_session() -> dict | None:
    """The CLI's live session, or None when it holds no usable cookie pair."""
    try:
        raw = json.loads(session_path().read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    cookies = _cookies(raw)
    if not cookies:
        return None
    return {
        "cookies": cookies,
        "domain": str(raw.get("domain") or "").rstrip("/"),
        "mode": str(raw.get("mode") or "cookies"),
    }


def remember(domain: str, session: dict | None = None) -> None:
    """Archive the current cookie pair under `domain`."""
    domain = (domain or "").rstrip("/")
    if not domain:
        return
    session = session or read_session()
    if not session:
        return
    data = _load()
    data[domain] = {"cookies": session["cookies"], "at": time.time()}
    if len(data) > KEEP:
        stale = sorted(data.items(), key=lambda kv: (kv[1] or {}).get("at") or 0)[: len(data) - KEEP]
        for key, _ in stale:
            data.pop(key, None)
    _save(data)


def snapshot(domain: str) -> dict | None:
    entry = _load().get((domain or "").rstrip("/"))
    if not isinstance(entry, dict):
        return None
    cookies = _cookies(entry)
    return {"cookies": cookies, "domain": (domain or "").rstrip("/")} if cookies else None


def latest(exclude: str = "") -> dict | None:
    """Most recently archived session that isn't `exclude` itself."""
    skip = (exclude or "").rstrip("/")
    entries = [
        (key, value)
        for key, value in _load().items()
        if key != skip and isinstance(value, dict) and _cookies(value)
    ]
    if not entries:
        return None
    entries.sort(key=lambda kv: kv[1].get("at") or 0, reverse=True)
    key, value = entries[0]
    return {"cookies": _cookies(value), "domain": key}


def write_session(domain: str, cookies: dict) -> bool:
    """Point the CLI's session file at `domain` while keeping the same cookies."""
    pair = _cookies({"cookies": cookies})
    domain = (domain or "").rstrip("/")
    if not pair or not domain:
        return False
    path = session_path()
    payload: dict = {}
    try:
        existing = json.loads(path.read_text("utf-8"))
        if isinstance(existing, dict):
            payload = existing
    except (OSError, json.JSONDecodeError):
        payload = {}
    payload["cookies"] = pair
    payload["domain"] = domain
    payload.setdefault("mode", "cookies")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), "utf-8")
        os.replace(tmp, path)
    except OSError:
        return False
    snapshot_cookies = snapshot(domain)
    if not snapshot_cookies:
        remember(domain, {"cookies": pair})
    return True
