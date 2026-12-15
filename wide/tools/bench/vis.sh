#!/bin/bash
# vis.sh NAME IDX FROM EVERY FRAMES [env...]: Rush 1 level-select run with saved frames (1x + 2x hi-res)
n=$1; i=$2; fr=$3; ev=$4; tot=$5; shift 5
cd /home/claude/proj/src81/wide; o=/home/claude/proj/runs/$n; rm -rf $o; mkdir -p $o
env "$@" SR_OUT_HIRES=1 SR_NATIVE_SCALE=2 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3000 python3 wideplay.py ../sr.nds --exe ../melonDS/wideworker --no-save --script tools/tests/rs.txt --jump-at 30:$i --cheats rings --frames $tot --out $o --from $fr --every $ev --mute > $o/log.txt 2>&1
echo "$n $(grep -o 'scenes seen.*' $o/log.txt) $(grep -c Traceback $o/log.txt)t"
