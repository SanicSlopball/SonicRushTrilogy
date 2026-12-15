#!/bin/bash
# Colors crash hunt: chunt.sh IDX SEEDS... (env EXTRA, RN)  random play from stage start, crash detector in worker logs
cd /home/claude/proj/src81/wide
RN=${RN:-2200}; i=$1; shift
for s in "$@"; do
  o=/home/claude/proj/runs/cbw/h_${i}_$s${TAGX}; mkdir -p $o; cp /home/claude/proj/saves/user_scol_from_state.sav $o/t.sav
  python3 -c "
import random
random.seed($s); L=['0 ']; f=300+random.randint(0,60)
while f<$RN:
    d=random.choice(['r','r','r','rA','ry','rB','l','lA','rD','','A','rAB']); L.append('%d %s'%(f,d)); f+=random.randint(4,40)
open('$o/s.txt','w').write('\n'.join(L)+'\n')"
  SR_LOGDIR=$o SR_SYNCLOG=1 SDL_VIDEODRIVER=dummy timeout 1800 env $EXTRA python3 wideplay.py ../scol.nds --exe ../melonDS/wideworker --save $o/t.sav --script $o/s.txt --jump-at 5:$i --cheats ${CH:-rings} --frames $RN --out $o --from 600 --every 400 --mute > $o/log.txt 2>&1

  echo "h_${i}_$s rc=$? crash=$(cat $o/worker_*.log | grep -c CRASH) $(grep SYNC $o/log.txt) $(grep -c Traceback $o/log.txt)t $(grep -o 'scenes seen.*' $o/log.txt | cut -c1-90)"
done
