"""Windows 原生“打开文件 / 选择文件夹”对话框。

为什么不用 tkinter：随书阁发布的 Python 是精简构建，里面根本没有 tkinter，
`import tkinter` 会抛 ModuleNotFoundError，而调用方把异常吞掉后返回空字符串，
表现就是“点了按钮没反应”。这里直接调 comdlg32 / shell32，零依赖。

所有函数都设计成可以在任意线程调用：对话框以书阁主窗口为 owner，
弹出时会自动盖在界面上方。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os

_IS_WIN = os.name == "nt"

if _IS_WIN:  # pragma: no branch - 非 Windows 上模块仍可导入
    _comdlg32 = ctypes.WinDLL("comdlg32", use_last_error=True)
    _shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    _ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    _user32 = ctypes.WinDLL("user32", use_last_error=True)

OFN_READONLY = 0x00000001
OFN_HIDEREADONLY = 0x00000004
OFN_NOCHANGEDIR = 0x00000008
OFN_PATHMUSTEXIST = 0x00000800
OFN_FILEMUSTEXIST = 0x00001000
OFN_EXPLORER = 0x00080000
OFN_LONGNAMES = 0x00200000

BIF_RETURNONLYFSDIRS = 0x0001
BIF_EDITBOX = 0x0010
BIF_NEWDIALOGSTYLE = 0x0040
BIF_USENEWUI = BIF_EDITBOX | BIF_NEWDIALOGSTYLE

COINIT_APARTMENTTHREADED = 0x2
RPC_E_CHANGED_MODE = -2147417850


class _OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wt.DWORD),
        ("hwndOwner", wt.HWND),
        ("hInstance", wt.HINSTANCE),
        ("lpstrFilter", wt.LPCWSTR),
        ("lpstrCustomFilter", wt.LPWSTR),
        ("nMaxCustFilter", wt.DWORD),
        ("nFilterIndex", wt.DWORD),
        ("lpstrFile", wt.LPWSTR),
        ("nMaxFile", wt.DWORD),
        ("lpstrFileTitle", wt.LPWSTR),
        ("nMaxFileTitle", wt.DWORD),
        ("lpstrInitialDir", wt.LPCWSTR),
        ("lpstrTitle", wt.LPCWSTR),
        ("Flags", wt.DWORD),
        ("nFileOffset", wt.WORD),
        ("nFileExtension", wt.WORD),
        ("lpstrDefExt", wt.LPCWSTR),
        ("lCustData", wt.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wt.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wt.DWORD),
        ("FlagsEx", wt.DWORD),
    ]


class _BROWSEINFOW(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", wt.HWND),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", wt.LPWSTR),
        ("lpszTitle", wt.LPCWSTR),
        ("ulFlags", ctypes.c_uint),
        ("lpfn", ctypes.c_void_p),
        ("lParam", wt.LPARAM),
        ("iImage", ctypes.c_int),
    ]


def owner_window() -> int:
    """书阁主窗口句柄，找不到就退回前台窗口。"""
    if not _IS_WIN:
        return 0
    found: list[int] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)

    def callback(hwnd, _lparam):
        if not _user32.IsWindowVisible(hwnd):
            return True
        length = _user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value
        if "书阁" in title or "Shuge" in title:
            found.append(int(hwnd))
            return False
        return True

    _user32.EnumWindows(WNDENUMPROC(callback), 0)
    if found:
        return found[0]
    return int(_user32.GetForegroundWindow() or 0)


def _build_filter(pairs: list[tuple[str, str]]) -> str:
    parts: list[str] = []
    for label, pattern in pairs:
        parts.append(label)
        parts.append(pattern)
    return "\0".join(parts) + "\0\0"


def _ensure_com() -> bool:
    """保证当前线程已初始化 COM。

    返回 True 表示这次是本线程初始化的，用完要 CoUninitialize；
    如果线程已经处于 MTA（RPC_E_CHANGED_MODE），COM 照样能用，不用配对。
    """
    try:
        hr = _ole32.CoInitializeEx(None, COINIT_APARTMENTTHREADED)
    except Exception:  # noqa: BLE001
        return False
    return hr in (0, 1)  # S_OK / S_FALSE


_KNOWN_FOLDERS = {
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "home": "{5E6C858F-0E22-4760-9AFE-EA3317B67173}",
}


def _folder_pidl(path: str):
    """把路径（或 known folder 别名）解析成 PIDL，失败返回 None。"""
    if not path:
        return None
    target = path
    key = path.strip("\\").lower()
    if key in _KNOWN_FOLDERS:
        target = "shell:::" + _KNOWN_FOLDERS[key]
    pidl = ctypes.c_void_p()
    attrs = ctypes.c_uint(0)
    hr = _shell32.SHParseDisplayName(ctypes.c_wchar_p(target), None, ctypes.byref(pidl), 0, ctypes.byref(attrs))
    if hr != 0 or not pidl:
        return None
    return pidl


def open_file(title: str, filters: list[tuple[str, str]], initial_dir: str = "") -> str:
    """弹出“打开文件”对话框，返回选中路径（取消返回空串）。"""
    if not _IS_WIN:
        return ""
    buffer = ctypes.create_unicode_buffer(32768)
    info = _OPENFILENAMEW()
    info.lStructSize = ctypes.sizeof(_OPENFILENAMEW)
    info.hwndOwner = owner_window()
    info.lpstrFilter = _build_filter(filters)
    info.lpstrFile = ctypes.cast(buffer, wt.LPWSTR)
    info.nMaxFile = len(buffer)
    info.lpstrTitle = title
    info.lpstrInitialDir = initial_dir or None
    info.Flags = OFN_EXPLORER | OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR | OFN_HIDEREADONLY
    info.lpstrDefExt = None
    if not _comdlg32.GetOpenFileNameW(ctypes.byref(info)):
        return ""  # 取消或出错
    return buffer.value or ""


def pick_folder(title: str, initial: str = "") -> str:
    """弹出“选择文件夹”对话框，返回选中路径（取消返回空串）。"""
    if not _IS_WIN:
        return ""
    owns_com = _ensure_com()
    root = _folder_pidl(initial) if initial else None
    display = ctypes.create_unicode_buffer(260)
    try:
        info = _BROWSEINFOW()
        info.hwndOwner = owner_window()
        info.pidlRoot = root
        info.pszDisplayName = ctypes.cast(display, wt.LPWSTR)
        info.lpszTitle = title
        info.ulFlags = BIF_RETURNONLYFSDIRS | BIF_USENEWUI
        pidl = _shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return ""
        try:
            path_buf = ctypes.create_unicode_buffer(32768)
            if not _shell32.SHGetPathFromIDListW(pidl, path_buf):
                return ""
            return path_buf.value or ""
        finally:
            _ole32.CoTaskMemFree(pidl)
    finally:
        if root:
            _ole32.CoTaskMemFree(root)
        if owns_com:
            _ole32.CoUninitialize()


EBOOK_FILTERS = [
    ("电子书", "*.epub;*.pdf;*.mobi;*.azw3;*.txt"),
    ("EPUB", "*.epub"),
    ("PDF", "*.pdf"),
    ("MOBI", "*.mobi"),
    ("AZW3", "*.azw3"),
    ("TXT", "*.txt"),
    ("所有文件", "*.*"),
]

COOKIE_FILTERS = [("Cookies 文本文件", "*.txt"), ("所有文件", "*.*")]
