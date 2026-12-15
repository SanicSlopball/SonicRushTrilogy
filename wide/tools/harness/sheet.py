import sys, glob
from PIL import Image
# sheet.py DIR OUT [step] [first] [count] [cols]  -> grid of full frames at half size
d=sys.argv[1]; st=int(sys.argv[3]) if len(sys.argv)>3 else 1; a=int(sys.argv[4]) if len(sys.argv)>4 else 0; n=int(sys.argv[5]) if len(sys.argv)>5 else 12; c=int(sys.argv[6]) if len(sys.argv)>6 else 3
fs=sorted(glob.glob(d+'/f*.png'))[a::st][:n]; ims=[Image.open(f).convert('RGB') for f in fs]
w,h=ims[0].size; w2,h2=w*2//3,h*2//3
S=Image.new('RGB',(w2*c,h2*((len(ims)+c-1)//c)))
for k,im in enumerate(ims): S.paste(im.resize((w2,h2)),((k%c)*w2,(k//c)*h2))
S.save(sys.argv[2]); print(len(ims),[f[-10:-4] for f in fs])
