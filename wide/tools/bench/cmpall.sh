#!/bin/bash
# cmpall.sh [names...]: per recording, m164 baseline hashes (cached) vs the working tree; prints identical counts
cd /home/claude/proj
for n in ${@:-r1 sra col}; do
  [ -f runs/rec/${n}_base.json ] || SR_NATIVE_SCALE=4 timeout 3000 python3 tools/hashrep.py /home/claude/proj/wide164 runs/rec/$n/rec.pkl runs/rec/${n}_base.json 2>/dev/null
  SR_NATIVE_SCALE=4 timeout 3000 python3 tools/hashrep.py /home/claude/proj/src81/wide runs/rec/$n/rec.pkl runs/rec/${n}_new.json 2> runs/rec/${n}_new.err
  python3 -c "
import json; a=json.load(open('runs/rec/${n}_base.json')); b=json.load(open('runs/rec/${n}_new.json'))
d=[x[0] for x,y in zip(a,b) if x[2]!=y[2] or x[3]!=y[3]]
print('$n', len(a), len(b), 'img same', sum(x[2]==y[2] for x,y in zip(a,b)), 'hires same', sum(x[3]==y[3] for x,y in zip(a,b)), 'kinds', sorted(set(x[3][:6] if len(x[3])<12 else 'arr' for x in b)), 'diff frames', d[:8])"
  grep -i "traceback\|error" runs/rec/${n}_new.err | head -3
done
