"""objaudit.py - per-object widescreen audit from a traced run (see ADDENDUM_34).
Inputs (written by wideplay with SR_VIEWLOG and SR_CENTRE_ENV="...SR_REGLOG=0x02068e58;SR_REGLOG2=0x0206b8a0..."):
  views.txt  : frame vx vy camX camY sonicX sonicY   (view top-left sent for that frame)
  reglog.txt : register dumps; pc=02068e58 = per-object range check (r0,r1 = object X,Y 24.8, r5 = object),
               pc=0206b8a0 = sprite conversion (r0,r1 = world X,Y 24.8, r6 = sprite flags)
For every live object and frame: is it inside our 683x384 view, and was a sprite converted at its position (= drawn)?
Also: level objects (eve list 0) inside the view that are not alive (= never spawned there)."""
import sys, collections
import numpy as np

TOL = int(__import__("os").environ.get("TOL", "2"))
def sg(v): return v - 2 ** 32 if v >= 2 ** 31 else v

def load(views_path, reg_path):
    views = {}
    for l in open(views_path):
        t = l.split()
        if t[1] != '-': views[int(t[0])] = (int(t[1]), int(t[2]), int(t[3]), int(t[4]), int(t[5]), int(t[6]))
    live = collections.defaultdict(list); conv = collections.defaultdict(list)
    for l in open(reg_path):
        t = l.split(); f = int(t[0][1:]); R = [int(x, 16) for x in t[1:16]]; pc = [x for x in t if x.startswith('pc=')][0][3:]
        if pc == '02068e58': live[f].append((R[5], sg(R[0]) >> 8, sg(R[1]) >> 8))
        elif pc == '0206b8a0': conv[f].append((sg(R[0]) >> 8, sg(R[1]) >> 8, R[6] & 0xFFFF))
    return views, live, conv

def audit(views, live, conv, W=683, H=384, lag=1):
    per = {}; band_in = collections.Counter(); band_drawn = collections.Counter(); offsets = collections.Counter()
    for f, objs in live.items():
        v = views.get(f - lag)
        if v is None: continue
        vx, vy = v[0], v[1]; cs = conv.get(f, [])
        for ptr, x, y in objs:
            cx, cy = x - vx, y - vy
            if not (-8 <= cx < W + 8 and -8 <= cy < H + 8): continue
            drawn = any(abs(a - x) <= TOL and abs(b - y) <= TOL for a, b, _ in cs)
            if not drawn and cs:
                d = min(cs, key=lambda c: abs(c[0] - x) + abs(c[1] - y)); offsets[(d[0] - x, d[1] - y)] += 1
            band = min(5, max(0, cx * 6 // W)); band_in[band] += 1; band_drawn[band] += drawn
            p = per.setdefault(ptr, {'n': 0, 'drawn': 0, 'pos': (x, y), 'bands': collections.Counter(), 'first': f, 'cx': collections.Counter(), 'band_drawn': collections.Counter()})
            p['n'] += 1; p['drawn'] += drawn; p['bands'][band] += 1; p['pos'] = (x, y); p['cx'][cx // 16] += 1; p['band_drawn'][band] += drawn
    # camera-following helpers (same screen column most of the time, never drawn) distort the bands: report them and take them out
    followers = [ptr for ptr, p in per.items() if p['n'] >= 300 and p['cx'].most_common(1)[0][1] > 0.8 * p['n'] and p['drawn'] < 0.05 * p['n']]
    for ptr in followers:
        for b, n in per[ptr]['bands'].items(): band_in[b] -= n; band_drawn[b] -= per[ptr]['band_drawn'][b]
    audit.followers = followers
    return per, band_in, band_drawn, offsets

if __name__ == '__main__':
    d = sys.argv[1]
    views, live, conv = load(d + '/views.txt', d + '/reglog.txt')
    print('frames with views %d, with live objects %d, with conversions %d' % (len(views), len(live), len(conv)))
    best = None
    for lag in (0, 1, 2, 3):
        per, bi, bd, off = audit(views, live, conv, lag=lag)
        tot = sum(bd.values()) / max(1, sum(bi.values()))
        print('lag %d: drawn/in-view %.3f' % (lag, tot))
        if best is None or tot > best[0]: best = (tot, lag, per, bi, bd, off)
    tot, lag, per, bi, bd, off = best
    print('\nusing lag', lag); print('camera-following helpers excluded:', ['%08x' % p for p in audit.followers])
    print('drawn ratio by horizontal sixth of the view (0 = far left .. 5 = far right):')
    for b in range(6): print('  band %d: in view %6d  drawn %6d  ratio %.3f' % (b, bi[b], bd[b], bd[b] / max(1, bi[b])))
    print('most common offset between a not-drawn object and the nearest converted sprite:', off.most_common(5))
    bad = sorted([(p['drawn'] / p['n'], ptr, p) for ptr, p in per.items() if p['n'] >= 20 and p['drawn'] / p['n'] < 0.5], key=lambda t: t[0])
    print('\nobjects in view >= 20 frames but drawn < 50%% of them: %d of %d' % (len(bad), len(per)))
    for r, ptr, p in bad[:40]: print('  obj %08x at %s first f%d: in view %d, drawn %d, bands %s' % (ptr, p['pos'], p['first'], p['n'], p['drawn'], dict(p['bands'])))

def visible_band_ratios(per_frame_records):
    pass
