import sys,numpy as np; sys.path.insert(0,'.')
import wideplay as wp, workerlib as wl, sr_widescreen_viewer as v
rom=v.Rom('../sr.nds'); comp=wp.Compositor(rom); sc=wl.Script('../dump/phase0_oracle/script2.txt')
ws={D:wl.Worker('../melonDS/wideworker','../sr.nds',D,full=(D==0)) for D in (-256,0,256)}
res=[]
for f in range(1720):
    m=sc.mask(f)
    for w in ws.values(): w.send(m)
    P={D:w.recv() for D,w in ws.items()}
    img,ing=comp.compose(P)
    if ing and f%20==0 or (ing and f>1700):
        r=P[0]['rgb']; ox=comp.ox
        ok=np.abs(img[:192,ox:ox+256].astype(int)-r[0].astype(int)).max(2)<=8
        h=P[0]['hdr']; res.append((f,round(float(ok.mean()),3),h[12],h[13],h[14],h[15],round(h[2]/256,1)))
        last=(img,r,P)
for r in res[-14:]: print(r)
img,r,P=last; ox=comp.ox
from PIL import Image
Image.fromarray(np.hstack([img[:192,ox:ox+256],r[0]])).save('../out/dbg_live.png')
for w in ws.values(): w.close()
