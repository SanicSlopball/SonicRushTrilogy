import sys,struct
sys.path.insert(0,'dump/viewer')
import sr_widescreen_viewer as v, numpy as np
from collections import Counter
rom=v.Rom('sr.nds')
ram=open('out/snap_002100_mainram.bin','rb').read()
camx=struct.unpack_from('<i',ram,0x0236AADC-0x02000000)[0]/256; camy0=struct.unpack_from('<i',ram,0x0236AAE0-0x02000000)[0]/256
C=np.fromfile('out/snap_002100_vram_c.bin','<u2')
win=(C[0:4096].reshape(64,64)[:24,:32]&0xfff)
nzpos=np.argwhere(win!=0); vals=[int(win[r,c]) for r,c in nzpos]
print('cam',camx,camy0,camy0+272)
for name in v.stage_names(rom):
    try: st=v.Stage(rom,name)
    except Exception as e: continue
    cells=(st.cells&0xfff).reshape(-1,8,8)
    for k,L in st.layers.items():
        h,w=L.shape; t=np.zeros((h*8,w*8),np.uint16)
        for cy in range(h):
            for cx in range(w):
                c=int(L[cy,cx])
                if c<len(cells) and c: t[cy*8:cy*8+8,cx*8:cx*8+8]=cells[c]
        cnt=Counter(t.ravel().tolist())
        i0=min(range(len(vals)),key=lambda i:cnt.get(vals[i],10**9))
        if cnt.get(vals[i0],0)==0: continue
        ar,ac=nzpos[i0]; res=[]
        for (y,x) in np.argwhere(t==vals[i0])[:3000]:
            ty,tx=y-ar,x-ac
            if ty<0 or tx<0 or ty+24>t.shape[0] or tx+32>t.shape[1]: continue
            res.append((int((t[ty:ty+24,tx:tx+32]==win)[win!=0].sum()),tx*8,ty*8))
        res.sort(reverse=True)
        if res and res[0][0]>=60: print(name,'layer',k,res[:4])
