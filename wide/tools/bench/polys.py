"""polys.py rec.pkl IDX: list the exported 3D polygons of one recorded frame (id, alpha, mode, texture, view box)."""
import sys, pickle, struct, numpy as np
rec = pickle.load(open(sys.argv[1], 'rb')); r = rec['recs'][int(sys.argv[2])]; p0 = r['passes'][0]; b = p0['w3d']; h = p0['hdr']
ox = (rec['width'] - 256) // 2; r0 = int(h[27])
print('frame', r['f'], 'n', b['n'], 'player view pos approx', 'hdr20/21', h[20] // 256, h[21] // 256, 'super', h[26])
PS = 124; rows = []
for i in range(b['n']):
    d = b['polys'][i * PS:(i + 1) * PS]
    attr, tp, tpal = struct.unpack_from('<3I', d, 0); vp = struct.unpack_from('<4H', d, 12); nv, fl = d[20], d[21]
    xs, ys = [], []
    for k in range(nv):
        x, y, z, w = struct.unpack_from('<4i', d, 28 + 24 * k)
        if w <= 0: continue
        xs.append(vp[0] + (x / w + 1) * vp[2] * 0.5 + ox); ys.append(vp[1] + (1 - y / w) * vp[3] * 0.5 + r0)
    if not xs: continue
    rows.append((i, (attr >> 24) & 63, (attr >> 16) & 31, (attr >> 4) & 3, fl, (tp & 0xFFFF) << 3, (tp >> 26) & 7, tpal, int(min(xs)), int(max(xs)), int(min(ys)), int(max(ys))))
for rr in rows: print('poly %4d id %2d alpha %2d mode %d fl %3d tex %6x fmt %d pal %4x  x %4d..%4d  y %4d..%4d' % rr)
