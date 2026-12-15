#!/bin/bash
S=/tmp/claude-0/-home-claude/c87c663c-afdd-5a7a-82e1-3d748125711c/scratchpad; cd /root/work/wide
for i in ${STAGES:-0 1 4 5 7 8 11 12 14 15 17 18 21 22 26}; do
  rm -rf $S/s3_$i $S/om3_$i.bin; cp ../roms/sra.sav $S/t3.sav
  out=$(SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy SR_SYNCLOG=1 SR_SRATASK=1 SR_OBJMASKLOG=$S/om3_$i.bin timeout 3600 python3 wideplay.py ../roms/sra.nds --exe ../melonDS/wideworker --save $S/t3.sav --script $S/sraw2.txt --jump-at 1150:$i:0 --frames 5600 --out $S/s3_$i --from 2600 --every 250 --mute 2>&1)
  pop=$(python3 tools/popin.py $S/om3_$i.bin 2>/dev/null | sed -n 2,4p | awk '{printf "%s%s/%s ", substr($1,1,1), $4, $6}')
  sc=$(grep SCENE logs/worker_+0.log | tail -2 | tr '\n' ' ')
  echo "$i $(echo "$out" | grep SYNC | tail -1) pop[$pop] scenes[$sc] $(echo "$out" | grep -m1 DESYNC) $(echo "$out" | grep -c Traceback)tb"
done
