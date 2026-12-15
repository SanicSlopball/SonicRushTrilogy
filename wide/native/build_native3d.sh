#!/usr/bin/env bash
# Addendum 135: build the native 3D renderer. Linux: native3d.so (headless EGL; libEGL.so.1 from Mesa or the GPU driver).
# Windows: see windows/build_windows_zig_jit.sh (native3d.dll, WGL). The EGL/KHR headers come from melonDS's glad copy (inc/ holds the two it needs).
set -euo pipefail
N="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"; G="$N/../../melonDS/src/frontend"
EGL=$(ls /usr/lib/x86_64-linux-gnu/libEGL.so.1 /usr/lib/libEGL.so.1 /usr/lib64/libEGL.so.1 2>/dev/null | head -1 || true)
g++ -O2 -shared -fPIC -std=gnu++17 -fvisibility=hidden -I"$N/inc" -I"$G" -o "$N/native3d.so" "$N/native3d.cpp" "$G/glad/glad.c" "$G/glad/glad_egl.c" "$EGL" -ldl
echo "built $N/native3d.so"
