"""gcbench.py WIDEDIR rec.pkl: garbage-collector pauses during replayed compose (gen, ms), 3 passes."""
import sys, os, pickle, importlib, time, gc
wd = os.path.abspath(sys.argv[1]); rec = pickle.load(open(sys.argv[2], 'rb'))
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy'); sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
wp = importlib.import_module('wideplay'); wp.GPU_WANT = True
P = []; T0 = [0]
def cb(phase, info):
    if phase == 'start': T0[0] = time.perf_counter()
    else: P.append((info['generation'], (time.perf_counter() - T0[0]) * 1000))
gc.callbacks.append(cb)
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
for k in range(3):
    comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; G = rom.d[12:15].decode('ascii', 'ignore'); wp.GAME = G; wp.game_globals()
    comp.camera = 'sonic'; comp.vlag = 2 if G == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if G == 'BXS' else '1'))
    for r in rec['recs']:
        comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
        comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']; comp.compose(r['passes'])
print('objects tracked', len(gc.get_objects()), 'collections', len(P))
for g in (0, 1, 2):
    v = [ms for gg, ms in P if gg == g]
    if v: print('gen', g, 'n', len(v), 'mean %.3f ms max %.3f ms' % (np.mean(v), max(v)))
