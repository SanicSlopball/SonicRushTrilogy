"""Phase 2: captured single-pass sprites (SR_P2_LOG) vs the six-worker compositor's sprite layer (SR_PASSREC recording of the same input).
usage: python3 tools/p2/p2cmp.py WIDEDIR gt.pkl p2.bin OUTDIR [frames to save...]"""
import sys, os, pickle, importlib
wd = os.path.abspath(sys.argv[1]); gt = sys.argv[2]; p2 = sys.argv[3]; out = os.path.abspath(sys.argv[4]); want = set(int(x) for x in sys.argv[5:])
os.makedirs(out, exist_ok=True); os.environ['SDL_VIDEODRIVER'] = 'dummy'; sys.path.insert(0, wd); sys.path.insert(0, os.path.join(wd, 'tools', 'p2')); os.chdir(wd)
import numpy as np
from collections import deque
from PIL import Image
import p2read
rec = pickle.load(open(gt, 'rb')); wp = importlib.import_module('wideplay')
rom = wp.v.Rom(rec['rom'] if os.path.isabs(rec['rom']) else os.path.join(wd, rec['rom']))
comp = wp.Compositor(rom, rec['width']); comp.want_masks = False; wp.GAME = rom.d[12:15].decode('ascii', 'ignore')
if hasattr(wp, 'game_globals'): wp.game_globals()
comp.camera = 'sonic'; comp.vlag = 1; comp.d3fix = True; comp.d3lag = 1
cap = p2read.read(p2); res = []
mgrs = sorted({int(m) for f in cap for m in cap[f][1]['mgr']}); print('OAM managers', [hex(m) for m in mgrs])
ENG = {}
for r in rec['recs']:
    comp.views = deque(r['views'], maxlen=getattr(comp.views, 'maxlen', None)) if isinstance(comp.views, deque) else type(comp.views)(r['views'])
    comp.vofs = r['vofs']; comp.lower = r['lower']; comp.cheats = r['cheats']; comp.cur_f = r['f']
    fo = os.path.join(out, 'gto_%05d.png' % r['f']); fm = os.path.join(out, 'gtm_%05d.png' % r['f'])
    os.environ['SR_OBJVDUMP'] = fo; os.environ['SR_D3DUMP'] = fm; comp.compose(r['passes'])
    if not os.path.exists(fo): continue
    gcol = np.asarray(Image.open(fo)); gm = np.asarray(Image.open(fm)); H, W = gcol.shape[:2]; gmask = gm[H:] > 0
    best = None
    for lag in range(-3, 4):                                       # worker frame of the same picture (display lag)
        c = cap.get(r['f'] + lag)
        if c is None or c[2] is None or not len(c[1]): continue
        best_e = None
        for amap in ([{mg: 'A' for mg in mgrs}] if len(mgrs) < 2 else [{mgrs[0]: 'A', mgrs[1]: 'B'}, {mgrs[0]: 'B', mgrs[1]: 'A'}]):
            rgb_, m_, pr_, st_ = p2read.draw(c[1], c[2], W, H, engine_of=lambda mg, a=amap: a.get(mg, 'A'))
            ok_ = (np.abs(rgb_.astype(int) - gcol.astype(int)).max(-1) <= 8)[m_ & gmask].sum()
            if best_e is None or ok_ > best_e[0]: best_e = (ok_, rgb_, m_, pr_, st_)
        _, rgb, m, pr, st = best_e
        inter = (m & gmask).sum(); uni = (m | gmask).sum(); iou = inter / max(1, uni)
        if best is None or iou > best[0]: best = (iou, lag, rgb, m, st)
    if best is None: continue
    iou, lag, rgb, m, st = best; both = m & gmask
    cok = (np.abs(rgb.astype(int) - gcol.astype(int)).max(-1) <= 8)[both].mean() if both.any() else 1.0
    print('f%d lag %+d  captured px %d  six-worker px %d  IoU %.3f  colour_ok %.3f  only_cap %d only_six %d  %s' % (r['f'], lag, m.sum(), gmask.sum(), iou, cok, (m & ~gmask).sum(), (gmask & ~m).sum(), st), flush=True)
    res.append((iou, cok))
    if r['f'] in want:
        dm = np.zeros(m.shape + (3,), np.uint8); dm[m & ~gmask] = (255, 0, 0); dm[gmask & ~m] = (0, 255, 0); dm[both] = (80, 80, 80)
        Image.fromarray(np.concatenate([gcol, rgb, dm], 0)).save(os.path.join(out, 'cmp_%05d.png' % r['f']))
if res: a = np.array(res); print('MEAN IoU %.3f colour_ok %.3f over %d frames' % (a[:, 0].mean(), a[:, 1].mean(), len(a)))
