import sys, numpy as np
sys.path.insert(0,'/home/claude/proj/src/wide/tools/p2')
import p2read
from PIL import Image
# p2render.py p2.bin FRAME OUT [W H] : engine-A captured sprites with DS affine rules, on grey
cap=p2read.read(sys.argv[1]); f=int(sys.argv[2]); W=int(sys.argv[4]) if len(sys.argv)>4 else 704; H=int(sys.argv[5]) if len(sys.argv)>5 else 384
on,ents,v=cap[f]; dc,vram,pal,_=v['A']; palc=p2read.bgr555(pal)
img=np.full((H,W,3),96,np.uint8)
oned=bool(dc&0x10); bnd=32<<((dc>>20)&3)
for e in ents[::-1]:
    a0,a1,a2=int(e['a0']),int(e['a1']),int(e['a2']); mgr=int(e['mgr'])
    if mgr&1 or (a0&0x300)==0x200: continue
    shape=a0>>14; size=a1>>14
    if shape==3: continue
    w,h=p2read.SIZES[shape][size]; aff=bool(a0&0x100); dbl=aff and bool(a0&0x200); c256=bool(a0&0x2000)
    tile=(a2&0x3FF)|(((mgr>>10)&3)<<10); palno=a2>>12
    bw,bh=(w*2,h*2) if dbl else (w,h)
    if aff: pa,pb,pc,pd=[int(x) for x in e['aff']]
    else: pa,pb,pc,pd=256,0,0,256
    hf=(not aff) and (a1&0x1000); vf=(not aff) and (a1&0x2000)
    for yy in range(bh):
        for xx in range(bw):
            sx,sy=e['x']+xx,e['y']+yy
            if not(0<=sx<W and 0<=sy<H): continue
            dx,dy=xx-bw//2,yy-bh//2
            tx=(pa*dx+pb*dy>>8)+w//2; ty=(pc*dx+pd*dy>>8)+h//2
            if not(0<=tx<w and 0<=ty<h): continue
            if hf: tx=w-1-tx
            if vf: ty=h-1-ty
            ti=(ty>>3)*(w>>3)+(tx>>3); px,py=tx&7,ty&7
            if c256:
                ad=tile*bnd+ti*64+py*8+px; c=int(vram[ad%len(vram)]) if ad<len(vram) else 0
                if c: img[sy,sx]=palc[c] if True else 0
            else:
                ad=tile*bnd+ti*32+py*4+(px>>1)
                if ad>=len(vram): continue
                b=int(vram[ad]); c=(b>>4) if px&1 else b&15
                if c: img[sy,sx]=palc[palno*16+c]
Image.fromarray(img).save(sys.argv[3])
