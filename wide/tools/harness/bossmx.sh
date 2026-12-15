#!/bin/bash
# bossmx.sh: Rush 1 boss finish matrix (m265). SR_R1_BOSSKILL: boss HP 1 + arena-sized player colliders; A every 40 frames (cut-scenes advance).
cd /home/claude/runs
run1() { z=$1; c=$2; s=$3; idx=$(( (z-1)*3+2 )); o=bmx_z${z}_c${c}_s${s}
  if [ $s = 1 ]; then SC=bossjump.txt; CH=lives,rings,super; else SC=bossjump_ns.txt; CH=lives,rings; fi
  SR_A9PCLOG=500 SR_R1_BOSSKILL=1100 SCRIPT=$SC TMO=3000 ./run.sh user/sr.nds user/sr.sav $o 100:$idx:$c 6500 250 --cheats $CH >/dev/null 2>&1; }
jobs_=()
for z in 1 2 3 4 5 6 7; do for c in 0 1; do for s in 1 0; do
  run1 $z $c $s & while [ $(jobs -r | wc -l) -ge 3 ]; do sleep 2; done
done; done; done; wait; echo done
