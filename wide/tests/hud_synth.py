"""Synthetic checks for Compositor.hud_both (Addendum 132): gauge touching a beam, item icon touching the cloud bank."""
import sys, os, types
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
import numpy as np
import wideplay as wp
S = wp.S
class Fake:
    dref = lambda self, rec, e, k: rec[(e, k)]
    def same(self, a, b, e, k):
        x = a[(e, k)]; return (x != 0) & (x == b[(e, k)])
    hud_both = wp.Compositor.hud_both
    _bank_filter = wp.Compositor._bank_filter
    long_runs = staticmethod(wp.Compositor.long_runs)
def passes_of(o):
    z = np.zeros((192, 256), np.uint32)
    return {D: {(0, 'obj'): o.copy(), (1, 'obj'): z.copy(), 'hdr': [0] * 32} for D in (-S, 0, S)}
def run(o, f=None):
    f = f or Fake(); return f.hud_both(passes_of(o))[0]
rng = np.random.default_rng(1)
# test 1: boost gauge (cols 8-19, rows 30-130) + a dashed thin beam from the gauge top to the far right (no run >= 24)
o = np.zeros((192, 256), np.uint32)
o[30:131, 8:20] = 0x00FFFFFF - np.arange(101)[:, None] * 0x101 - np.arange(12)[None, :]
for x in range(20, 200): o[30, x] = 0x00AA0000 + (x % 7) + 1
hud, o0, decor, strip = run(o)
kept = int(hud[30:131, 8:20].sum()); print('gauge pixels kept as HUD:', kept, '/', 101 * 12)
ok1 = kept >= 101 * 12 - 12
# test 2: cloud bank (rows 184-191, whole width, 3 shades) + item icon (14x14, rows 172-185, x 100-113) overlapping the bank
o = np.zeros((192, 256), np.uint32)
for y in range(184, 192): o[y, :] = 0x00F0F0F0 - (y % 3) * 0x101010 - ((np.arange(256) // 5) % 2) * 0x080808
icon = rng.integers(1, 5, (14, 14)).astype(np.uint32) * 0x00203040 + 0x00805000
fk = Fake(); run(o, fk); run(o, fk)          # bank alone first (its palette is learned)
o[172:186, 100:114] = icon
hud, o0, decor, strip = run(o, fk)
icon_decor = int(decor[172:184, 100:114].sum()); print('icon pixels in the repeated bank:', icon_decor)
ok2 = icon_decor == 0 and decor[186:190, :].mean() > 0.9
print('PASS' if ok1 and ok2 else 'FAIL', 'gauge' if ok1 else 'gauge-FAIL', 'icon' if ok2 else 'icon-FAIL')
sys.exit(0 if ok1 and ok2 else 1)
