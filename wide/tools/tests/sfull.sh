#!/bin/bash
# SRA full audit per stage: check panels, timing, seams/pop-in, sync. sfull.sh IDX...
cd /home/claude/proj/src81/wide
RN=${RN:-5200}; EV=${EV:-60}
for i in "$@"; do
  o=/home/claude/proj/runs/ssg/${P:-f}_$i; mkdir -p $o; cp /home/claude/proj/saves/a74621fa-sra.sav $o/t.sav
  SR_LOGDIR=$o SR_HEAPLOG=1 SR_REALDUMP=1 SR_ANTISTUCK=1 SR_SYNCLOG=1 SR_TIMELOG=$o/time.log SR_SEAMLOG=$o/seam.txt SR_OBJMASKLOG=$o/om.bin SDL_VIDEODRIVER=dummy timeout 5400 python3 wideplay.py ../sra.nds --exe ../melonDS/wideworker --save $o/t.sav --script ../../runs/ssg/sraw3.txt --jump-at 1150:$i:0 --cheats super,rings,lives --frames $RN --out $o --from 1700 --every $EV --mute --check > $o/log.txt 2>&1
echo "${P:-f}_$i crash=$(cat $o/worker_*.log 2>/dev/null | grep -c "CRASH ") guard=$(grep -c MEMGUARD $o/worker_+0.log) minbig=$(grep HEAP $o/worker_+0.log | tail -1 | grep -o "min big [0-9]*") $(grep -E 'SYNC' $o/log.txt | tail -1) $(grep -c Traceback $o/log.txt)t $(grep -o "fidelity.*" $o/log.txt | head -1 | cut -c1-60) | $(grep -o "scenes seen.*" $o/log.txt | cut -c1-120)"
done
