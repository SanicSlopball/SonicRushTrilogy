# allcheck.py RUNDIR... : one-pass audit summary per stage run (Addendum 121)
# crash / stall / desync / heaps / timing (all, first 300, last 300) / pop-in bands / aura leak / per-panel visual flags
# (colour bands = water lines, palettes, backdrop; objects = sprite / 3D mismatch away from the player; player box = 3D / aura).
# --sheets OUT: contact sheets of the worst panels per category (real | ours | mismatch).
import sys, os, re, glob, subprocess, numpy as np
from PIL import Image
from scipy import ndimage as nd

def tstats(d):
    p = os.path.join(d, 'time.log')
    if not os.path.exists(p): return ''
    t = np.loadtxt(p, dtype=str, ndmin=2); st = t[:, 3] == 'stage'
    if not st.any(): return 'no stage frames'
    tot = t[st, 1].astype(float); cm = t[st, 2].astype(float)
    f = lambda a: '%.1f/%.1f/%.0f' % (np.median(a), np.percentile(a, 95), a.max())
    return 'worker med/p95/max %s first300 %s last300 %s | compose %s' % (f(tot), f(tot[:300]), f(tot[-300:]), f(cm))

def gold(a): return (a[..., 0] > 170) & (a[..., 1] > 120) & (a[..., 2] < 110) & (a[..., 0] - a[..., 2] > 90)

def panels(d):
    global SUPF
    au_ = os.path.join(d, 'aura.txt'); SUPF = set(int(x.split()[0]) for x in open(au_) if x.strip()) if os.path.exists(au_) else None
    pos = {}
    if os.path.exists(os.path.join(d, 'pos.txt')):
        for l in open(os.path.join(d, 'pos.txt')):
            m = re.match(r'(\d+) f(\d+) realpos (-?\d+),(-?\d+) view \((-?\d+), (-?\d+)\) cam \(([-\d.]+), ([-\d.]+)\) sonic ([-\d.]+),([-\d.]+)', l)
            if m:
                k = int(m.group(1)); m2 = re.search(r'camx ([-\d.]+) camy ([-\d.]+),([-\d.]+) etop (\d)', l)
                if m2:   # per screen: player in that screen's coordinates (top / bottom camera)
                    cx, c0, c1, et = float(m2.group(1)), float(m2.group(2)), float(m2.group(3)), int(m2.group(4)); ct, cb = (c0, c1) if et == 0 else (c1, c0)
                    sx, sy = float(m.group(9)), float(m.group(10)); pos[k] = (int(m.group(2)), sx - cx, (sy - ct, sy - cb))
                else: pos[k] = (int(m.group(2)), float(m.group(9)) - float(m.group(7)), (float(m.group(10)) - float(m.group(8)), float(m.group(10)) - float(m.group(8)) - 192))
    out = []
    for f in sorted(glob.glob(os.path.join(d, 'd*.png'))):
        k = int(os.path.basename(f)[1:6]); a = np.asarray(Image.open(f).convert('RGB')).astype(np.int32)
        fr, px, py = pos.get(k, (k, None, None))
        res = {'f': f, 'frame': fr, 'band': 0, 'obj': 0, 'player': 0, 'leak': 0, 'bg': 0}
        sup_ = SUPF is None or fr in SUPF   # leak only counts while Super is on (aura log frames); else animated yellow gems etc. count
        for y0, scr in ((0, 0), (196, 1)):
            r = a[y0:y0 + 192, 0:256]; o = a[y0:y0 + 192, 256:512]; cov = o.sum(2) > 0
            if cov.mean() < 0.5: continue
            best = (1e9, 0, 0)                                                   # global alignment of our crop to the DS frame (+-12 px)
            for dy in range(-12, 13, 2):
                for dx in range(-12, 13, 2):
                    rs = np.roll(np.roll(r, dy, 0), dx, 1); e_ = (np.abs(rs - o).sum(2) * cov)[16:-16, 16:-16].mean()
                    if e_ < best[0]: best = (e_, dy, dx)
            if best[1] or best[2]:
                r = np.roll(np.roll(r, best[1], 0), best[2], 1); res['shift'] = (best[1], best[2])
            dif = np.abs(r - o).sum(2)
            tol = dif.copy()                                                   # shift-tolerant: best match within +-2 px (sub-pixel / squeeze offsets)
            rp = np.pad(r, ((2, 2), (2, 2), (0, 0)), mode='edge')
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    if dy or dx: tol = np.minimum(tol, np.abs(rp[2 + dy:194 + dy, 2 + dx:258 + dx] - o).sum(2))
            bad = (tol > 60) & cov
            rowd = np.where(cov.mean(1) > 0.5, (tol * cov).sum(1) / np.maximum(cov.sum(1), 1), 0)
            hot = rowd > 45; lab, n = nd.label(hot); band = max([int((lab == i).sum()) for i in range(1, n + 1)], default=0)
            res['band'] = max(res['band'], band if band >= 24 else 0)
            core = nd.binary_opening(bad, structure=np.ones((3, 3)))     # drop 1-2 px edge outlines (squeeze / sub-pixel)
            core[hot] = False
            pm = np.zeros_like(core)
            if px is not None:
                cy = py[scr]; yy, xx = np.ogrid[:192, :256]; pm = (yy - cy) ** 2 + (xx - px) ** 2 < 48 ** 2
            lab, n = nd.label(core)
            if n:
                sz = nd.sum(core, lab, range(1, n + 1)); ids = np.arange(1, n + 1)
                inp = nd.maximum(pm, lab, ids) > 0 if px is not None else np.zeros(n, bool)
                sl = nd.find_objects(lab); bba = np.array([(q[0].stop - q[0].start) * (q[1].stop - q[1].start) for q in sl]); bbh = np.array([max(q[0].stop - q[0].start, q[1].stop - q[1].start) for q in sl])
                compact = (bbh <= 64) & (sz >= 40) & (sz >= 0.4 * bba)            # sprite-sized solid shapes; large textured areas = background layer phase
                res['obj'] += int(sz[compact & ~inp].sum()); res['player'] += int(sz[inp].sum()); res['bg'] = res.get('bg', 0) + int(sz[(bbh > 64) & ~inp].sum())
            blue = (r[..., 2] > r[..., 0] + 30) & (r[..., 2] >= r[..., 1])
            g = gold(o) & blue & cov & ~pm if (px is not None and sup_) else np.zeros_like(cov)   # recoloured gold where the DS shows blue, away from the player
            res['leak'] += int(nd.binary_opening(g, structure=np.ones((2, 2))).sum())
        out.append(res)
    return out

