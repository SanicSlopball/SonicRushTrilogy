import sys, glob, os, numpy as np
from PIL import Image
a, b = sys.argv[1], sys.argv[2]; bad = 0
for sc in sorted(os.listdir(a)):
    fs = sorted(glob.glob(f'{a}/{sc}/f*.png')); nd = 0; worst = 0
    for f in fs:
        g = f.replace(a, b, 1)
        if not os.path.exists(g): nd += 1; continue
        x = np.asarray(Image.open(f)).astype(int); y = np.asarray(Image.open(g)).astype(int)
        d = (np.abs(x - y).max(2) > 0).sum() if x.shape == y.shape else -1
        if d: nd += 1; worst = max(worst, d)
    print(f'{sc}: {len(fs)} frames, differing {nd}, worst {worst} px'); bad += nd
sys.exit(1 if bad else 0)
