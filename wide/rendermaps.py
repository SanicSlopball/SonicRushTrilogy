import sys
sys.path.insert(0,'dump/viewer')
import sr_widescreen_viewer as v, numpy as np
from PIL import Image
rom=v.Rom('sr.nds'); st=v.Stage(rom,'z12')
snap=sys.argv[1]
s=[v.lz10(x) for x in v.narc(rom.read('narc/z12_map.narc'))]
pal=v.bgr555(np.frombuffer(s[6],'<u2'))
tiles=np.frombuffer(s[3],np.uint8).reshape(1024,8,8)
def render(m):
    img=np.zeros((192,256,3),np.uint8)
    for ty in range(24):
        for tx in range(32):
            e=int(m[ty,tx]); t=tiles[e&0x3ff]
            if e&0x400: t=t[:,::-1]
            if e&0x800: t=t[::-1]
            px=pal[t]; px=np.where((t==0)[...,None],0,px)
            img[ty*8:ty*8+8,tx*8:tx*8+8]=px
    return img
out=[]
for bank in 'bc':
    C=np.fromfile(f'out/snap_{snap}_vram_{bank}.bin','<u2')
    for base in (0,0x1000):
        out.append(render(C[base:base+4096].reshape(64,64)))
top=np.hstack(out[:2]); bot=np.hstack(out[2:])
Image.fromarray(np.vstack([top,bot])).resize((1024,768),Image.NEAREST).save('out/maps_'+snap+'.png')
