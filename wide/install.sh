#!/usr/bin/env bash
# Sonic Rush widescreen: one-step install / update.
# Usage (from anywhere):  bash install.sh
# Expects this file inside work/wide/ and your ROM at work/sr.nds. Safe to re-run after every new build zip.
set -euo pipefail
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(dirname "$WIDE")"
MELON="$WORK/melonDS"
COMMIT=906e9ebb27da8c6a715cd7abab4abfe8a8d29427
say() { printf '\n== %s\n' "$*"; }

say "Checking ROM"
[ -f "$WORK/sr.nds" ] || { echo "Put your Sonic Rush ROM at $WORK/sr.nds and run again."; exit 1; }

say "System packages (asks for your password once)"
need=(build-essential git cmake ninja-build pkg-config python3-venv libzstd-dev libarchive-dev libslirp-dev libenet-dev)
missing=(); for p in "${need[@]}"; do dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p"); done
if [ ${#missing[@]} -gt 0 ]; then sudo apt-get update && sudo apt-get install -y "${missing[@]}"; else echo "all present"; fi

say "Emulator source (melonDS $COMMIT)"
[ -d "$MELON/.git" ] || git clone https://github.com/melonDS-emu/melonDS "$MELON"
cd "$MELON"
git checkout -q . && git clean -fdq src
git fetch -q origin "$COMMIT" 2>/dev/null || true
git checkout -q "$COMMIT"
git apply "$WIDE/melonds_widescreen.patch"
echo "patched"

say "Building emulator core (first time: several minutes)"
[ -f build/build.ninja ] || cmake -S . -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DBUILD_QT_SDL=OFF -DENABLE_JIT=OFF -DENABLE_OGLRENDERER=OFF
ninja -C build core

say "Linking the worker"
g++ -O2 -DNDEBUG -DARCHITECTURE_x86_64=1 -DGDBSTUB_ENABLED -std=gnu++17 -fPIC -fwrapv -Wno-invalid-offsetof \
    -Isrc -Ibuild/src -Isrc/teakra/include \
    "$WIDE/wideworker.cpp" "$WIDE/platform_stubs.cpp" \
    -o wideworker build/src/libcore.a build/src/teakra/src/libteakra.a -lpthread
echo "built $MELON/wideworker"

say "Python environment"
[ -d "$WORK/.venv" ] || python3 -m venv "$WORK/.venv"
"$WORK/.venv/bin/pip" install -q --upgrade pip
"$WORK/.venv/bin/pip" install -q numpy pillow pygame-ce scipy
echo "ok"

say "Done. Start the game with:"
echo "  bash \"$WIDE/play.sh\""
echo "(extra options go on the end, e.g. bash play.sh --aspect 21:9   or   bash play.sh --pad-test)"
