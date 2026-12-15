#!/bin/bash
# Rush Adventure sweep: ssweep.sh IDX... (env RN frames, EV every, CH cheats, EXTRA env)  -> runs/ssg/s_IDX/
cd /home/claude/proj/src81/wide
RN=${RN:-3600}; EV=${EV:-100}; CH=${CH:-super,rings}
for i in "$@"; do
  o=/home/claude/proj/runs/ssg/s_$i; mkdir -p $o; cp /home/claude/proj/saves/a74621fa-sra.sav $o/t.sav
  PDV=; [ -n "$PD" ] && PDV="SR_PDUMP=$o/pd"; SR_SYNCLOG=1 SDL_VIDEODRIVER=dummy timeout 3000 env $EXTRA $PDV python3 wideplay.py ../sra.nds --exe ../melonDS/wideworker --save $o/t.sav --script sraw2.txt --jump-at 1150:$i:0 --cheats $CH --frames $RN --out $o --from 1400 --every $EV --mute > $o/log.txt 2>&1
  echo "s_$i $(grep -E 'SYNC' $o/log.txt | tail -1) $(grep -c Traceback $o/log.txt)t $(grep -o "scenes seen.*" $o/log.txt | cut -c1-150)"
done
