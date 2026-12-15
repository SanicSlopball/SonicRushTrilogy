"""repimg.py WIDEDIR rec.pkl OUTDIR [i0 i1 ...]: replay and save 1x (fNN.png) and hi-res (hNN.png) frames."""
import sys, os, pickle, importlib
wd = os.path.abspath(sys.argv[1]); rec = pickle.load(open(sys.argv[2], 'rb')); out = os.path.abspath(sys.argv[3]); want = set(int(x) for x in sys.argv[4:])
os.environ.setdefault('SDL_VIDEODRIVER', 'dummy'); os.environ['SR_OUT_HIRES'] = '1'; sys.path.insert(0, wd); os.chdir(wd); os.makedirs(out, exist_ok=True)
import numpy as np
from collections import deque
from PIL import Image
wp = importlib.import_module('wideplay'); wp.GPU_WANT = True
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; G = rom.d[12:15].decode('ascii', 'ignore'); wp.GAME = G; wp.game_globals()
comp.camera = 'sonic'; comp.vlag = 2 if G == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if G == 'BXS' else '1'))
for i, r in enumerate(rec['recs']):
    comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
    comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
    img, _ = comp.compose(r['passes'])
    if want and i not in want: continue
    Image.fromarray(np.asarray(img)).save('%s/f%02d.png' % (out, i)); hi = wp.N3MOD_.to_rgb(getattr(comp, 'hires', None))
    if hi is not None: Image.fromarray(np.ascontiguousarray(hi)).save('%s/h%02d.png' % (out, i))
