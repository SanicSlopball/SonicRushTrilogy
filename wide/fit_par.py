import os, sys, numpy as np
import sr_widescreen_viewer as v, workerlib as wl, wideplay as wp
ROM="rom/Sonic Rush (USA) (En,Ja,Fr,De,Es,It).nds"
st=sys.argv[1]; key=int(sys.argv[2]); N=int(sys.argv[3]); pv=sys.argv[4] if len(sys.argv)>4 else None
zz,aa=int(st[1])-1,int(st[2])-1
if pv: os.environ['SR_POKES']=','.join('%d:22c457c:%x'%(f,int(pv,16)) for f in range(803,891,2))
rom=v.Rom(ROM); A=wp.StageAssets(rom,st); L=A.layers[key]
Hl,Wl=L.shape[0]*64,L.shape[1]*64; print('layer',key,'px',Wl,Hl)
big,bm=A.layer(key,0,0,Wl,Hl)
comp=wp.Compositor(rom,683); w=wl.Worker('melonDS/wideworker',ROM,0,full=True); sc=wl.Script('s2.txt')
hist=[]; 
for f in range(N):
    w.send(sc.mask(f)); r=w.recv(); h=r['hdr']; etop=0 if h[5]&0x8000 else 1
    hist.append((h[2]/256.0,(h[3] if etop==0 else h[4])/256.0))
    if f in (1520,1560,1600):
        cx,cy=hist[f-2]; real=np.concatenate([r['rgb'][0]*0, r['rgb'][1]],0)[:304]; real=np.concatenate([np.zeros((192,256,3),np.uint8), r['rgb'][1][:112]],0)
        obj=np.concatenate([np.ones((192,256),np.uint32),comp.dense(r,1-etop,'obj')[:112]]); d3=np.concatenate([np.ones((192,256),np.uint32),comp.dense(r,1-etop,'d3')[:112]]); l7,m7=A.layer(7,int(cx),int(cy),256,304)
        sel=np.argwhere((obj==0)&(d3==0)); sel=sel[(sel[:,0]>=192+30)&(sel[:,1]>70)]
        sel=sel[np.random.RandomState(1).choice(len(sel),min(600,len(sel)),replace=False)]
        pix=real[sel[:,0],sel[:,1]].astype(int)
        best=(0,0,0)
        for dy in range(-120,121,1):
            ys=sel[:,0]+80+int(cy)+dy
            if ys.min()<0 or ys.max()>=Hl: continue
            for dx in range(-300,301,1):
                xs=sel[:,1]+int(cx)+dx
                if xs.min()<0 or xs.max()>=Wl: continue
                m=bm[ys,xs]; 
                sc_=(m&(np.abs(big[ys,xs].astype(int)-pix).max(1)<=8)).mean()
                if sc_>best[0]: best=(sc_,dx,dy)
        print(f,'cam %.1f %.1f'%(cx,cy),'best (score,dx,dy)=%.3f %d %d'%best,flush=True)
w.close()
