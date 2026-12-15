#!/bin/sh
# usage: sh run_passes.sh path/to/headless path/to/sr.nds path/to/script2.txt outdir [from=1500] [to=1800]
H=$1; ROM=$2; SCR=$3; OUT=$4; FROM=${5:-1500}; TO=${6:-1800}
mkdir -p "$OUT"
for P in full:0xFFFFFFFF d3:0xFFFFE1FF obj:0xFFFFF0FF; do
  n=${P%%:*}; m=${P##*:}
  SR_TRACE_DIR="$OUT" SR_DUMP="$OUT/$n.bin" SR_DUMP_FROM=$FROM SR_TRACE_DISPAND_A=$m SR_TRACE_DISPAND_B=$m "$H" "$ROM" "$TO" "$SCR"
done
