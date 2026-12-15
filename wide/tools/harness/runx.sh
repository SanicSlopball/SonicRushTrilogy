#!/bin/bash
# runx.sh: like run.sh but in a real X window (Xvfb) so the direct GL presentation runs
ROM=$1; SAVE=$2; OUT=$3; JUMP=$4; N=$5; EV=$6; shift 6
W=${WDIR:-/home/claude/proj/src/wide}
rm -rf "$OUT"; mkdir -p "$OUT/logs"; cp "$SAVE" "$OUT/t.sav"
J=(); [ -n "$JUMP" ] && [ "$JUMP" != "-" ] && J=(--jump-at "$JUMP")
SDL_VIDEO_X11_FORCE_EGL=1 SR_WIN_SCRIPT=1 SDL_AUDIODRIVER=dummy SR_LOGDIR="$OUT/logs" timeout ${TMO:-3000} xvfb-run -a -s "-screen 0 1920x1080x24" python3 $W/wideplay.py "$ROM" --exe /home/claude/proj/src/melonDS/wideworker \
  --script "${SCRIPT:-/home/claude/runs/srafwd.txt}" --frames "$N" --out "$OUT" --from "${FROM:-0}" --every "$EV" --save "$OUT/t.sav" --mute "${J[@]}" "$@" > "$OUT/run.log" 2>&1
echo "exit $? $OUT"
