"""Phase 2: whole-frame comparison, single-emulator run (--out frames) vs six-worker reference frames; best frame alignment.
usage: python3 tools/p2/solocmp.py REFDIR(w_NNNNN.png) SOLODIR(fNNNNN.png) FIRST_SOLO_FRAME"""
import sys, glob, os, numpy as np
from PIL import Image
ref = sorted(glob.glob(os.path.join(sys.argv[1], 'w_*.png'))); solo = sys.argv[2]; f0 = int(sys.argv[3])
S = {int(os.path.basename(p)[1:6]) + f0: np.asarray(Image.open(p).convert('RGB')).astype(np.int16) for p in sorted(glob.glob(os.path.join(solo, 'f*.png')))}
tot = {}
for p in ref:
    g = int(os.path.basename(p)[2:7]); a = np.asarray(Image.open(p).convert('RGB')).astype(np.int16)
    for off in range(-3, 4):
        b = S.get(g + off)
        if b is None or b.shape != a.shape: continue
        tot.setdefault(off, []).append(float((np.abs(a - b).max(-1) > 24).mean()))
for off, v in sorted(tot.items()): print('offset %+d: mean differing pixels %.4f over %d frames (min %.4f max %.4f)' % (off, np.mean(v), len(v), min(v), max(v)))
