# popin.py objmask.bin [W] : count sprite blocks that appear/vanish away from the view edges (world-aligned), by view column band
import sys, os, numpy as np
from scipy.ndimage import maximum_filter
raw=open(sys.argv[1],'rb').read(); fr=[]; o=0
while o<len(raw):
    vx,vy,bh,bw=np.frombuffer(raw[o:o+16],np.int32); o+=16
    fr.append((vx,vy,np.frombuffer(raw[o:o+bh*bw],np.uint8).reshape(bh,bw))); o+=bh*bw
bh,bw=fr[0][2].shape; app=np.zeros(bw,int); van=np.zeros(bw,int); ev=[]
for i in range(1,len(fr)):
    (x0,y0,a),(x1,y1,b)=fr[i-1],fr[i]
    dx,dy=(x1-x0),(y1-y0)
    if abs(dx)>40 or abs(dy)>40: continue
    # world-align previous into current grid (block shift, rounded) then dilate by 1 block for tolerance
    sx,sy=int(round(dx/8)),int(round(dy/8))
    p=np.zeros_like(a); ys=slice(max(0,-sy),min(bh,bh-sy)); xs=slice(max(0,-sx),min(bw,bw-sx))
    p[ys,xs]=a[max(0,sy):max(0,sy)+ (ys.stop-ys.start), max(0,sx):max(0,sx)+(xs.stop-xs.start)]
    pd=maximum_filter(p,size=5); bd=maximum_filter(b,size=5)
    inner=np.zeros((bh,bw),bool); inner[4:bh-4,4:bw-4]=True
    # exclude Sonic area (view centre +-6 blocks)
    cy,cx=bh//2,bw//2; inner[cy-8:cy+8,cx-6:cx+6]=False
    A=(b>=20)&(pd==0)&inner; V=(a>=20)&inner
    Vs=np.zeros_like(V); Vs[ys,xs]=V[max(0,sy):max(0,sy)+(ys.stop-ys.start), max(0,sx):max(0,sx)+(xs.stop-xs.start)]
    Vm=Vs&(bd==0)
    app+=A.sum(0); van+=Vm.sum(0)
    if A.sum()+Vm.sum()>0: ev.append((i,int(A.sum()),int(Vm.sum()), np.nonzero(A.any(0)|Vm.any(0))[0][:6].tolist()))
W=bw*8; print('frames',len(fr))
bands=[(0,W//2-128),(W//2-128,W//2+128),(W//2+128,W)]
for nm,(l,r) in zip(('left side','DS centre','right side'),bands):
    print('%-10s appear %4d  vanish %4d'%(nm,app[l//8:r//8].sum(),van[l//8:r//8].sum()))
print('events (frame, appear, vanish, cols):',ev[:int(os.environ.get('POPN','40'))])
