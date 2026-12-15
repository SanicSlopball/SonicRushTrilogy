#!/bin/bash
# rec.sh NAME GAME FROM COUNT FRAMES ARGS... : record compose inputs (SR_PASSREC) at 2x for the replay benchmark
n=$1; g=$2; fr=$3; cnt=$4; tot=$5; shift 5
cd /home/claude/proj/src81/wide; o=/home/claude/proj/runs/rec/$n; rm -rf $o; mkdir -p $o
[ -f /home/claude/proj/src81/saves/$g.sav ] && cp /home/claude/proj/src81/saves/$g.sav $o/t.sav
SR_LOGDIR=$o SR_PASSREC=$o/rec.pkl:$fr:$cnt SR_NATIVE_SCALE=${SC:-2} SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3000 python3 wideplay.py ../$g.nds --exe ../melonDS/wideworker "$@" --frames $tot --out $o --from $fr --every ${EV:-20} --mute > $o/log.txt 2>&1
echo "$n $(grep -o 'scenes seen.*' $o/log.txt) $(ls -la $o/rec.pkl 2>&1 | awk '{print $5}')"
