"""把书阁打包成一个可以直接双击运行的 Windows 程序。

用法：python build.py
产物：dist/书阁.exe（单文件，内置 zlib 内核与界面资源）
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEP = ";" if os.name == "nt" else ":"

README = r"""书阁 · Z-Library 桌面客户端
==============================

怎么用
------
1. 双击“书阁.exe”。第一次启动会列出所有内置线路，并逐条测试是否可用。
   - 绿色“可用 1.2s”表示这条线路能连上；红色显示的是失败原因（如连接超时）。
   - 点“自动选择”会挑一条当前能用的、响应最快的线路。
   - 想单独复查某条线路，点它右边的“测试”即可。
   - 线路列表里没有你常用的域名？在下面输入框填完整地址（如 https://zlib.bz），
     点“添加并测试”，通过后会保存下来。
   - 没有密码登录方式时，可以导入浏览器的 cookies.txt（Netscape 格式）。
   - 账号密码填错时，登录界面会直接显示红色错误提示。
2. 登录后在顶部搜索书名、作者或 ISBN，点到书就可以下载。
   右下角的下载队列会显示百分比、已下载体积、速度和剩余时间；
   中途断线会自动重连，仍然不行就自动换成备用下载方式。
3. 下载保存在“设置 → 下载 → 下载到”指定的文件夹，默认是
   用户目录\Downloads\Z-Library。
4. 想把书同步到微信读书：设置 → 账号 → 微信读书 → “扫码登录”，
   用手机微信扫窗口里的二维码并在手机上确认即可。登录后可勾选
   “自动导入微信读书”，下载完成后会自动上传。
   已经有 EPUB/PDF/MOBI/AZW3/TXT 文件的话，点“导入本地书籍”直接选文件
   上传到书架，不需要重新扫码。

线路（网络）
------------
- 设置 → 网络 里可以看到全部线路、当前线路和每条的测试结果。
  列表默认把当前能用的排在前面（按响应速度从快到慢），测不通的沉到最后，
  所以你最该点的那几条永远在最上面。
- “测试全部”会重新测一遍；“自动选择最快”会切到当前最通畅的一条。
- 不会自己乱跳线路：只有在当前线路连续两次探测都失败（间隔 1.5 秒、超时 9 秒）
  之后，才自动换到能用的那条，并在右下角提示换到了哪里。
- 换线路不用重新登录：第一次登录成功后会把登录凭据在本机存一份，
  换到别的线路时自动沿用；切回原线路也会取回当时那份。
- 手动添加的线路会标记为“自定义”，可以随时“移除”。
- 使用代理时，在代理框里填完整地址，例如 http://127.0.0.1:7890。

常见问题
--------
- 页面打不开、下载失败：设置 → 网络 → 点“测试全部”，再点“自动选择最快”。
  下载失败的卡片上也会提示换线路。
- 提示“当前网络无法连接任何可用线路”：所有线路都不通，请检查网络或填写代理。
- 提示“邮箱或密码不正确”：确认账号密码；也可以改用 cookies.txt 导入登录。
- 换了线路后仍提示未登录：说明这台机器上还没有成功登录过（首次登录才会存凭据），
  在任意一条能用的线路上登录一次，之后换线路都会自动沿用。
- 书籍封面显示为色块：该线路的封面图被拦截，不影响下载。
- 窗口太大、显示不全：1.0.2 起会按屏幕可用区域自动定大小并居中，若仍不合适可拖动边框调整，
  或用系统缩放（设置 → 显示 → 缩放）调小一档。
- 没登录时点「我的收藏 / 为你推荐 / 下载历史」会提示先登录，这是正常的，不是出错。
- 扫码二维码提示已过期：点“刷新二维码”重新扫。
- 想换账号：设置 → 账号 → 退出登录。

说明
----
书阁是开源命令行工具 zlib（github.com/heartleo/zlib）的图形界面版本，
内核版本随发行包内置。请遵守所在地区的版权法规，仅下载你有权获取的内容。
"""


def main() -> int:
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        print("缺少 PyInstaller，请先运行：python -m pip install pyinstaller")
        return 1

    cli = ROOT / "vendor" / "zlib.exe"
    if not cli.is_file():
        print(f"找不到内置的 zlib 程序：{cli}")
        return 1

    for folder in ("build", "dist"):
        shutil.rmtree(ROOT / folder, ignore_errors=True)

    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "书阁",
        "--icon", str(ROOT / "app" / "assets" / "icon.ico"),
        "--add-data", f"{ROOT / 'app' / 'ui'}{SEP}app/ui",
        "--add-binary", f"{cli}{SEP}.",
        "--hidden-import", "tkinter",
        "--hidden-import", "clr",
        "--hidden-import", "clr_loader",
        "--hidden-import", "pythonnet",
        "--collect-all", "webview",
        "--exclude-module", "numpy",
        "--exclude-module", "PIL",
        "--exclude-module", "matplotlib",
        "--exclude-module", "test",
        str(ROOT / "main.py"),
    ]
    print(" ".join(args))
    result = subprocess.run(args, cwd=str(ROOT))
    if result.returncode != 0:
        return result.returncode

    dist = ROOT / "dist"
    (dist / "使用说明.txt").write_text(README, encoding="utf-8")
    exe = dist / "书阁.exe"
    if exe.is_file():
        print(f"\n完成：{exe}  ({exe.stat().st_size / 1048576:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
