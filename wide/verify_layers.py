import sys,struct
sys.path.insert(0,'dump/viewer')
import sr_widescreen_viewer as v, numpy as np
rom=v.Rom('sr.nds'); st=v.Stage(rom,'z11')
s=[v.lz10(x) for x in v.narc(rom.read('narc/z11_map.narc'))]
tiles=np.frombuffer(s[3],np.uint8).reshape(1024,8,8); pal=v.bgr555(np.frombuffer(s[6],'<u2'))
ents=st.cells.reshape(-1,8,8)
def render(L,wx,wy):
    h,w=192,256; img=np.zeros((h,w,3),np.uint8); mask=np.zeros((h,w),bool)
    ys=np.arange(h)+wy; xs=np.arange(w)+wx
    for y in range(h):
        Y=ys[y]; cy=Y//64
        if cy<0 or cy>=L.shape[0]: continue
        for x in range(w):
            X=xs[x]; cx=X//64
            if cx<0 or cx>=L.shape[1]: continue
            c=int(L[cy,cx])
            if not c: continue
            e=int(ents[c][(Y%64)//8,(X%64)//8]); px=X%8;py=Y%8
            if e&0x400: px=7-px
            if e&0x800: py=7-py
            i=tiles[e&0x3ff][py,px]
            if i: img[y,x]=pal[i]; mask[y,x]=True
    return img,mask
for f in ('001000','001500','002000'):
    ram=open(f'out/snap_{f}_mainram.bin','rb').read()
    g=lambda a:struct.unpack_from('<i',ram,a-0x02000000)[0]/256
    cx,cy0=g(0x0236AADC),g(0x0236AAE0); cy1=g(0x0236AB44)
    print(f,'camX',round(cx,2),'camY0',round(cy0,2),'camY1',round(cy1,2))
    for ln,L in ((2,st.layers[7]),(3,st.layers[8])):
        shot=np.fromfile(f'out/BG{ln}_{f}.raw',np.uint8).reshape(384,256,4)[...,2::-1].astype(int)
        for scr,(r0,cy) in (('top',(0,cy0)),('bot',(192,cy1))):
            em=shot[r0:r0+192]; emm=em.sum(2)>0
            if emm.sum()<50: print('  BG%d %s: emu empty'%(ln,scr)); continue
            best=None
            for L_i,LL in (('L7',st.layers[7]),('L8',st.layers[8])):
                for dx in (-1,0,1):
                    for dy in (-1,0,1):
                        img,mask=render(LL,int(cx)+dx,int(cy)+dy)
                        iou=(mask&emm).sum()/max(1,(mask|emm).sum())
                        col=((np.abs(img.astype(int)-em).max(2)<=8)&mask&emm).sum()/max(1,(mask|emm).sum())
                        if best is None or iou>best[0]: best=(round(iou,3),round(col,3),L_i,dx,dy)
            print('  BG%d %s emuPx %d best (IoU,colour,layer,dx,dy)=%s'%(ln,scr,emm.sum(),best))
