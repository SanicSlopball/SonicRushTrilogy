#!/bin/bash
# Colors tutorials (21-27) / missions (28-45) / extra stages (46-63): cmis.sh IDX...  (env RN, EV, EXTRA)
cd /home/claude/proj/src81/wide
RN=${RN:-1500}; EV=${EV:-100}
for i in "$@"; do
  o=/home/claude/proj/runs/cbw/m_$i; mkdir -p $o; cp /home/claude/proj/saves/084b44b4-scol.sav $o/t.sav
  SR_SYNCLOG=1 SDL_VIDEODRIVER=dummy timeout 3000 env $EXTRA python3 wideplay.py ../scol.nds --exe ../melonDS/wideworker --save $o/t.sav --script ../../runs/csg/csg.txt --jump-at 5:$i --cheats rings --frames $RN --out $o --from 300 --every $EV --mute > $o/log.txt 2>&1
  python3 /home/claude/proj/runs/sheet.py $o 'f*.png' 4 0.35 > /dev/null 2>&1
  echo "m_$i $(grep -E 'SYNC' $o/log.txt | tail -1) $(grep -c Traceback $o/log.txt)t $(grep -o "scenes seen.*" $o/log.txt | cut -c1-150)"
done
