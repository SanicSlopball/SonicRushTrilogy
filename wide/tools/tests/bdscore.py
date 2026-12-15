import sys, glob, numpy as np, re
from PIL import Image
d=sys.argv[1]; pos={}
for l in open(d+'/pos.txt'):
    m=re.match(r'(\d+) f\d+ realpos (-?\d+),(-?\d+)', l)
    if m: pos[int(m.group(1))]=(int(m.group(2)),int(m.group(3)))
tot=[]
for k,(c,r) in pos.items():
    f=np.asarray(Image.open('%s/f%05d.png'%(d,k)).convert('RGB')).astype(int); R=np.asarray(Image.open('%s/r%05d.png'%(d,k)).convert('RGB')).astype(int)
    for scr,dy in ((0,0),(1,200)):
        real=R[dy:dy+192]; y0=r+(0 if scr==0 else 272)
        ys0,ys1=max(0,-y0),min(192,384-y0); xs0,xs1=max(0,-c),min(256,683-c)
        if ys1-ys0<40: continue
        a=f[y0+ys0:y0+ys1, c+xs0:c+xs1]; b=real[ys0:ys1, xs0:xs1]; tot.append(np.abs(a-b).mean())
print('frames %d  mean diff %.2f'%(len(pos), np.mean(tot) if tot else -1))
