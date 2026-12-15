#!/usr/bin/env bash
# Start Sonic Rush widescreen. Any options are passed through, e.g.:  bash play.sh --aspect 21:9
WIDE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(dirname "$WIDE")"
[ -x "$WORK/melonDS/wideworker" ] || { echo "Not built yet: run  bash \"$WIDE/install.sh\"  first."; exit 1; }
cd "$WIDE" && exec "$WORK/.venv/bin/python" wideplay.py "$WORK/sr.nds" --exe "$WORK/melonDS/wideworker" "$@"
