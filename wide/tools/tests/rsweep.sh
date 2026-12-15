#!/bin/bash
# Rush 1 sweep: rsweep.sh IDX... (level select 0-23; bosses 2,5,...,23)  env RN frames, EV every, CH cheats
cd /home/claude/proj/src81/wide
RN=${RN:-2600}; EV=${EV:-100}; CH=${CH:-super,rings}
for i in "$@"; do
  o=/home/claude/proj/runs/rsg/r_$i; mkdir -p $o
  SR_LOGDIR=$o SR_SYNCLOG=1 SR_TIMELOG=$o/time.log SDL_VIDEODRIVER=dummy timeout 3000 env $EXTRA python3 wideplay.py ../sr.nds --exe ../melonDS/wideworker --no-save --script ../../runs/rsg/rs.txt --jump-at 30:$i --cheats $CH --frames $RN --out $o --from 1200 --every $EV --mute > $o/log.txt 2>&1
  python3 /home/claude/proj/runs/sheet.py $o 'f*.png' 4 0.35 > /dev/null 2>&1
  echo "r_$i crash=$(cat $o/worker_*.log 2>/dev/null | grep -c "CRASH ") $(grep -E 'SYNC' $o/log.txt | tail -1) $(grep -c Traceback $o/log.txt)t $(grep -o "scenes seen.*" $o/log.txt | cut -c1-150)"
done
