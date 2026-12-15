# modelchk.py DIR [N] : player-model integrity from --check images (d*.png: per DS screen, real | ours | mask).
# Finds the player's body colour blob in the real DS panel (largest connected blob of the model's blue, or Blaze's purple with --blaze)
# and scores how many of those pixels differ in our panel. High scores = broken/striped/misplaced model. Prints the worst frames and saves crops.
import sys, glob, numpy as np, scipy.ndimage as nd
from PIL import Image
d = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 12; blaze = '--blaze' in sys.argv
col = (lambda x: (x[..., 0] > 110) & (x[..., 2] > 130) & (x[..., 1] < 90)) if blaze else (lambda x: (x[..., 2] > 150) & (x[..., 0] < 60) & (x[..., 1] < 90))
res = []
for f in sorted(glob.glob(d + '/d*.png')):
    A = np.asarray(Image.open(f)).astype(int)
    for top in (0, 196):
        R, M = A[top:top + 192, :256], A[top:top + 192, 256:512]
        if M.max() == 0: continue
        m = col(R); lab, n = nd.label(m)
        if n == 0: continue
        k = 1 + int(np.argmax(nd.sum(m, lab, range(1, n + 1)))); blob = lab == k
        if blob.sum() < 120: continue                                         # the player (flowers, birds are smaller)
        ys, xs = np.nonzero(blob)
        if ys.max() - ys.min() > 64 or xs.max() - xs.min() > 64: continue
        best = None                                                          # our frame can lag the real one by a few px: best shift within +-8
        for dy in range(-16, 17, 2):
            for dx in range(-16, 17, 2):
                Ms = np.roll(np.roll(M, dy, 0), dx, 1); b_ = blob & (np.abs(R - Ms).max(2) > 40); c_ = int(b_.sum())
                if best is None or c_ < best[0]: best = (c_, b_, dy, dx)
        bad = best[1]
        rows = np.unique(ys[bad[ys, xs]]) if bad.any() else []
        res.append((bad.sum() / blob.sum(), int(bad.sum()), int(blob.sum()), f, top, ys.min(), ys.max(), xs.min(), xs.max(), len(rows), best[2], best[3]))
res.sort(reverse=True)
print(f'{len(res)} player samples; worst:')
crops = []
for r_ in res[:N]:
    print('  %.2f bad %d/%d  %s screen %d  box y%d-%d x%d-%d  rows %d shift %d,%d' % r_)
    A = np.asarray(Image.open(r_[3])); t = r_[4]; y0, y1, x0, x1 = max(0, r_[5] - 8), r_[6] + 9, max(0, r_[7] - 8), r_[8] + 9
    crops.append(np.concatenate([A[t + y0:t + y1, x0:x1], np.full((y1 - y0, 2, 3), 255, np.uint8), np.roll(np.roll(A[t:t + 192, 256:512], r_[10], 0), r_[11], 1)[y0:y1, x0:x1]], 1))
if crops:
    h = max(c.shape[0] for c in crops); w = max(c.shape[1] for c in crops)
    sheet = np.concatenate([np.pad(c, ((0, h - c.shape[0]), (0, w - c.shape[1] + 4), (0, 0))) for c in crops], 1)
    Image.fromarray(sheet).resize((sheet.shape[1] * 3, sheet.shape[0] * 3), Image.NEAREST).save(d + '/modelchk.png')
if res: print('median bad fraction %.3f, frames > 0.25: %d' % (np.median([r[0] for r in res]), sum(r[0] > 0.25 for r in res)))
