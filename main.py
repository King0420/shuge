"""书阁 · Z-Library 桌面客户端 — 程序入口。

启动本地接口服务，再把界面装进一个 Edge WebView2 原生窗口里。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
import urllib.request


def _redirect_streams() -> None:
    """Windowed builds have no stdout/stderr; point them at a log file.

    Without this any stray print() or traceback would raise AttributeError and
    take the whole app down silently.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        base = os.environ.get("APPDATA") or str(os.path.expanduser("~"))
        log_dir = os.path.join(base, "Shuge")
        os.makedirs(log_dir, exist_ok=True)
        stream = open(os.path.join(log_dir, "app.log"), "a", encoding="utf-8", buffering=1)
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _log(message: str) -> None:
    """Append a line to %APPDATA%\\Shuge\\app.log (windowed builds have no console)."""
    try:
        base = os.environ.get("APPDATA") or str(os.path.expanduser("~"))
        folder = os.path.join(base, "Shuge")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "app.log"), "a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except OSError:
        pass


def _fatal(message: str, detail: str = "") -> None:
    """Show a native message box when the GUI cannot even start."""
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, f"{message}\n\n{detail}"[:1800], "书阁 · 启动失败", 0x10)
    except Exception:
        print(message, detail, file=sys.stderr)


def _selftest(port: int) -> int:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=60) as response:
        data = json.loads(response.read().decode("utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2)[:3000])
    return 0


def _dpi_scale() -> float:
    """系统缩放比例，125% 就是 1.25。"""
    try:
        import ctypes

        try:
            dpi = ctypes.windll.user32.GetDpiForSystem()
        except Exception:
            hdc = ctypes.windll.user32.GetDC(0)
            dpi = ctypes.windll.gdi32.GetDeviceCaps(hdc, 88)  # LOGPIXELSX
            ctypes.windll.user32.ReleaseDC(0, hdc)
        return (dpi or 96) / 96.0
    except Exception:
        return 1.0


def _work_area() -> tuple[int, int, int, int]:
    """桌面可用区域（不含任务栏），单位是物理像素。"""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
        user32 = ctypes.windll.user32
        return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    except Exception:
        return 0, 0, 1920, 1040


def _target_bounds() -> tuple[int, int, int, int]:
    """目标窗口位置与大小（物理像素）：界面像素按 1180×760 封顶，四周留白后居中。"""
    scale = _dpi_scale()
    left, top, area_w, area_h = _work_area()
    css_w, css_h = area_w / scale, area_h / scale
    width_css = int(min(1180, max(880, css_w - 110)))
    height_css = int(min(760, max(600, css_h - 130)))
    width = min(int(width_css * scale), area_w - 16)
    height = min(int(height_css * scale), area_h - 16)
    x = left + max(0, (area_w - width) // 2)
    y = top + max(0, (area_h - height) // 2)
    return x, y, width, height


def _find_window(title: str) -> int:
    """按标题找自己的窗口句柄。"""
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        proc = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        hits: list[int] = []

        def callback(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            if not length:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title:
                hits.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(proc(callback), 0)
        return hits[0] if hits else 0
    except Exception:
        return 0


def _place_window(title: str) -> None:
    """窗口出现后按屏幕可用区域摆正：小屏不再被裁掉，固定居中。

    pywebview 建窗时会按系统缩放把尺寸再放大一遍，直接传 width/height
    容易算错单位；这里等窗口真的出来，用 SetWindowPos 按物理像素纠正。
    """
    hwnd = 0
    for _ in range(40):
        hwnd = _find_window(title)
        if hwnd:
            break
        time.sleep(0.15)
    if not hwnd:
        return
    try:
        import ctypes

        x, y, width, height = _target_bounds()
        SWP_NOZORDER, SWP_NOACTIVATE = 0x0004, 0x0010
        ctypes.windll.user32.SetWindowPos(hwnd, 0, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE)
        _log(f"window placed {width}x{height} at {x},{y} (dpi {_dpi_scale():.2f})")
    except Exception as exc:  # noqa: BLE001
        _log(f"window place failed: {exc!r}")


def _window_geometry() -> tuple[int, int, int, int]:
    """建窗时先给一个稳妥的初始尺寸，随后由 _place_window 精确纠正。"""
    scale = _dpi_scale()
    left, top, area_w, area_h = _work_area()
    width = min(int(1180 * scale), max(880, area_w - 40))
    height = min(int(760 * scale), max(600, area_h - 40))
    return width, height, left + max(0, (area_w - width) // 2), top + max(0, (area_h - height) // 2)


TITLE = "书阁 · Z-Library 桌面客户端"


def main() -> int:
    # 隐藏入口：补封面用的子进程。必须在 argparse / webview 之前处理，
    # 这样打包后同一个 exe 被自己拉起来时只跑这一件事就退出。
    if "--covers-worker" in sys.argv:
        from app import covers
        from app.zlibcli import data_dir

        try:
            covers.run_worker(data_dir())
        except Exception:  # noqa: BLE001 - 子进程失败不应弹窗或留日志噪音
            return 1
        return 0

    _redirect_streams()
    parser = argparse.ArgumentParser(description="书阁 · Z-Library 桌面客户端")
    parser.add_argument("--demo", action="store_true", help="用示例数据预览界面（不联网、不登录）")
    parser.add_argument("--selftest", action="store_true", help="只启动后端并打印状态，然后退出")
    parser.add_argument("--debug", action="store_true", help="打开 WebView 调试工具")
    parser.add_argument("--serve", action="store_true", help="只启动本地服务（调试界面用）")
    parser.add_argument("--port", type=int, default=0, help="指定本地端口（默认随机）")
    args = parser.parse_args()

    from app.server import create_server

    holder: dict = {}

    def picker(initial: str) -> str:
        window = holder.get("window")
        if window is None:
            return ""
        import webview

        result = window.create_file_dialog(webview.FOLDER_DIALOG, directory=initial or "")
        if not result:
            return ""
        return result[0] if isinstance(result, (list, tuple)) else str(result)

    _log(f"start demo={args.demo}")
    try:
        httpd, app, port = create_server(demo=args.demo, picker=picker, port=args.port)
        _log(f"server on 127.0.0.1:{port}")
    except Exception:
        _fatal("本地服务启动失败。", traceback.format_exc()[-1200:])
        return 1

    if args.selftest:
        try:
            return _selftest(port)
        finally:
            httpd.shutdown()

    if args.serve:
        print(f"http://127.0.0.1:{port}/", flush=True)
        try:
            import time

            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
        finally:
            httpd.shutdown()

    try:
        import webview
    except Exception:
        _fatal("缺少界面组件（pywebview），请重新安装本软件。", traceback.format_exc()[-800:])
        return 1

    url = f"http://127.0.0.1:{port}/"
    win_w, win_h, win_x, win_y = _window_geometry()
    _log(f"window geometry {win_w}x{win_h} at {win_x},{win_y}")
    window = webview.create_window(
        TITLE,
        url=url,
        width=win_w,
        height=win_h,
        x=win_x,
        y=win_y,
        min_size=(880, 600),
        background_color="#f5f2ec",
        text_select=True,
    )
    holder["window"] = window
    _log("window created")

    try:
        window.events.closed += lambda: _log("window closed")
    except Exception:
        pass

    try:
        _log("webview.start")
        webview.start(_place_window, (TITLE,), gui="edgechromium", debug=args.debug)
        _log("webview.start returned")
    except Exception:
        _fatal("窗口创建失败，请确认系统已安装 WebView2 运行时。", traceback.format_exc()[-1200:])
        return 1
    finally:
        _log("shutdown")
        try:
            httpd.shutdown()
        except Exception:
            pass

    os._exit(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
