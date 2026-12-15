import sys, glob, os, numpy as np
from PIL import Image
# cmpdir.py A B [th]: per-frame fraction of differing pixels; prints frames with differences
A,B=sys.argv[1],sys.argv[2]; th=float(sys.argv[3]) if len(sys.argv)>3 else 0
bad=[]; n=0
for fa in sorted(glob.glob(A+'/f*.png')):
    fb=os.path.join(B,os.path.basename(fa))
    if not os.path.exists(fb): continue
    a=np.asarray(Image.open(fa).convert('RGB')).astype(int); b=np.asarray(Image.open(fb).convert('RGB')).astype(int); n+=1
    if a.shape!=b.shape: bad.append((os.path.basename(fa),1.0)); continue
    d=(np.abs(a-b).max(2)>0).mean()
    if d>th: bad.append((os.path.basename(fa)[1:6],round(d,4)))
print('frames',n,'differing',len(bad)); print(bad[:40])
