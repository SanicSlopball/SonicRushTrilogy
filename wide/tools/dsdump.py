"""Real DS screens from a save state: python3 dsdump.py WIDEDIR EXE ROM STATEDIR FRAMES EVERY OUTDIR [script] -> OUTDIR/ds_NNNN.png (top|bottom)"""
import sys, os
wd, exe, rom, sd, n, ev, od = sys.argv[1:8]; n = int(n); ev = int(ev); scr = sys.argv[8] if len(sys.argv) > 8 else None
sys.path.insert(0, wd); os.environ['SR_STATE_DIR'] = sd; os.environ.setdefault('SR_CAPLINE', '1')
import numpy as np, workerlib as wl
from PIL import Image
os.makedirs(od, exist_ok=True)
w = wl.Worker(exe, rom, 0, full=True); s = wl.Script(scr) if scr else None
x2 = (64 if os.environ.get('X2', '0') == '1' else 0) | int(os.environ.get('CH', '0'))
for f in range(n):
    w.send(s.mask(f) if s else 0xFFF, s.touch() if s else 0, None, None, x2 | ((1 << 29) if f == 20 else 0)); r = w.recv()
    if f >= 21 and f % ev == 0:
        h = r['hdr']; Image.fromarray(np.concatenate([r['rgb'][0], r['rgb'][1]], 1)).save(os.path.join(od, 'ds_%04d.png' % f))
        print(f, 'pow %x' % (h[5] & 0xffff), 'tag', h[16], h[17], file=sys.stderr)
w.close()
