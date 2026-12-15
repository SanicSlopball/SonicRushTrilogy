#!/bin/bash
# bossall.sh: Rush 1 boss matrix with every cheat on (super,emeralds,rings,boost,lives,time,bosswide), Super activated; play (A) and skip (Start+A) scripts.
cd /home/claude/runs
CH=super,emeralds,rings,boost,lives,time,bosswide
for z in 1 2 3 4 5 6 7; do for c in 0 1; do for v in a s; do
  idx=$(( (z-1)*3+2 )); [ $v = a ] && SC=bossjump.txt || SC=bossskip.txt
  ( SR_A9PCLOG=500 SR_R1_BOSSKILL=1100 SCRIPT=$SC TMO=3000 ./run.sh user/sr.nds user/sr.sav bal_z${z}_c${c}_$v 100:$idx:$c 6000 250 --cheats $CH >/dev/null 2>&1 ) &
  while [ $(jobs -r | wc -l) -ge 3 ]; do sleep 2; done
done; done; done; wait; echo done
