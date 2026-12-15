#!/usr/bin/env bash
# Windows build with llvm-mingw (Addendum 86). Needs /opt/llvm-mingw (github.com/mstorsjo/llvm-mingw release, ucrt ubuntu x86_64), cmake, ninja.
# Usage: bash windows/build_windows_llvm.sh OUTDIR   -> OUTDIR/wideworker.exe, OUTDIR/SonicRushWide.exe
set -euo pipefail
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; M="$(dirname "$WIDE")/melonDS"; OUT="${1:-$WIDE/../winout}"; L=/opt/llvm-mingw/bin
mkdir -p "$OUT"
[ -f "$M/buildwin/build.ninja" ] || cmake -S "$M" -B "$M/buildwin" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$WIDE/windows/llvm-mingw.cmake" -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=OFF -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
ninja -C "$M/buildwin" core
$L/x86_64-w64-mingw32-clang++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -std=gnu++17 -fwrapv -Wno-invalid-offsetof -I"$M/src" -I"$M/buildwin/src" -I"$M/src/teakra/include" \
  "$WIDE/wideworker.cpp" "$WIDE/platform_stubs.cpp" -o "$OUT/wideworker.exe" "$M/buildwin/src/libcore.a" "$M/buildwin/src/teakra/src/libteakra.a" -static -lws2_32 -lpthread
$L/x86_64-w64-mingw32-clang -O2 -municode -o "$OUT/SonicRushWide.exe" "$WIDE/windows/launcher.c" -static
echo "built $OUT"
