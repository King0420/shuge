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


def main() -> int:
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
    window = webview.create_window(
        "书阁 · Z-Library 桌面客户端",
        url=url,
        width=1240,
        height=840,
        min_size=(1000, 660),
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
        webview.start(gui="edgechromium", debug=args.debug)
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
