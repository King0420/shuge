# 书阁 · Z-Library 桌面客户端

把命令行工具 [heartleo/zlib](https://github.com/heartleo/zlib) 变成了一个普通人也敢点的 Windows 图形软件：
不用记命令、不用开终端，搜索、看简介、选目录、下载，全在窗口里完成。

![搜索列表](docs/img/01-search.png)


## 下载即用

到 [Releases](../../releases/latest) 下载 **`Shuge-1.0.5.exe`**（即书阁主程序，约 20 MB，单文件，内置内核，无需安装 Python 或 Go）。
旁边附 `Shuge-1.0.5-manual.txt`，是首次使用的图文说明（GitHub 的 Release 资产名只接受 ASCII，所以文件名叫 `Shuge`，程序里显示的仍是「书阁」）。

书阁没有代码签名，第一次运行 Windows 可能提示「已保护你的电脑」，点「更多信息 → 仍要运行」即可；
也可以在文件属性里勾选「解除锁定」再打开。

第一次启动会走两步引导：

1. **选线路** —— 自动列出全部线路并逐条测试，绿色是可用（带响应耗时），红色写着失败原因（如「连接超时」）。
   点「自动选择」直接用它挑出的最快线路，也可以在下面手动添加自己的域名并当场测试。
2. **登录** —— 输入自己的账号邮箱与密码；没有密码登录方式时，可以「导入 cookies.txt」。

登录后顶部搜索书名 / 作者 / ISBN，点封面打开详情，点「下载到电脑」即可。下载进度在右下角队列里，
按字节实时刷新百分比、已下载体积、当前速度和剩余时间；完成后可以直接「打开」或「打开位置」。

「下载历史」是从账号同步的云端记录，接口本身只给书名和元信息、不给封面，
所以书阁会另开一个后台小进程逐本回查封面地址并缓存下来：第一次打开先是彩色占位块，
几十秒内会一张张换成真封面，之后就一直有。批量回查放在独立进程里做，是为了不拖慢主程序的搜索和翻页。

封面图本身也存了一份在本地（`%APPDATA%\Shuge\covers\`），而且是按**书**存的，不是按图片网址：
同一本书在不同线路上会给出不同的镜像域名，换条线路照样命中，不用重新下载。
加上浏览器自己的缓存，来回翻页、反复看同一批书时封面是直接出来的，不再一张张重新请求。

下载走与应用同一份登录会话的直连通道：先向线路要一条下载直链（约 1 秒），然后自己接管传输。
相比内核「先挨个探测镜像再开始下、每 10% 才报一次」的做法，开头没有十几秒的空等，进度也不会一跳一跳。
连接中途断了会自动重连一次，仍然不行就退回内核下载，不会卡在那里不动。

![书籍详情](docs/img/02-detail.png)
![下载队列](docs/img/03-queue.png)


## Android 版（APK）

手机端不是把桌面界面压扁，而是一套**只做三件事**的独立界面：输入书名 → 搜索 → 下载。
到 [Releases](../../releases/latest) 下载 **`Shuge-1.0.5-android.apk`**（约 13.6 MB，含 arm64-v8a 与 armeabi-v7a
两套原生库，Android 6.0 及以上）。

- **三个标签页**：搜索（结果列表 + 详情弹层）、下载（进度 / 已完成记录，重启后仍在）、我的（账号、下载额度、线路、下载位置）。
  没有收藏、推荐、榜单，也没有微信读书——手机上不需要。
- **一个按钮四种状态**：列表和详情里的下载键会跟着任务走：`下载` → `42%`（带填充进度）→ `打开` → 失败时为 `重试`。
- **内核没有换**：桌面版那颗 Go 内核用 NDK 交叉编译成 Android 原生可执行文件，按 Android 的规则改名 `libshugekernel.so`
  放进 `jniLibs`，运行时从 `nativeLibraryDir` 执行。Java 只做三件事：调内核、把桌面版的本地接口实现一遍、用 WebView 装界面。
- **界面是独立的**：`android/ui` 下四个文件（`index.html` / `style.css` / `app.js` / `bridge.js`），原生 JS、无构建步骤，
  ES5 写法，老 WebView 也能跑。`bridge.js` 把 `window.Shuge.request(...)` 包成 Promise，其余全部是普通 DOM 操作。
- **跟随系统深浅色**：`prefers-color-scheme` 切换配色，同时通过桥接把状态栏、导航栏一起换掉，深色下不会留一条亮边。
- **下载到手机**：默认存到 `Download/书阁`，完成后点「打开」交给系统里能读该格式的应用；拿不到公共目录权限时退回应用自己的目录。
- **失败说人话**：内核的英文报错统一翻译成中文；封面取不到时显示带书名首字的占位块，等 3 秒还没出来会改走本地缓存再试一次。

![手机首页](docs/img/08-android-home.png)
![手机搜索](docs/img/09-android-search.png)
![手机详情](docs/img/10-android-detail.png)

## 线路（域名）

Z-Library 的入口域名换得勤，同一时间往往只有一两条能用，所以「线路」被当成一等公民：

- **一次看到全部**：内置常用线路 + 从任意可用线路自动抓回来的官方镜像 + 你自己加的，去重后一起列出。
- **每条都能测**：向线路的公开接口发一次请求，返回「可用 + 耗时」或具体失败原因（超时／DNS／403／证书），
  结果会记住，下次打开还看得到。
- **自动挑最快的**：「自动选择最快」测完立刻切过去。平时不会自己乱跳——只有当前线路连续两次都探不通，
  启动时才在后台换一条；换线时会把原线路的登录凭据一并沿用过去，不需要重新输密码。
- **手动加、随时删**：填完整地址（如 `https://zlib.bz`）点「添加并测试」，通过后标记为「自定义」，点「移除」即可删掉。
- **不往死路上走**：点击已判定不可用的线路不会切换，避免把自己切到一个打不开的域名上。
- 列表按可用性排序：能用的排在最前（按响应时间从快到慢），未测过的居中，连不上的沉底。

![设置](docs/img/05-settings.png)

## 做了什么

原项目是 Go 写的 TUI/CLI，功能全但门槛高。这一版在**不改动内核**的前提下，加了一层桌面外壳：

| 原本 | 现在 |
| --- | --- |
| `zlib doctor` + 手抄域名 | 线路列表逐条测试，显示耗时/失败原因，可自动选最快、可手动增删 |
| `zlib login --domain ... --email ... --password ...` | 表单登录，失败给出中文原因 |
| `zlib search "dune" --ext epub --page 2 --json` | 搜索框 + 格式/语言/年份/排序筛选 + 分页 |
| 终端里翻表格 | 封面网格、标签、简介抽屉 |
| `zlib download id:hash --dir ...` | 一键下载、实时进度、可取消、完成即打开 |
| `zlib favorites / recommended / most-popular / history` | 侧栏四个列表页 |
| `zlib profile` | 侧栏账号卡片 + 今日额度进度条 |
| `zlib weread login`（终端里扫码） | 设置里弹窗扫码，扫完自动登录 |
| 手动 `--send-to-weread` | 下载时勾选，或设置里默认开启 |
| `zlib weread import <文件>`（终端） | 设置 → 账号 → 微信读书「导入本地书籍」，选 EPUB/PDF/MOBI/AZW3/TXT 直接上架 |

界面细节：搜索 `Ctrl+F` 聚焦、`Esc` 关抽屉或扫码窗、卡片悬停浮起、封面取不到时按书名生成配色书脊（不影响下载）、
下载先落到临时目录再原子移动到目标文件夹（取消不会留下半截文件）；登录失败会在表单里直接给出红色提示
（原始报错折叠在「技术细节」里），不需要去角落里找提示条。

列表页会缓存最近一次结果并做请求去重：切回看过的页面是瞬间出图，连点导航不会因为旧请求晚到而弹出错误；
鼠标悬停侧栏时会顺手预热那一页，窗口内所有内容都在右侧滚动区域内，不再整页溢出。

![首次登录](docs/img/04-onboarding.png)
![登录失败提示](docs/img/07-login-error.png)

## 账号信息存在哪里

**仓库里没有任何账号信息**，程序也不会把账号密码上传到第三方。登录状态由内置内核保存在本机：

| 文件 | 位置 | 内容 |
| --- | --- | --- |
| Z-Library 会话 | `%USERPROFILE%\.config\zlib\session.json` | `remix_userid` / `remix_userkey` 两个登录 cookie + 当前线路（等价于「保持登录」），**没有密码** |
| 应用设置 | `%APPDATA%\Shuge\config.json` | 线路、代理、下载目录、格式与语言偏好、微信读书开关，**没有密码** |
| 运行日志 | `%APPDATA%\Shuge\app.log` | 启动/退出与端口等排错信息，**没有账号密码** |
| 封面缓存 | `%APPDATA%\Shuge\covers` | 书籍封面图片 |
| 微信读书 | 由内核自己管理（同样在 `%USERPROFILE%\.config\zlib` 下） | 扫码后的登录凭据 |

补充说明：

- 密码只在你点「登录」时通过一次子进程参数交给内核去换 cookie，**书阁不落盘、不写日志**；之后一切请求都靠上面的会话 cookie。
- `cookies.txt` 导入只在登录时读取一次，不复制、不外传。
- 所有网络请求只发往你选定的 Z-Library 线路（以及微信读书的官方接口）；书阁本身没有任何服务器、不做统计上报。
- 想彻底清除：退出书阁后删掉 `%APPDATA%\Shuge` 与 `%USERPROFILE%\.config\zlib` 两个文件夹即可，等同于注销。
- 换机器或重装系统，把这两处一起带走就等于带着登录状态；只想清登录、保留设置，就只删 `session.json`。
- 本仓库的截图与演示数据都使用虚构账号（`reader@example.com`），不含任何真实用户信息。
- Android 版同一套规则：会话与设置在应用私有目录（`/data/data/com.king.shuge/`）里，卸载即彻底清除，不需要手动删文件。

## 从源码运行

```bash
python -m pip install pywebview pyinstaller
python scripts/fetch_vendor.py   # 从上游 Release 取 vendor/zlib.exe（仓库里不放 19 MB 二进制）
python main.py                   # 正常启动
python main.py --demo            # 示例数据预览界面，不联网、不需要账号、不改本机设置
python main.py --serve --demo --port 8731   # 只开本地服务，方便在浏览器里调界面
```

环境要求：Windows 10/11、Python 3.11+、系统自带 WebView2 运行时（装过 Edge 就有）。

## 打包

```bash
python build.py
```

产物：`dist/书阁.exe` + `dist/使用说明.txt`。脚本会清理旧产物、内置 `vendor/zlib.exe` 与 `app/ui` 资源、
带图标一次性打包成单文件。

Android 包不用 Gradle，走 `aapt2 → javac → d8 → 组装 → zipalign → apksigner` 这一串原生工具
（只需要 JDK 8、SDK 里的 `android.jar` 和任一份 build-tools）：

```bash
./android/build_kernel.sh      # 先把内核交叉编译成 android/prebuilt/*.so
python android/build_apk.py    # 再出 dist/Shuge-1.0.5-android.apk
```

内核源码不随仓库走（和 `vendor/zlib.exe` 一样），`build_kernel.sh` 靠 `ZLIB_SRC` / `NDK` 两个环境变量指向本地副本。

## 结构

```
main.py              入口：起本地服务 → 开 WebView2 原生窗口
build.py             PyInstaller 一键打包
scripts/fetch_vendor.py  取上游内核二进制（不进仓库）
app/
  server.py          本地 HTTP API（搜索/登录/下载/设置/线路/封面代理）+ 静态资源
  domains.py         线路清单与探测：内置+自动发现的镜像、并发测速、挑最快的一条
  zlibcli.py         对 zlib.exe 的封装：调用、JSON 解析、英文报错→中文人话
  downloader.py      直连下载：向 EAPI 要直链、字节级进度/速度/剩余时间、断线重连
  jobs.py            下载队列：直连优先、内核兜底、取消、成功后原子移动
  weread.py          微信读书扫码登录：把内核的字符二维码还原成可绘制的点阵
  prefs.py           本机偏好（和内核自己的配置分开存）
  demo.py            演示数据，仅 --demo 使用
  ui/                界面（原生 HTML/CSS/JS，无构建步骤）
  assets/            图标
vendor/zlib.exe      内置内核（上游 Release，MIT），构建前用脚本拉取
android/             Android 应用：Manifest、Java 接口层、手机端页面、手工打包脚本
  src/com/king/shuge/  Kernel(调内核) Api(本地接口) Jobs(队列+完成记录) Covers(封面) Lines(线路) MainActivity(WebView)
  ui/                手机端页面：index.html / style.css / app.js / bridge.js（原生 JS，无构建）
  build_kernel.sh    交叉编译内核 → prebuilt/*.so
  build_apk.py       aapt2/javac/d8/zipalign/apksigner 七步出包
  prebuilt/          交叉编译产物（不进仓库）
tools/               开发辅助：界面截图、打开位置回归检查（不随软件发布）
docs/img/            README 截图（全部用演示数据拍摄）
```

## 设计取舍

- **不做协议重写**：所有网络请求仍由上游内核完成，界面只消费 `--json` 输出。
  上游修了镜像、改了接口，重新替换 `vendor/zlib.exe` 即可，不用改界面代码。
- **登录密码不落地**：只通过一次子进程参数交给内核，之后靠内核自己的会话文件。
- **偏好与内核配置分离**：界面不改写 `zlib config`，避免和用户终端里的设置互相打架。
- **失败必须说人话**：内核的英文报错统一翻译成可操作的中文提示，原始报错折叠在「技术细节」里。
- **打开位置不靠 `explorer /select`**：它在路径含空格时会静默打开「文档」，改用 `SHOpenFolderAndSelectItems`。

## 已知限制

- 需要自备 Z-Library 账号；没有账号无法使用。
- 下载服务器不支持分段请求（`Range` 返回 416），所以只能单连接传输，网速差时无法多线程加速。
- 封面图依赖线路直连，被人机验证拦截时显示配色占位封面（不影响下载）。
- 微信读书导入依赖其非公开接口，微信风控要求验证时可能失败。
- 自动发送到 Kindle 已移除：该功能需要在命令行单独配置 Kindle 邮箱与 SMTP，普通用户几乎用不到。
- 可执行文件未签名，首次运行需要手动放行 SmartScreen。
- Android 版是新加的平台，界面按 390×844 逐页核对过；各机型 WebView 版本差异（尤其封面加载与存储权限）
  可能还需要打磨，遇到问题欢迎提 issue。
- 手机端只有搜索与下载，不提供收藏 / 推荐 / 榜单 / 微信读书；已有的下载记录会保留在「下载」页，删掉文件后自动消失。

## 版权

本仓库的界面与外壳代码以 MIT 许可发布（见 [LICENSE](LICENSE)）；
内置内核来自 [heartleo/zlib](https://github.com/heartleo/zlib)，同样为 MIT，版权归其作者。

请遵守所在地区的版权法规，仅下载你有权获取的内容。本项目不提供任何书籍资源，也不托管任何内容。
