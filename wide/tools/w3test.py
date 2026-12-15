"""w3test.py - native 3D vs stitched worker 3D on a SR_PASSREC recording (Addendum 135).
Usage: python3 tools/w3test.py WIDEDIR rec.pkl OUTDIR [frames...]
Replays the recorded frames through Compositor.compose with SR_W3CMP (the compose hook saves both 3D layers per frame), then reports
per frame: ds_px (stitched 3D pixels), nat_px (native), overlap (IoU of coverage), colour_ok (share of common pixels within 2/255 in
every channel and the same alpha), and writes side-by-side PNGs (stitched | native | difference) for the listed frames."""
import sys, os, pickle, importlib, glob
wd = os.path.abspath(sys.argv[1]); recp = sys.argv[2]; out = os.path.abspath(sys.argv[3]); want = set(int(x) for x in sys.argv[4:])
os.makedirs(out, exist_ok=True)
for f in glob.glob(os.path.join(out, '[fb]*.npz')): os.remove(f)
os.environ['SR_W3CMP'] = out; os.environ.setdefault('SR_WIDE3D', '1'); os.environ.setdefault('SR_NATIVE_CMPONLY', '1'); os.environ['SDL_VIDEODRIVER'] = 'dummy'
sys.path.insert(0, wd); os.chdir(wd)
import numpy as np
from collections import deque
rec = pickle.load(open(recp, 'rb'))
wp = importlib.import_module('wideplay')
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; wp.GAME = rom.d[12:15].decode('ascii', 'ignore')
if hasattr(wp, 'game_globals'): wp.game_globals()
comp.camera = 'sonic'; comp.vlag = 2 if wp.GAME == 'A3Y' else 1; comp.d3fix = True; comp.d3lag = 0 if wp.GAME == 'BXS' else 1
for r in rec['recs']:
    comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
    comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
    comp.compose(r['passes'])
from PIL import Image
def rgb(v): return np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], -1).astype(np.uint8)
tot = []
for p in sorted(glob.glob(os.path.join(out, 'f*.npz')) + glob.glob(os.path.join(out, 'b*.npz'))):
    z = np.load(p); ds, nat = z['ds'].astype(np.uint32), z['nat'].astype(np.uint32); f = int(os.path.basename(p)[1:6])
    a1 = ((ds >> 24) & 31) > 0; a2 = ((nat >> 24) & 31) > 0; both = a1 & a2; un = a1 | a2
    ov = both.sum() / max(1, un.sum())
    d = np.abs(rgb(ds).astype(int) - rgb(nat).astype(int)).max(-1); ok = (d[both] <= 2) & (((ds >> 24) & 31)[both] == ((nat >> 24) & 31)[both])
    co = ok.mean() if both.any() else 1.0
    print('f%d ds_px %d nat_px %d overlap %.3f colour_ok %.3f only_ds %d only_nat %d' % (f, a1.sum(), a2.sum(), ov, co, (a1 & ~a2).sum(), (a2 & ~a1).sum()))
    tot.append((ov, co))
    if f in want:
        dm = np.zeros(ds.shape + (3,), np.uint8); dm[a1 & ~a2] = (255, 0, 0); dm[a2 & ~a1] = (0, 255, 0); dm[both & (d > 2)] = (255, 255, 0); dm[both & (d <= 2)] = (60, 60, 60)
        Image.fromarray(np.concatenate([rgb(ds), rgb(nat), dm], 1)).save(os.path.join(out, 'cmp_%05d.png' % f))
if tot: t = np.array(tot); print('MEAN overlap %.3f colour_ok %.3f over %d frames' % (t[:, 0].mean(), t[:, 1].mean(), len(t)))
