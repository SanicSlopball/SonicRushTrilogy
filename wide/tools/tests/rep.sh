#!/bin/bash
# rep.sh NAME IDX FRAMES [ENV...]: SRA repro run (no check), crash report
n=$1; i=$2; fr=$3; shift 3
cd /home/claude/proj/src81/wide
o=/home/claude/proj/runs/ssg/rp_$n; mkdir -p $o; cp /home/claude/proj/saves/a74621fa-sra.sav $o/t.sav
env SR_LOGDIR=$o SR_ANTISTUCK=1 SR_SYNCLOG=1 "$@" SDL_VIDEODRIVER=dummy timeout 5400 python3 wideplay.py ../sra.nds --exe ../melonDS/wideworker --save $o/t.sav --script ../../runs/ssg/sraw3.txt --jump-at 1150:$i:0 --cheats ${CH:-super,rings,lives} --frames $fr --out $o --from 99999 --every 60 --mute > $o/log.txt 2>&1
echo "rp_$n $* crash: $(grep -h CRASH $o/worker_*.log | sort | uniq -c | tr '\n' ' ') $(grep SYNC $o/log.txt)"
