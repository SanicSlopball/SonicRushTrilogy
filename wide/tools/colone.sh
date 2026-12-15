#!/bin/bash
# colone.sh STAGE OUTDIR [FRAMES] : Sonic Colors audit run (Addendum 90): level select to stage index STAGE, run right + jump, --check every 150,
# seam / pop-in / desync logs (audsum.py OUTDIR). Extra env from the caller (e.g. SR_TRACE_REGADD for hook experiments).
i=$1; O=$2; N=${3:-2400}; W=${WDIR:-/home/claude/proj/src81/wide}
cd $W; rm -rf $O; mkdir -p $O
SR_SEAMLOG=$O/seam.txt SR_OBJMASKLOG=$O/om.bin SR_SYNCLOG=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy timeout 3600 python3 wideplay.py ../scol.nds --exe ../melonDS/wideworker --no-save --script /home/claude/proj/runs/col2/run.txt --jump-at 5:$i --frames $N --out $O --from 150 --every 150 --check --mute > $O/log.txt 2>&1
grep -E "fidelity|scenes|SYNC" $O/log.txt | tail -3 | sed "s/^/$i /"
