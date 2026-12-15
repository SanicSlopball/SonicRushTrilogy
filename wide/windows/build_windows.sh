#!/usr/bin/env bash
# Builds the Windows package on Linux (Addendum 54). Needs: g++-mingw-w64-x86-64-posix, cmake, ninja, curl, python3 + pip.
set -euo pipefail
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; WORK="$(dirname "$WIDE")"; OUT="${OUT:-$WORK/winbuild}"; M="$WORK/melonDS"
mkdir -p "$OUT/dl"
cmake -S "$M" -B "$M/buildwin" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$WIDE/windows/mingw.cmake" -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=OFF -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
ninja -C "$M/buildwin" core
x86_64-w64-mingw32-g++-posix -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -std=gnu++17 -fwrapv -Wno-invalid-offsetof -I"$M/src" -I"$M/buildwin/src" -I"$M/src/teakra/include" \
  "$WIDE/wideworker.cpp" "$WIDE/platform_stubs.cpp" -o "$OUT/wideworker.exe" "$M/buildwin/src/libcore.a" "$M/buildwin/src/teakra/src/libteakra.a" -static -lws2_32 -lpthread
[ -f "$OUT/dl/py.tar.gz" ] || curl -sSL -o "$OUT/dl/py.tar.gz" https://github.com/astral-sh/python-build-standalone/releases/download/20241016/cpython-3.12.7+20241016-x86_64-pc-windows-msvc-install_only.tar.gz
pip download --only-binary=:all: --platform win_amd64 --python-version 3.12 numpy==2.1.3 pillow pygame-ce scipy moderngl==5.12.0 glcontext -d "$OUT/dl/wheels" -q
P="$OUT/SonicRushWide"; rm -rf "$P"; mkdir -p "$P/bin" "$P/wide"; (cd "$P" && tar xzf "$OUT/dl/py.tar.gz"); find "$P/python" -name "*.pdb" -delete; rm -rf "$P/python/Lib/test" "$P/python/include" "$P/python/libs"
for w in "$OUT"/dl/wheels/*.whl; do python3 -c "import zipfile,sys; zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])" "$w" "$P/python/Lib/site-packages"; done
find "$P/python/Lib/site-packages" -type d -name tests -prune -exec rm -rf {} +
cp "$OUT/wideworker.exe" "$P/bin/"; cp "$WIDE"/{wideplay,workerlib,inputs,sr_widescreen_viewer,gpucomp}.py "$WIDE"/intro.txt "$WIDE"/pause_banner.npy "$P/wide/"
x86_64-w64-mingw32-gcc-posix -O2 -municode -o "$P/SonicRushWide.exe" "$WIDE/windows/launcher.c" -static
echo "built $P"
