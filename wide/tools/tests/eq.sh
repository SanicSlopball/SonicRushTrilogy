#!/bin/bash
# eq.sh OUTDIR : renders the reference scenes into OUTDIR/<scene>/
O=$1; cd /root/work/wide; U=/root/.claude/uploads/c87c663c-afdd-5a7a-82e1-3d748125711c; S=/tmp/claude-0/-home-claude/c87c663c-afdd-5a7a-82e1-3d748125711c/scratchpad
run() { rm -rf $O/$1; timeout 900 python3 wideplay.py ../sr.nds --exe ../melonDS/wideworker "${@:2}" --out $O/$1 --mute 2>&1 | grep "frames in"; }
run z11 --script backforth.txt --stage z11 --frames 1500 --from 800 --every 7
cp $U/a0e3c56d-quick.mst states/quick.mst; run z61 --script $S/z6.txt --load-state-at 5 --frames 300 --from 10 --every 5
cp $U/c41b0c7b-quick.mst states/quick.mst; run z21 --script $S/idle.txt --load-state-at 5 --frames 120 --from 10 --every 5
cp $U/05f032fa-quick.mst states/quick.mst; run al --script $S/al.txt --load-state-at 5 --frames 300 --from 10 --every 5
cp $U/4f44a51d-quick.mst states/quick.mst; run vn --script $S/vn.txt --load-state-at 5 --frames 300 --from 10 --every 5
run z13 --script script2.txt --stage z13 --frames 1400 --from 800 --every 9
