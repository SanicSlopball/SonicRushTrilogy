# audsum.py RUNDIR : per-stage sprite integrity summary (seams, pop-in by band, desync)
import sys, os, numpy as np, subprocess
d = sys.argv[1]; st = os.path.basename(d)
a = np.loadtxt(f'{d}/seam.txt', dtype=int, ndmin=2) if os.path.exists(f'{d}/seam.txt') else np.zeros((0, 6), int)
fr = {}
if os.path.exists(f'{d}/om.bin.frames'):
    for k, l in enumerate(open(f'{d}/om.bin.frames')): fr[k] = int(l.split()[0])
pop = subprocess.run(['python3', '/home/claude/proj/src81/wide/tools/popin.py', f'{d}/om.bin'], capture_output=True, text=True, env=dict(os.environ, POPN='0')).stdout.splitlines()
bands = ' | '.join(l.strip() for l in pop[1:4])
log = open(f'{d}/log.txt').read(); ds = log.count('DESYNC')
seam_bad = int((a[:, 5] >= 10).sum()) if len(a) else 0
print(f'{st:8s} seam px {int(a[:, 5].sum()) if len(a) else 0:6d} (samples>=10px {seam_bad:4d}) | {bands} | desync {ds}')
