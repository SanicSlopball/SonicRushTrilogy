import numpy as np
from PIL import Image
def align(ours, ref, c, r, R=70):
    """best (x,y) where the 256x192 ref top screen sits in ours, searched around (c,r)"""
    o=np.asarray(ours.convert('L')).astype(np.int16); f=np.asarray(ref.convert('L')).astype(np.int16)[24:168, 40:216]
    best=(1e9,c,r); H,W=o.shape
    for dy in range(-R,R+1,2):
        for dx in range(-R,R+1,2):
            x,y=c+dx+40,r+dy+24
            if x<0 or y<0 or x+176>W or y+144>H: continue
            d=np.abs(o[y:y+144:2,x:x+176:2]-f[::2,::2]).mean()
            if d<best[0]: best=(d,c+dx,r+dy)
    _,c0,r0=best
    for dy in (-1,0,1):
        for dx in (-1,0,1):
            x,y=c0+dx+40,r0+dy+24
            if x<0 or y<0 or x+176>W or y+144>H: continue
            d=np.abs(o[y:y+144,x:x+176]-f).mean()
            if d<best[0]: best=(d,c0+dx,r0+dy)
    return best
