import sys, glob, numpy as np
from PIL import Image
# list d-panels with worst mismatch fraction among pixels where our crop is non-black
for d in sys.argv[1:]:
    res = []
    for f in sorted(glob.glob(d + '/d*.png')):
        a = np.asarray(Image.open(f).convert('RGB')).astype(int)
        for y0, nm in ((0, 'T'), (196, 'B')):
            r = a[y0:y0+192, 0:256]; o = a[y0:y0+192, 256:512]
            cov = o.sum(2) > 0
            if cov.mean() < 0.5: continue
            m = (np.abs(r - o).sum(2) > 30) & cov
            res.append((round(m.sum() / cov.sum(), 3), f.split('/')[-1], nm))
    res.sort(reverse=True); print(d, len(res), res[:6])
