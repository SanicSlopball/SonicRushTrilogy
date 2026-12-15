import sys, glob
from PIL import Image
d=sys.argv[1]; fs=sorted(glob.glob(d+'/d*.png')); tiles=[Image.open(f).crop((0,0,512,192)) for f in fs]
W=512; sheet=Image.new('RGB',(W*2,192*((len(tiles)+1)//2)))
for k,t in enumerate(tiles): sheet.paste(t,((k%2)*W,(k//2)*192))
sheet.save(sys.argv[2])
