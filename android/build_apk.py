"""不打 Gradle：直接 aapt2 + javac + d8 + zipalign + apksigner 出可安装的 APK。

为什么要自己拼：这个环境里 maven.google.com 不通，Gradle/AGP 拉不下依赖，
但 Android SDK 的 build-tools 是可直接下载的（dl.google.com 很快），
于是用最原始的那条链路：编译资源 → 编译 Java → dex → 对齐 → 签名。

用法：
    python android/build_apk.py                # 默认输出 dist/Shuge-1.0.5-android.apk
    python android/build_apk.py --version 1.0.5
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
BUILD = HERE / "build"
DIST = REPO / "dist"

TOOL_CANDIDATES = [
    Path(os.environ.get("ANDROID_BUILD_TOOLS", "")),
    HERE.parent / ".workbuddy/tmp/andtools/bt29/android-10",
    Path(r"C:\Users\Administrator\AppData\Local\Android\Sdk\build-tools\29.0.3"),
    Path(r"C:\Program Files (x86)\Android\android-sdk\build-tools\29.0.3"),
]
JAR_CANDIDATES = [
    Path(os.environ.get("ANDROID_PLATFORM", "")),
    Path(r"C:\Program Files (x86)\Android\android-sdk\platforms\android-28"),
    Path(r"C:\Users\Administrator\AppData\Local\Android\Sdk\platforms\android-34"),
]
JDK_CANDIDATES = [
    Path(os.environ.get("JAVA_HOME", "")) / "bin",
    Path(r"C:\Users\Administrator\.jdks\liberica-1.8.0_333\bin"),
]
KEYSTORE = HERE / "shuge-release.keystore"
KEY_ALIAS = "shuge"
KEY_PASS = "shuge-android"


def version_code_of(version: str) -> int:
    """1.0.5 → 10005：主版本占万位、次版本百位、修订个位，保证单调递增。"""
    parts = [int(x) for x in re.findall(r"\d+", version)[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0] * 10000 + parts[1] * 100 + parts[2]


def first_existing(candidates: list[Path], probe: str) -> Path:
    for candidate in candidates:
        if not str(candidate) or str(candidate) == ".":
            continue
        if (candidate / probe).exists():
            return candidate
    raise SystemExit(f"找不到需要的工具：{probe}（可用环境变量指定）")


def run(cmd: list[str], **kwargs) -> None:
    # Windows 上的 javac 用 GBK 输出，统一按替换模式解码，别让日志把构建带崩
    result = subprocess.run([str(c) for c in cmd], capture_output=True,
                            encoding="utf-8", errors="replace", **kwargs)
    if result.returncode != 0:
        print("命令失败：", " ".join(str(c) for c in cmd))
        print((result.stdout or "")[-4000:])
        print((result.stderr or "")[-4000:])
        raise SystemExit(result.returncode)
    return result


def prepare_assets() -> None:
    """把手机端界面（android/ui）整包放进 assets/ui。"""
    assets = BUILD / "assets" / "ui"
    if assets.parent.exists():
        shutil.rmtree(assets.parent)
    assets.mkdir(parents=True)
    copied = 0
    for item in (HERE / "ui").iterdir():
        if item.is_file():
            shutil.copy2(item, assets / item.name)
            copied += 1
    if not copied:
        raise SystemExit("android/ui 里没有界面文件")
    print(f"界面资源 {copied} 个文件")


def prepare_native() -> None:
    """内核伪装成 lib*.so 放进 jniLibs，安装后才允许执行。"""
    jni = BUILD / "native"
    if jni.exists():
        shutil.rmtree(jni)
    sources = {
        "arm64-v8a": [HERE / "prebuilt" / "libshugekernel-arm64.so",
                      REPO / ".workbuddy/tmp/libshugekernel-arm64.so"],
        "armeabi-v7a": [HERE / "prebuilt" / "libshugekernel-arm.so",
                        REPO / ".workbuddy/tmp/libshugekernel-arm.so"],
    }
    found = 0
    for abi, paths in sources.items():
        source = next((p for p in paths if p.is_file()), None)
        if source is None:
            print(f"跳过 {abi}：没有找到内核（{paths[0].name}）")
            continue
        target = jni / abi
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target / "libshugekernel.so")
        found += 1
        print(f"内核 {abi}: {source.name} {source.stat().st_size / 1048576:.1f} MB")
    if not found:
        raise SystemExit("没有可用的内核二进制，请先交叉编译 kernel-arm64")


def ensure_keystore(jdk: Path) -> None:
    if KEYSTORE.is_file():
        return
    print("生成签名密钥（只需一次，之后请保留该文件，否则升级会签名不一致）")
    run([
        str(jdk / "keytool.exe"), "-genkeypair", "-v",
        "-keystore", str(KEYSTORE),
        "-alias", KEY_ALIAS,
        "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
        "-storepass", KEY_PASS, "-keypass", KEY_PASS,
        "-dname", "CN=Shuge, OU=Mobile, O=Shuge, L=Local, ST=Local, C=CN",
    ])


def add_to_apk(apk: Path, entries: list[tuple[Path, str]]) -> None:
    """把 classes.dex / lib/*.so 塞进 aapt2 已经打好资源的 zip 里。"""
    with zipfile.ZipFile(apk, "a", zipfile.ZIP_DEFLATED) as zf:
        for source, arcname in entries:
            zf.write(source, arcname)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", default="1.0.5")
    parser.add_argument("--output", default="")
    args = parser.parse_args()

    tools = first_existing(TOOL_CANDIDATES, "aapt2.exe")
    android_jar = first_existing(JAR_CANDIDATES, "android.jar") / "android.jar"
    jdk = first_existing(JDK_CANDIDATES, "javac.exe")
    java = str(jdk / "java.exe")
    print(f"build-tools: {tools}\nandroid.jar: {android_jar}\njdk: {jdk}")

    if BUILD.exists():
        shutil.rmtree(BUILD)
    (BUILD / "classes").mkdir(parents=True)
    (BUILD / "dex").mkdir(parents=True)

    prepare_assets()
    prepare_native()

    version_code = version_code_of(args.version)
    manifest = HERE / "AndroidManifest.xml"
    text = manifest.read_text(encoding="utf-8")
    text = re.sub(r'android:versionCode="\d+"', f'android:versionCode="{version_code}"', text)
    text = re.sub(r'android:versionName="[^"]+"', f'android:versionName="{args.version}"', text)
    (BUILD / "AndroidManifest.xml").write_text(text, encoding="utf-8")

    print("① aapt2 compile")
    res_zip = BUILD / "res.zip"
    run([str(tools / "aapt2.exe"), "compile", "--dir", str(HERE / "res"), "-o", str(res_zip)])

    print("② aapt2 link")
    base_apk = BUILD / "base.apk"
    run([
        str(tools / "aapt2.exe"), "link",
        "-o", str(base_apk),
        "-I", str(android_jar),
        "--manifest", str(BUILD / "AndroidManifest.xml"),
        "-A", str(BUILD / "assets"),
        "--min-sdk-version", "23",
        "--target-sdk-version", "28",
        "--version-code", str(version_code),
        "--version-name", args.version,
        str(res_zip),
    ])

    print("③ javac")
    sources = sorted(str(p) for p in (HERE / "src").rglob("*.java"))
    run([
        str(jdk / "javac.exe"),
        "-source", "8", "-target", "8",
        "-encoding", "UTF-8",
        "-bootclasspath", str(android_jar),
        "-classpath", str(android_jar),
        "-d", str(BUILD / "classes"),
        *sources,
    ])

    print("④ d8")
    class_files = [str(p) for p in (BUILD / "classes").rglob("*.class")]
    run([
        java, "-cp", str(tools / "lib" / "d8.jar"), "com.android.tools.r8.D8",
        "--release", "--min-api", "23",
        "--lib", str(android_jar),
        "--output", str(BUILD / "dex"),
        *class_files,
    ])

    print("⑤ 组装")
    entries = [(BUILD / "dex" / "classes.dex", "classes.dex")]
    for abi_dir in (BUILD / "native").iterdir():
        entries.append((abi_dir / "libshugekernel.so", f"lib/{abi_dir.name}/libshugekernel.so"))
    add_to_apk(base_apk, entries)

    print("⑥ zipalign")
    aligned = BUILD / "aligned.apk"
    run([str(tools / "zipalign.exe"), "-f", "-p", "4", str(base_apk), str(aligned)])

    print("⑦ apksigner")
    ensure_keystore(jdk)
    output = Path(args.output) if args.output else DIST / f"Shuge-{args.version}-android.apk"
    output.parent.mkdir(parents=True, exist_ok=True)
    run([
        java, "-jar", str(tools / "lib" / "apksigner.jar"), "sign",
        "--ks", str(KEYSTORE),
        "--ks-key-alias", KEY_ALIAS,
        "--ks-pass", f"pass:{KEY_PASS}",
        "--key-pass", f"pass:{KEY_PASS}",
        "--min-sdk-version", "23",
        "--out", str(output),
        str(aligned),
    ])
    verify = run([
        java, "-jar", str(tools / "lib" / "apksigner.jar"), "verify", "--verbose", str(output),
    ])
    print(verify.stdout.strip()[:600])

    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"\n✅ {output}")
    print(f"   大小 {output.stat().st_size:,} 字节（{output.stat().st_size / 1048576:.1f} MB）")
    print(f"   SHA256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
