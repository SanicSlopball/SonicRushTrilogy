"""sheet2.py DIR GLOB COLS SCALE OUT: contact sheet of matching frames (file name label on each tile)."""
import sys, glob
from PIL import Image, ImageDraw
d, pat, cols, sc, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
fs = sorted(glob.glob(d + '/' + pat)); ims = [Image.open(f).convert('RGB') for f in fs]
if not ims: sys.exit('no files')
w, h = int(ims[0].width * sc), int(ims[0].height * sc); rows = (len(ims) + cols - 1) // cols
sh = Image.new('RGB', (w * cols, h * rows)); dr = ImageDraw.Draw(sh)
for k, (f, im) in enumerate(zip(fs, ims)):
    x, y = (k % cols) * w, (k // cols) * h; sh.paste(im.resize((w, h), Image.NEAREST), (x, y)); dr.text((x + 3, y + 3), f.split('/')[-1], fill=(255, 0, 255))
sh.save(out); print(out, sh.size)
