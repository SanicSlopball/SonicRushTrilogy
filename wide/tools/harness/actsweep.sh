#!/bin/bash
cd /home/claude/runs
for z in 1 2 3 4 5 6 7; do for a in 0 1; do for c in 0 1; do idx=$(( (z-1)*3+a ))
 ( SR_TALLYLOG=1 SR_ANTISTUCK=1 SCRIPT=rjump.txt TMO=3000 ./run.sh user/sr.nds user/sr.sav asw_${idx}_$c 100:$idx:$c 1400 700 --cheats rings,lives >/dev/null 2>&1 ) &
 while [ $(jobs -r | wc -l) -ge 3 ]; do sleep 2; done
done; done; done; wait; echo done
