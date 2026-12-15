#!/bin/bash
# run.sh ROM SAVE OUT JUMP FRAMES EVERY [extra wideplay args]   env: SCRIPT, FROM
ROM=$1; SAVE=$2; OUT=$3; JUMP=$4; N=$5; EV=$6; shift 6
W=${WDIR:-/home/claude/proj/src/wide}
rm -rf "$OUT"; mkdir -p "$OUT/logs"; cp "$SAVE" "$OUT/t.sav"
J=(); [ -n "$JUMP" ] && [ "$JUMP" != "-" ] && J=(--jump-at "$JUMP")
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy SR_LOGDIR="$OUT/logs" timeout ${TMO:-3000} python3 $W/wideplay.py "$ROM" --exe /home/claude/proj/src/melonDS/wideworker \
  --script "${SCRIPT:-/home/claude/runs/srafwd.txt}" --frames "$N" --out "$OUT" --from "${FROM:-0}" --every "$EV" --save "$OUT/t.sav" --mute "${J[@]}" "$@" > "$OUT/run.log" 2>&1
echo "exit $? $OUT"