def sheet(items, path, title):
    if not items: return
    ims = [Image.open(it['f']) for it in items]; w, h = ims[0].size; S = Image.new('RGB', (w, h * len(ims)))
    for i, im in enumerate(ims): S.paste(im, (0, h * i))
    S.save(path)

def main():
    args = [x for x in sys.argv[1:] if not x.startswith('--')]; sh = sys.argv[sys.argv.index('--sheets') + 1] if '--sheets' in sys.argv else None
    if sh: args = [x for x in args if x != sh]; os.makedirs(sh, exist_ok=True)
    for d in args:
        nm = os.path.basename(d.rstrip('/')); wl = ''.join(open(f).read() for f in glob.glob(os.path.join(d, 'worker_*.log')))
        crash = wl.count('CRASH '); guard = wl.count('MEMGUARD')
        tp = os.path.join(d, 'time.log'); f0 = 0
        if os.path.exists(tp):
            tt = np.loadtxt(tp, dtype=str, ndmin=2); stt = tt[tt[:, 3] == 'stage']; f0 = int(stt[0, 0]) if len(stt) else 10 ** 9
        stall = sum(1 for m_ in re.finditer(r'STALL f(\d+)', wl) if int(m_.group(1)) - 300 > f0)   # sprites frozen 300 frames inside the stage
        lg = open(os.path.join(d, 'log.txt')).read() if os.path.exists(os.path.join(d, 'log.txt')) else ''
        m = re.findall(r'SYNC frames \d+ desync (\d+)', lg); ds = m[-1] if m else '?'
        hp = [l for l in open(os.path.join(d, 'worker_+0.log')).read().splitlines() if l.startswith('HEAP')] if os.path.exists(os.path.join(d, 'worker_+0.log')) else []
        hm = re.search(r'min big (\d+).*general free \d+ big \d+ min free (\d+)', hp[-1]) if hp else None
        pop = subprocess.run(['python3', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'audsum.py'), d], capture_output=True, text=True).stdout.strip()
        pop = re.sub(r'.*?\| (left side.*?) \| desync.*', r'\1', pop)
        au = os.path.join(d, 'aura.txt'); auv = np.loadtxt(au, ndmin=2) if os.path.exists(au) else None
        aura = 'aura frames %d px %d far %d' % ((auv[:, 1] > 0).sum(), auv[:, 1].sum(), auv[:, 2].sum()) if auv is not None and len(auv) else 'aura -'
        P = panels(d)
        top = lambda k, n=3: sorted([p for p in P if p[k] > 0], key=lambda p: -p[k])[:n]
        print(f'{nm:8s} crash {crash} stall {stall} desync {ds} guard {guard} heap minobj {hm.group(1) if hm else "-"} mingen {hm.group(2) if hm else "-"}')
        print(f'         {tstats(d)}')
        print(f'         pop-in {pop} | {aura}')
        for k in ('band', 'bg', 'obj', 'player', 'leak'):
            t = top(k); print(f'         {k:6s} panels {sum(1 for p in P if p[k] > 0):3d}/{len(P)} worst ' + ' '.join(f"{os.path.basename(p['f'])}(f{p['frame']}):{p[k]}" for p in t))
            if sh: sheet(t, os.path.join(sh, f'{nm}_{k}.png'), k)

main()
