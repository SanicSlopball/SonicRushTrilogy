#!/bin/sh
# usage: sweep.sh frames stage...   -> logs/<stage>.log, frames in fr_<stage>
ROM="rom/Sonic Rush (USA) (En,Ja,Fr,De,Es,It).nds"; N=$1; shift; mkdir -p logs
for st in "$@"; do
  rm -rf fr_$st
  SDL_VIDEODRIVER=dummy python3 wideplay.py "$ROM" --exe melonDS/wideworker --script s2.txt --frames $N --stage $st --out fr_$st --from 1500 --every 30 --check > logs/$st.log 2>&1
done
echo done > logs/DONE
