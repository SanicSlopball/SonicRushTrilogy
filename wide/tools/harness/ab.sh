#!/bin/bash
# ab.sh IDX FRAMES TAG ENV...  -> o_ab/<TAG>_<IDX>
IDX=$1; N=$2; TAG=$3; shift 3
env "$@" SR_SPRLOG=1 SR_ANTISTUCK=1 SR_SRA_JUMP=1 FROM=1100 /home/claude/runs/run.sh user/sra.nds user/sra.sav o_ab/${TAG}_$IDX 450:$IDX:0 $N 10 --cheats rings,lives
