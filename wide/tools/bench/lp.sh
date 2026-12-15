#!/bin/bash
# lp.sh NAME [FNS]: line profile of the working tree on runs/rec/NAME (1 rep), top lines
cd /home/claude/proj/src81/wide
LP_FN=${2:-compose_view,hud_both,solo_no_hud,place_view_sparse,_compose,compose} LP_OUT=/home/claude/proj/runs/lp_$1.txt SR_NATIVE_SCALE=4 NOSTUB=1 timeout 3000 python3 tools/lprof.py . /home/claude/proj/runs/rec/$1/rec.pkl 1 > /dev/null 2>&1
python3 - "$1" <<'P'
import re, sys
L=open('/home/claude/proj/runs/lp_%s.txt' % sys.argv[1]).read().split('Function: ')
skip=('N3MOD_.render(', 'N3MOD_.hires', 'N3MOD_.fetch', 'paint_(d3v)', 'gp.under()', 'screen_hires(')
allr=[]
for blk in L[1:]:
    name=blk.split('\n')[0].split(' at ')[0]
    for l in blk.splitlines():
        m=re.match(r'\s*(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(.*)',l)
        if m: allr.append((float(m.group(3)),name,int(m.group(1)),int(m.group(2)),m.group(6)[:140]))
gl=[r for r in allr if any(k in r[4] for k in skip)]
print('GL lines ms', round(sum(r[0] for r in gl)))
for nm in sorted(set(r[1] for r in allr)): print('fn', nm, round(sum(r[0] for r in allr if r[1]==nm)))
allr=[r for r in allr if not any(k in r[4] for k in skip) and 'f_h = _PP.submit' not in r[4] and 'r_ = self._compose' not in r[4] and 'compose_view(' not in r[4]]
allr.sort(reverse=True)
for r in allr[:40]: print('%7.1f %-22s %5d %5d %s' % (r[0], r[1][-22:], r[2], r[3], r[4]))
P
