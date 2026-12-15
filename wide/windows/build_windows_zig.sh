#!/usr/bin/env bash
# Windows build with zig as the mingw-w64 cross compiler (Addendum 117; llvm-mingw release downloads were not reachable).
# Needs: pip install ziglang; wrappers in /opt/zigmingw/bin (x86_64-w64-mingw32-clang/clang++/ar/ranlib/windres -> zig cc/c++/ar/ranlib/rc
# -target x86_64-windows-gnu). Usage: bash windows/build_windows_zig.sh OUTDIR -> OUTDIR/wideworker.exe, OUTDIR/SonicRushWide.exe
set -euo pipefail
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; M="$(dirname "$WIDE")/melonDS"; OUT="${1:-$WIDE/../winout}"; L=/opt/zigmingw/bin
mkdir -p "$OUT"
[ -f "$M/buildwin/build.ninja" ] || cmake -S "$M" -B "$M/buildwin" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$WIDE/windows/zig-mingw.cmake" -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=OFF -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
ninja -C "$M/buildwin" core
$L/x86_64-w64-mingw32-clang++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -std=gnu++17 -fwrapv -Wno-invalid-offsetof -I"$M/src" -I"$M/buildwin/src" -I"$M/src/teakra/include" \
  "$WIDE/wideworker.cpp" "$WIDE/platform_stubs.cpp" -o "$OUT/wideworker.exe" "$M/buildwin/src/libcore.a" "$M/buildwin/src/teakra/src/libteakra.a" -static -lws2_32
$L/x86_64-w64-mingw32-clang -O2 -municode -o "$OUT/SonicRushWide.exe" "$WIDE/windows/launcher.c" -static
echo "built $OUT"
