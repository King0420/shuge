#!/usr/bin/env bash
# 把上游内核交叉编译成 Android 原生可执行文件，供 build_apk.py 打进 jniLibs。
#
# 为什么要改名成 .so：Android 只允许从 nativeLibraryDir 执行文件，
# 而那个目录里的东西必须长得像共享库（lib<name>.so）。内核其实是普通 ELF 可执行文件，
# 改名不影响它自己运行，只是借用这条通道绕过「应用私有目录禁止执行」的限制。
#
# 用法（先准备 Go 1.22+ 与 NDK r26+，再指向上游源码目录）：
#   NDK=/path/to/android-ndk-r27c \
#   ZLIB_SRC=/path/to/heartleo-zlib \
#   ./android/build_kernel.sh
#
# 产物：android/prebuilt/libshugekernel-arm64.so、libshugekernel-arm.so

set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
NDK=${NDK:?请设置 NDK 指向 android-ndk 目录}
ZLIB_SRC=${ZLIB_SRC:?请设置 ZLIB_SRC 指向上游 heartleo/zlib 源码目录}
API=${API:-21}          # Android 5.0 起，和 minSdk 对得上

host=windows-x86_64
[ -d "$NDK/toolchains/llvm/prebuilt/linux-x86_64" ] && host=linux-x86_64
[ -d "$NDK/toolchains/llvm/prebuilt/darwin-x86_64" ] && host=darwin-x86_64
tool=$NDK/toolchains/llvm/prebuilt/$host/bin

[ -f "$tool/aarch64-linux-android${API}-clang" ] || { echo "找不到 $tool 下的 clang，检查 NDK 路径"; exit 1; }
[ -f "$ZLIB_SRC/cmd/zlib/main.go" ] || { echo "$ZLIB_SRC 不像内核源码（缺 cmd/zlib）"; exit 1; }

mkdir -p "$here/prebuilt"
cd "$ZLIB_SRC"

build() { # $1=GOARCH  $2=clang 前缀  $3=输出文件名
  echo "→ $1"
  CGO_ENABLED=1 GOOS=android GOARCH="$1" \
    CC="$tool/$2${API}-clang" \
    go build -buildmode=pie -trimpath -ldflags "-s -w" \
    -o "$here/prebuilt/$3" ./cmd/zlib
  echo "✅ $3  $(du -h "$here/prebuilt/$3" | cut -f1)"
}

build arm64 aarch64-linux-android           libshugekernel-arm64.so
build arm   armv7a-linux-androideabi        libshugekernel-arm.so

echo
echo "下一步：python android/build_apk.py"
