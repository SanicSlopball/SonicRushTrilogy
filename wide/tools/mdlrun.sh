#!/bin/bash
# mdlrun.sh NAME ROM ARGS... : check-mode run for the player-model check (modelchk.py)
n=$1; rom=$2; shift 2; O=/home/claude/proj/runs/mdl_$n; rm -rf $O; mkdir -p $O; cd /home/claude/proj/src81/wide
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3000 python3 wideplay.py ../$rom --exe ../melonDS/wideworker --check --mute --out $O "$@" > $O/log.txt 2>&1
echo "== $n"; python3 /home/claude/proj/modelchk.py $O 6 $( [[ $n == *blaze* ]] && echo --blaze ) | tail -8
