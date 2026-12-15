#!/bin/sh
# usage: sh run_passes3.sh hooktest sr.nds script2.txt outdir [from=1500] [to=1800]
# Draw-only camera hooks: sprites (0x0206B898, 0x0206B914 -> r3) and 3D (0x0233B340 -> r12). Game logic is unaffected, so
# independent deterministic runs at D=-256/0/+256 stay in sync (verified: 0 camera divergences in 1800 frames).
H=$1; ROM=$2; SCR=$3; OUT=$4; FROM=${5:-1500}; TO=${6:-1800}; mkdir -p "$OUT"
for D in -256 0 256; do
  case $D in -256) T=m256;; 0) T=p0;; 256) T=p256;; esac; V=$((D*256))
  HK="0x0206b898:3:$V,0x0206b914:3:$V,0x0233b340:12:$V"
  for P in full:0xFFFFFFFF d3:0xFFFFE1FF obj:0xFFFFF0FF; do
    n=${P%%:*}; m=${P##*:}
    [ "$n" = full ] && [ "$D" != 0 ] && continue
    SR_TRACE_DIR="$OUT" SR_CSV="$OUT/cam_${n}_$T.csv" SR_DUMP="$OUT/${n}_$T.bin" SR_DUMP_FROM=$FROM SR_TRACE_DISPAND_A=$m SR_TRACE_DISPAND_B=$m SR_TRACE_REGADD="$HK" "$H" "$ROM" "$TO" "$SCR" 2>&1 | tail -1
  done
done
