import sys, numpy as np
from PIL import Image
from scipy import ndimage as nd
# dcrop.py A.png B.png OUT.png : crops (x3) around each differing blob, A over B
a=np.asarray(Image.open(sys.argv[1]).convert('RGB')); b=np.asarray(Image.open(sys.argv[2]).convert('RGB'))
m=np.abs(a.astype(int)-b.astype(int)).max(2)>0; lab,n=nd.label(nd.binary_dilation(m,iterations=6)); out=[]
for sl in nd.find_objects(lab)[:6]:
    y0,y1=max(0,sl[0].start-8),min(a.shape[0],sl[0].stop+8); x0,x1=max(0,sl[1].start-8),min(a.shape[1],sl[1].stop+8)
    ca=Image.fromarray(a[y0:y1,x0:x1]); cb=Image.fromarray(b[y0:y1,x0:x1]); w,h=ca.size
    t=Image.new('RGB',(w*2+4,h),(255,0,0)); t.paste(ca,(0,0)); t.paste(cb,(w+4,0)); t=t.resize((t.size[0]*3,t.size[1]*3),Image.NEAREST); out.append(t); print('blob',x0,y0,x1,y1)
W=max(t.size[0] for t in out); H=sum(t.size[1]+6 for t in out); S=Image.new('RGB',(W,H),(40,40,40)); y=0
for t in out: S.paste(t,(0,y)); y+=t.size[1]+6
S.save(sys.argv[3])
