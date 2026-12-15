#!/bin/bash
# colovl.sh IDX...: Colors level-select jump with the user's save; overlay slots + crash check
cd /home/claude/proj/src81/wide
for i in "$@"; do o=/home/claude/proj/runs/cov_$i; mkdir -p $o; cp /home/claude/proj/saves/user_scol_from_state.sav $o/t.sav
  SR_LOGDIR=$o SR_SYNCLOG=1 SR_RAMDUMP=$o/ram.bin SR_RAMDUMP_AT=${AT:-650} SDL_VIDEODRIVER=dummy timeout 2000 python3 wideplay.py ../scol.nds --exe ../melonDS/wideworker --save $o/t.sav --script ../../runs/csg/csg3.txt --jump-at 5:$i --cheats rings --frames ${RN:-1200} --out $o --from 99999 --mute > $o/log.txt 2>&1
  echo "cov_$i $(grep -h 'level select\|CRASH ' $o/worker_+0.log | tr '\n' ' ') $(grep SYNC $o/log.txt) $(grep -o "scenes seen.*" $o/log.txt | cut -c13-70) slots $(python3 -c "
import struct
r=open('$o/ram.bin','rb').read(); rd=lambda a: struct.unpack_from('<i',r,a-0x02000000)[0]
print([rd(0x021207f0+0x28+12*k) for k in range(3)])" 2>&1)"
done
