"""Regression check: 「打开位置」 must land on the right folder and select the file.

Windows Explorer's `/select,<path>` switch splits on spaces, so a book named
"人类简史 从动物到上帝 (作者).epub" makes Explorer open Documents instead. The app
now uses SHOpenFolderAndSelectItems; this script proves it by enumerating the
Explorer windows through Shell.Application.

Run: python tools/opencheck.py
"""
from __future__ import annotations

import subprocess
import sys
import urllib.parse
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.server import _select_in_explorer  # noqa: E402

PS = (
    "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
    "$s=New-Object -ComObject Shell.Application;"
    "foreach($w in $s.Windows()){$sel=@();"
    "try{foreach($i in $w.Document.SelectedItems()){$sel+=$i.Path}}catch{};"
    "Write-Output ($w.LocationURL+' || '+($sel -join '|'))}"
)


def shell_windows() -> list[tuple[str, str]]:
    out = subprocess.run(["powershell", "-NoProfile", "-Command", PS],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    rows = []
    for line in (out.stdout or "").splitlines():
        if "||" not in line:
            continue
        url, _, sel = line.partition("||")
        rows.append((url.strip(), sel.strip()))
    return rows


def close_all() -> None:
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "$s=New-Object -ComObject Shell.Application;"
                    "foreach($w in $s.Windows()){try{$w.Quit()}catch{}}"], capture_output=True)


def check(folder: Path, name: str) -> bool:
    target = folder / name
    target.write_bytes(b"probe")
    close_all()
    time.sleep(0.6)
    api_ok = _select_in_explorer(target)
    time.sleep(2.0)
    wins = [(urllib.parse.unquote(url), sel) for url, sel in shell_windows()]
    # tempfile 可能给出 8.3 短路径（ADMINI~1），Explorer 显示的是长路径，只比对目录名。
    want_name = folder.name.lower()
    folder_ok = any(want_name in url.lower() for url, _ in wins)
    selected_ok = any(Path(sel).name.lower() == name.lower() for _, sel in wins if sel)
    print(f"  api={api_ok!s:5} folder={folder_ok!s:5} selected={selected_ok!s:5}  {name}")
    target.unlink(missing_ok=True)
    return bool(api_ok and folder_ok and selected_ok)


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="shuge open 测试 "))
    names = [
        "plain.epub",
        "带 空格 的书.epub",
        "带逗号, 和括号 (作者).epub",
        "人类简史  从动物到上帝 = Sapiens (尤瓦尔・赫拉利, Yuval Noah Harari).epub",
    ]
    ok = True
    try:
        for name in names:
            ok = check(tmp, name) and ok
    finally:
        close_all()
        time.sleep(0.4)
        try:
            tmp.rmdir()
        except OSError:
            pass
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
