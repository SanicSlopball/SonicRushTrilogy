#!/bin/bash
# gate.sh: regression gate before every build (m219). Sprite anchoring metric in all three games + the Colors HUD pip state.
# Expected (m215/m219): Rush 1 ~7 / 23, Colors ~10 / 2, Rush Adventure ~4 / 1 (x / y bounces). Anything in the hundreds = regression.
cd /home/claude/runs; J=/tmp/claude-0/-home-claude/3b5d7391-3ca1-5f02-af36-84e7e885a7e6/scratchpad/jit6.py; [ -f "$J" ] || J=$(dirname $0)/jit6.py
(SR_ENTLOG=$PWD/gate_r1.pkl SR_ANTISTUCK=1 SCRIPT=goright.txt ./run.sh user/sr.nds user/sr.sav gate_r1 100:0 1200 1200 --cheats rings,lives >/dev/null 2>&1) &
(SR_ENTLOG=$PWD/gate_col.pkl SR_ANTISTUCK=1 SCRIPT=goright.txt ./run.sh user/scol_clean.nds user/scol.sav gate_col 100:0 1200 1200 --cheats rings,lives >/dev/null 2>&1) &
wait
(SR_ENTLOG=$PWD/gate_sra.pkl SR_STATE_DIR=$PWD/st_sra SR_ANTISTUCK=1 SCRIPT=goright.txt ./run.sh user/sra.nds user/sra.sav gate_sra - 900 900 --load-state-at 30 --cheats rings,lives >/dev/null 2>&1) & wait
for f in gate_r1 gate_col gate_sra; do python3 $J $f.pkl; done
