"""cpubench.py WIDEDIR rec.pkl [REPS]: compose time per frame minus the time inside GL rasterisation / readback calls (native3d render /
fetch / hires*, moderngl render / read*) = the CPU-side cost (numpy, Python, texture upload copies). Best (min) per frame over REPS."""
import sys, os, pickle, importlib, time
wd = os.path.abspath(sys.argv[1]); rec = pickle.load(open(sys.argv[2], 'rb')); reps = int(sys.argv[3]) if len(sys.argv) > 3 else 3
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy'); sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
G_ = [0.0]
def wrap(obj, name):
    f = getattr(obj, name)
    def w(*a, **k):
        t = time.perf_counter()
        try: return f(*a, **k)
        finally: G_[0] += time.perf_counter() - t
    setattr(obj, name, w)
import moderngl
for n in ('render',): wrap(moderngl.VertexArray, n)
for n in ('read', 'read_into'): wrap(moderngl.Framebuffer, n)
wp = importlib.import_module('wideplay'); wp.GPU_WANT = True
import native3d
for n in ('render', 'fetch', 'hires', 'hires_async'): wrap(native3d, n)
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
best = None
for k in range(reps):
    comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; G = rom.d[12:15].decode('ascii', 'ignore'); wp.GAME = G; wp.game_globals()
    comp.camera = 'sonic'; comp.vlag = 2 if G == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if G == 'BXS' else '1'))
    ts = []
    for i, r in enumerate(rec['recs']):
        comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
        comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
        G_[0] = 0.0; t = time.perf_counter(); comp.compose(r['passes']); ts.append(time.perf_counter() - t - G_[0])
    ts = np.array(ts); best = ts if best is None else np.minimum(best, ts)
print('%s CPU ms/frame: mean %.2f  p90 %.2f  max %.2f' % (os.path.basename(os.path.dirname(sys.argv[2])), best[5:].mean() * 1000, np.percentile(best[5:], 90) * 1000, best[5:].max() * 1000))
