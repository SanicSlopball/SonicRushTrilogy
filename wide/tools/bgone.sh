#!/bin/bash
# bgone.sh STAGE OUTDIR [extra env via caller]
i=$1; O=$2; W=/home/claude/proj/src81/wide; T=/home/claude/proj/tests/tests
cd $W; rm -rf $O; mkdir -p $O; cp /mnt/user-data/attachments/71b35c23-6dfe-57e0-b21a-54edea90a93c/15ce7a85-sra.sav $O/t.sav
SR_BDALOG=${BDALOG:-} SR_SEAMLOG=$O/seam.txt SR_OBJMASKLOG=$O/om.bin SR_SYNCLOG=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3600 python3 wideplay.py ../sra.nds --exe ../melonDS/wideworker --save $O/t.sav --script $T/sraw2.txt --jump-at 1150:$i:0 --frames 4700 --out $O --from 2500 --every 220 --check --mute > $O/log.txt 2>&1
grep -E "fidelity|check|scenes" $O/log.txt | tail -3 | sed "s/^/$i /"
