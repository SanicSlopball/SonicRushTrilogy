#!/bin/bash
S=/tmp/claude-0/-home-claude/c87c663c-afdd-5a7a-82e1-3d748125711c/scratchpad; cd /root/work/wide
for i in ${STAGES:-0 1 4 5 7 8 11 12 14 15 17 18 21 22 26 9 19}; do
  rm -rf $S/bg_$i; cp ../roms/sra.sav $S/t4.sav
  SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3600 python3 wideplay.py ../roms/sra.nds --exe ../melonDS/wideworker --save $S/t4.sav --script $S/sraw2.txt --jump-at 1150:$i:0 --frames 4700 --out $S/bg_$i --from 2500 --every 220 --check --mute 2>&1 | grep -E "fidelity|check" | tail -2 | sed "s/^/$i /"
done
