import sys, numpy as np
from PIL import Image
d = sys.argv[1]
for f in sys.argv[2:]:
    a = np.fromfile(f'{d}/scr_{f}.raw', np.uint8).reshape(384, 256, 4)[..., [2, 1, 0]]
    Image.fromarray(a).save(f'{d}/scr_{f}.png')
