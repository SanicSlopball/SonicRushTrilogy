import numpy as np
from PIL import Image
snap='002000'
B=np.fromfile(f'out/snap_{snap}_vram_b.bin',np.uint8); C=np.fromfile(f'out/snap_{snap}_vram_c.bin',np.uint8)
pal=np.fromfile(f'out/snap_{snap}_pal.bin','<u2'); print('pal entries',len(pal))
def bgr(c): return np.array([(c&31)*255//31,((c>>5)&31)*255//31,((c>>10)&31)*255//31],np.uint8)
def render_bg1(V,palbase,sx,sy,w=256,h=192,screen=0x4000,char=0x8000):
    ents=np.frombuffer(V[screen:screen+0x4000].tobytes(),'<u2')
    # 512x512: screenblocks 0,1 (top), 2,3 (bottom), each 32x32 entries
    def ent(tx,ty):
        blk=(tx//32)+(ty//32)*2; return int(ents[blk*1024+(ty%32)*32+(tx%32)])
    img=np.zeros((h,w,3),np.uint8)
    for y in range(h):
        Y=(sy+y)&511
        for x in range(w):
            X=(sx+x)&511; e=ent(X//8,Y//8); px=X%8;py=Y%8
            if e&0x400: px=7-px
            if e&0x800: py=7-py
            t=e&0x3ff; o=char+t*32+py*4+px//2; b=int(V[o]); i=(b>>4) if px&1 else (b&15)
            img[y,x]=bgr(int(pal[palbase+(e>>12)*16+i])) if i else (0,0,0)
    return img
a=render_bg1(B,0,261,21); b=render_bg1(C,0x200,261,293)   # engine A BG pal at 0, engine B at 0x400 bytes = 0x200 entries
emu=np.fromfile('out/BG1_002000.raw',np.uint8).reshape(384,256,4)[...,2::-1]
top,bot=emu[:192],emu[192:]
for n,mine,e in (('A/top',a,top),('B/bot',b,bot)):
    d=np.abs(mine.astype(int)-e.astype(int)).max(2); print(n,'exact share',(d<=8).mean())
Image.fromarray(np.vstack([np.hstack([a,top]),np.hstack([b,bot])])).save('out/bg1_check.png')
print('--- shift search')
for n,V,pb,sy0,e in (('A/top',B,0,21,top),('B/bot',C,0x200,293,bot)):
    res=[]
    for dx in range(-2,3):
        for dy in range(-2,3):
            m=render_bg1(V,pb,261+dx,sy0+dy)
            res.append(((np.abs(m.astype(int)-e.astype(int)).max(2)<=8).mean(),dx,dy))
    res.sort(reverse=True); print(n,[(round(a,3),dx,dy) for a,dx,dy in res[:3]])
