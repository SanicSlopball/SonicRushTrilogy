"""make_clip.py ROM clipdir out.mp4 [--stage z11] [--width 683] [--step 2]
clipdir must contain full.bin, d3.bin, obj.bin written by run_passes.sh"""
import sys, argparse, subprocess, os, tempfile
import numpy as np
from PIL import Image
import sr_play as p, sr_widescreen_viewer as v
ap = argparse.ArgumentParser(); ap.add_argument('rom'); ap.add_argument('clipdir'); ap.add_argument('out')
ap.add_argument('--stage', default='z11'); ap.add_argument('--width', type=int, default=683); ap.add_argument('--step', type=int, default=2)
ap.add_argument('--frames', type=int, default=0, help='limit number of output frames (0 = all)')
a = ap.parse_args()
st = v.Stage(v.Rom(a.rom), a.stage)
H, _ = p.load(os.path.join(a.clipdir, 'full.bin')); _, D3 = p.load(os.path.join(a.clipdir, 'd3.bin')); _, OB = p.load(os.path.join(a.clipdir, 'obj.bin'))
idx = list(range(2, len(H), a.step)); idx = idx[:a.frames] if a.frames else idx
tmp = tempfile.mkdtemp()
for k, i in enumerate(idx):
    Image.fromarray(p.compose(st, p.cam_for(H, i), D3[i], OB[i], a.width, 384)).save(f'{tmp}/f{k:05d}.png')
subprocess.check_call(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(60 // a.step), '-i', f'{tmp}/f%05d.png',
                       '-vf', f'pad=ceil(iw/2)*2:384:0:0:black', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', a.out])
print('wrote', a.out, len(idx), 'frames')
