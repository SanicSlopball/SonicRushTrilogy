"""Offline compose benchmark (Addendum 117). Usage: python3 replay.py WIDEDIR rec.pkl [REPS] [--prof] [--out out.npy] [--skip N]
Replays recorded compose inputs (SR_PASSREC) through Compositor.compose with no workers; GL rasterisation/readback are stubbed
(texture uploads still run) unless SR_GPU=0 (CPU painter, bit-exact reference)."""
import sys, os, time, pickle, importlib
wd = os.path.abspath(sys.argv[1]); rec = pickle.load(open(sys.argv[2], 'rb')); reps = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 3
prof = '--prof' in sys.argv; out = sys.argv[sys.argv.index('--out') + 1] if '--out' in sys.argv else None
skip = int(sys.argv[sys.argv.index('--skip') + 1]) if '--skip' in sys.argv else 10
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy'); sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
if os.environ.get('SR_GPU', '1') != '0' and not os.environ.get('NOSTUB'):
    import moderngl
    moderngl.VertexArray.render = lambda self, *a, **k: None
    _rd = moderngl.Framebuffer.read
    def _read(self, viewport=None, components=3, attachment=0, alignment=1, dtype='f1', **k):
        w, h = self.size; return bytes(w * h * components)
    moderngl.Framebuffer.read = _read
wp = importlib.import_module('wideplay')
if os.environ.get('SWI'): sys.setswitchinterval(float(os.environ['SWI']))
def make():
    a_w = rec['width']; rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
    comp = wp.Compositor(rom, a_w); comp.want_masks = False; G = rom.d[12:15].decode('ascii', 'ignore'); wp.GAME = G
    if hasattr(wp, 'game_globals'): wp.game_globals()
    else:
        if G == 'BXS':
            hz_ = np.zeros((192, 256), bool); hz_[:26, :] = True; hz_[150:, :96] = True; wp.HUD_ZONES[:] = hz_; wp.XK = 340.0 / 256.0
            wp.LEVELS = list(range(len(wp.COL_STAGES))); wp.STAGE_RE = r'z[0-9f][0-9t]?|m[0-9][0-9]|rz[0-9][0-9]' + ('|zt[0-9]' if os.environ.get('SR_COL_TUTWIDE') else '')
        if G == 'A3Y': wp.LEVELS = list(range(len(wp.SRA_STAGES)))
    comp.camera = 'sonic'; comp.vlag = 2 if G == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if G == 'BXS' else '1'))
    return comp
def run(comp, collect=None):
    ts = []
    for i, r in enumerate(rec['recs']):
        comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
        comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
        t = time.perf_counter(); img, ing = comp.compose(r['passes']); ts.append(time.perf_counter() - t)
        if collect is not None: collect.append(np.asarray(img).copy())
        if os.environ.get('RP_SCENE'): print(i, comp.last, np.asarray(img).shape, file=sys.stderr)
    return np.array(ts)
src = open(os.path.join(wd, 'wideplay.py')).read()
# reproduce main()'s globals that compose reads
if os.environ.get('SR_GPU', '1') != '0': wp.GPU_WANT = True
else: wp.GPU_WANT = False
best = None
for k in range(reps):
    comp = make(); col = [] if (out and k == 0) else None
    if prof and k == reps - 1:
        import cProfile, pstats; pr = cProfile.Profile(); pr.enable(); ts = run(comp); pr.disable()
        pstats.Stats(pr).sort_stats('tottime').print_stats(35)
    else: ts = run(comp, col)
    if col is not None: pickle.dump(col, open(out, 'wb'), protocol=4)
    best = ts if best is None else np.minimum(best, ts)
    print('rep %d mean %.2f ms (frames %d..)' % (k, ts[skip:].mean() * 1000, skip), file=sys.stderr)
print('BEST per-frame-min mean %.2f ms  p90 %.2f' % (best[skip:].mean() * 1000, np.percentile(best[skip:], 90) * 1000))
