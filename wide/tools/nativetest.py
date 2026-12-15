"""nativetest.py - full-resolution frames from a SR_PASSREC recording (Addendum 135).
Usage: SR_NATIVE_SCALE=4 python3 tools/nativetest.py WIDEDIR rec.pkl OUTDIR [frames to save...]
Replays the recording through Compositor.compose with the native 3D on (SR_WIDE3D) at SR_NATIVE_SCALE, saves n_<f>.png (full-resolution
frame) and w_<f>.png (the 1x frame, the old picture with stitched 3D is not produced here) and prints compose time."""
import sys, os, pickle, importlib, time
wd = os.path.abspath(sys.argv[1]); recp = sys.argv[2]; out = os.path.abspath(sys.argv[3]); want = set(int(x) for x in sys.argv[4:])
os.makedirs(out, exist_ok=True)
os.environ.setdefault('SR_WIDE3D', '1'); os.environ.setdefault('SR_NATIVE_SCALE', '4'); os.environ['SDL_VIDEODRIVER'] = 'dummy'
sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
from PIL import Image
rec = pickle.load(open(recp, 'rb'))
wp = importlib.import_module('wideplay')
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; wp.GAME = rom.d[12:15].decode('ascii', 'ignore')
if hasattr(wp, 'game_globals'): wp.game_globals()
comp.camera = 'sonic'; comp.vlag = 2 if wp.GAME == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = 0 if wp.GAME == 'BXS' else 1
ts = []; nh = 0
for r in rec['recs']:
    comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
    comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
    t = time.perf_counter(); img, _ = comp.compose(r['passes']); ts.append(time.perf_counter() - t)
    hi = getattr(comp, 'hires', None); nh += hi is not None
    if r['f'] in want:
        Image.fromarray(np.asarray(img).astype(np.uint8)).save(os.path.join(out, 'w_%05d.png' % r['f']))
        if hi is not None: Image.fromarray(wp.N3MOD_.to_rgb(hi)).save(os.path.join(out, 'n_%05d.png' % r['f']))
        print('saved', r['f'], None if hi is None else hi.shape, flush=True)
ts = np.array(ts); print('frames %d, hi-res %d, compose mean %.1f ms (frames 5..)' % (len(ts), nh, ts[5:].mean() * 1000))
if wp._SECT.get('on') and wp._SECT['n']:
    print('SECTIONS ms/frame:', ' '.join('%s=%.2f' % (k, v / wp._SECT['n'] * 1000) for k, v in sorted(wp._SECT['acc'].items(), key=lambda kv: -kv[1])))
