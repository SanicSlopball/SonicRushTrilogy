import sys, glob, numpy as np
from PIL import Image
# pcrop.py DIR OUT a b step [w h] : crops around the Super (gold) player, x2
d,out,a,b,st=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5]); W=int(sys.argv[6]) if len(sys.argv)>6 else 160; H=int(sys.argv[7]) if len(sys.argv)>7 else 100
ts=[]
for f in range(a,b,st):
    im=np.asarray(Image.open('%s/f%05d.png'%(d,f)).convert('RGB')).astype(int)
    g=(im[:,:,0]>220)&(im[:,:,1]>180)&(im[:,:,2]<90)
    g[:30]=False; ys,xs=np.nonzero(g[:, 60:]); xs=xs+60
    cx,cy=(int(np.median(xs)),int(np.median(ys))) if len(xs)>20 else (341,192)
    x0=max(0,min(im.shape[1]-W,cx-W//2)); y0=max(0,min(im.shape[0]-H,cy-H//2))
    t=Image.fromarray(im[y0:y0+H,x0:x0+W].astype(np.uint8)).resize((W*2,H*2),Image.NEAREST); ts.append((f,t))
c=4; S=Image.new('RGB',(W*2*c+3*c,(H*2+3)*((len(ts)+c-1)//c)),(255,0,0))
for k,(f,t) in enumerate(ts): S.paste(t,((k%c)*(W*2+3),(k//c)*(H*2+3)))
S.save(out); print([f for f,_ in ts])
