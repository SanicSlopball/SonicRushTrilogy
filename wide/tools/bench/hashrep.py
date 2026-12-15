"""hashrep.py WIDEDIR rec.pkl OUT.json [N]: replay recorded compose inputs with the real GL (llvmpipe) and write per-frame md5 of the
1x picture and the full-resolution frame (SR_OUT_HIRES=1 forces a synchronous readback). For before/after identity checks."""
import sys, os, pickle, importlib, hashlib, json, time
wd = os.path.abspath(sys.argv[1]); rec = pickle.load(open(sys.argv[2], 'rb')); out = os.path.abspath(sys.argv[3]); N = int(sys.argv[4]) if len(sys.argv) > 4 else 10**9
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy'); os.environ['SR_OUT_HIRES'] = '1'; sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
wp = importlib.import_module('wideplay'); wp.GPU_WANT = os.environ.get('SR_GPU', '1') != '0'
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; G = rom.d[12:15].decode('ascii', 'ignore'); wp.GAME = G; wp.game_globals()
comp.camera = 'sonic'; comp.vlag = 2 if G == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if G == 'BXS' else '1'))
res = []; ts = []
for i, r in enumerate(rec['recs'][:N]):
    comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
    comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
    t = time.perf_counter(); img, ing = comp.compose(r['passes']); ts.append(time.perf_counter() - t)
    hi = getattr(comp, 'hires', None)
    hh = hashlib.md5(np.ascontiguousarray(np.asarray(hi)).tobytes()).hexdigest() if isinstance(hi, np.ndarray) else str(type(hi).__name__)
    res.append([r['f'], comp.last, hashlib.md5(np.ascontiguousarray(np.asarray(img)).tobytes()).hexdigest(), hh])
json.dump(res, open(out, 'w')); print('frames', len(res), 'mean ms %.1f' % (1000 * sum(ts[3:]) / max(1, len(ts) - 3)), file=sys.stderr)
