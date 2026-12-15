#!/usr/bin/env bash
# Windows build with zig as the mingw-w64 cross compiler (Addendum 117; llvm-mingw release downloads were not reachable).
# Needs: pip install ziglang; wrappers in /opt/zigmingw/bin (x86_64-w64-mingw32-clang/clang++/ar/ranlib/windres -> zig cc/c++/ar/ranlib/rc
# -target x86_64-windows-gnu). Usage: bash windows/build_windows_zig.sh OUTDIR -> OUTDIR/wideworker.exe, OUTDIR/SonicRushWide.exe
set -euo pipefail
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"; M="$(dirname "$WIDE")/melonDS"; OUT="${1:-$WIDE/../winout}"; L=/opt/zigmingw/bin
mkdir -p "$OUT"
[ -f "$M/buildwinjit/build.ninja" ] || cmake -S "$M" -B "$M/buildwinjit" -G Ninja -DCMAKE_TOOLCHAIN_FILE="$WIDE/windows/zig-mingw.cmake" -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=ON -DENABLE_OGLRENDERER=OFF -DENABLE_LTO_RELEASE=OFF
ninja -C "$M/buildwinjit" core
$L/x86_64-w64-mingw32-clang++ -O2 -DNDEBUG -DSR_RELEASE -DJIT_ENABLED -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -std=gnu++17 -fwrapv -Wno-invalid-offsetof -I"$M/src" -I"$M/buildwinjit/src" -I"$M/src/teakra/include" \
  "$WIDE/wideworker.cpp" "$WIDE/platform_stubs.cpp" -o "$OUT/wideworker.exe" "$M/buildwinjit/src/libcore.a" "$M/buildwinjit/src/teakra/src/libteakra.a" -static -lws2_32
$L/x86_64-w64-mingw32-clang -O2 -municode -o "$OUT/SonicRushWide.exe" "$WIDE/windows/launcher.c" -static
# Addendum 135: native 3D renderer (OpenGL 3.3 + texture barrier, own hidden WGL context); ship as wide/native/native3d.dll
G="$M/src/frontend"
$L/x86_64-w64-mingw32-clang -O2 -I"$G" -c -o "$OUT/glad.o" "$G/glad/glad.c"   # m165: glad.c as C (zig c++ refuses -std=gnu++17 on a .c file)
$L/x86_64-w64-mingw32-clang++ -O2 -shared -std=gnu++17 -I"$G" -o "$WIDE/native/native3d.dll" "$WIDE/native/native3d.cpp" "$OUT/glad.o" -lopengl32 -lgdi32 -luser32
$L/x86_64-w64-mingw32-clang -O2 -shared -o "$WIDE/native/srfast.dll" "$WIDE/native/srfast.c"   # m165: native compositor helpers
echo "built $OUT"
