"""make_clip2.py ROM clipdir out.mp4 [--stage z11] [--width 683] [--step 2] [--frames N]; clipdir from passes.sh"""
import argparse, subprocess, os, tempfile
from PIL import Image
import sr_play as p, sr_play2 as q, sr_widescreen_viewer as v
ap = argparse.ArgumentParser(); ap.add_argument('rom'); ap.add_argument('clipdir'); ap.add_argument('out')
ap.add_argument('--stage', default='z11'); ap.add_argument('--width', type=int, default=683); ap.add_argument('--step', type=int, default=2)
ap.add_argument('--frames', type=int, default=0); ap.add_argument('--stills', default='')
a = ap.parse_args(); st = v.Stage(v.Rom(a.rom), a.stage); T = {-256: 'm256', 0: 'p0', 256: 'p256'}
H, _ = p.load(f'{a.clipdir}/full_p0.bin'); HD = {D: p.load(f'{a.clipdir}/full_{t}.bin')[0] for D, t in T.items()}
D3 = {D: p.load(f'{a.clipdir}/d3_{t}.bin')[1] for D, t in T.items()}; OB = {D: p.load(f'{a.clipdir}/obj_{t}.bin')[1] for D, t in T.items()}
idx = list(range(2, len(H), a.step)); idx = idx[:a.frames] if a.frames else idx
tmp = tempfile.mkdtemp()
for k, i in enumerate(idx):
    offs = {D: (None if abs(HD[D][i,2]-H[i,2]) > 256 else int(round((HD[D][i,1]-H[i,1]) / 256.0))) for D in T}; offs[0] = 0
    img = Image.fromarray(q.compose(st, p.cam_for(H, i), {D: D3[D][i] for D in T}, {D: OB[D][i] for D in T}, a.width, 384, offs))
    img.save(f'{tmp}/f{k:05d}.png')
    if a.stills and k == len(idx) // 2: img.save(a.stills)
subprocess.check_call(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(60 // a.step), '-i', f'{tmp}/f%05d.png', '-vf', 'pad=ceil(iw/2)*2:384:0:0:black', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-crf', '20', a.out])
print('wrote', a.out, len(idx))
