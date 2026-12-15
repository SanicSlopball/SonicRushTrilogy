"""Phase 2: read the worker's sprite capture (SR_P2_LOG) and draw the captured sprites (DS OBJ rules, engine A VRAM) into a view-sized layer."""
import numpy as np, struct
ENT = np.dtype([('x', '<i4'), ('y', '<i4'), ('a0', '<u2'), ('a1', '<u2'), ('a2', '<u2'), ('pad', '<u2'), ('mgr', '<u4'), ('aff', '<i2', (4,))])
SIZES = {0: [(8, 8), (16, 16), (32, 32), (64, 64)], 1: [(16, 8), (32, 8), (32, 16), (64, 32)], 2: [(8, 16), (8, 32), (16, 32), (32, 64)]}

def read(path):
    out = {}; d = open(path, 'rb').read(); p = 0
    while p + 12 <= len(d):
        f, on, n = struct.unpack_from('<iII', d, p); p += 12
        e = np.frombuffer(d, ENT, n, p); p += n * ENT.itemsize
        hv, = struct.unpack_from('<I', d, p); p += 4; v = None
        if hv:
            dc, = struct.unpack_from('<I', d, p); p += 4
            vram = np.frombuffer(d, np.uint8, 0x40000, p); p += 0x40000
            pal = np.frombuffer(d, np.uint16, 256, p); p += 512
            oam = np.frombuffer(d, np.uint16, 512, p); p += 0x400
            dcb, = struct.unpack_from('<I', d, p); p += 4
            vramb = np.frombuffer(d, np.uint8, 0x20000, p); p += 0x20000
            palb = np.frombuffer(d, np.uint16, 256, p); p += 512
            v = {'A': (dc, vram, pal, oam), 'B': (dcb, vramb, palb, None)}
        out[f] = (on, e.copy(), v)
    return out

def bgr555(c):
    c = c.astype(np.uint32); r = (c & 31) << 3; g = ((c >> 5) & 31) << 3; b = ((c >> 10) & 31) << 3
    return np.stack([r | (r >> 5), g | (g >> 5), b | (b >> 5)], -1).astype(np.uint8)

def draw(ents, v, W, H, skip_hud=True, engine_of=None):
    """Returns (rgb HxWx3, mask HxW, prio HxW). Normal and semi-transparent sprites, 4/8 bpp, 1D/2D mapping, flips. Affine: drawn
    unrotated (size from attr; double-size doubles the box) - counted separately."""
    rgb = np.zeros((H, W, 3), np.uint8); m = np.zeros((H, W), bool); pr = np.full((H, W), 9, np.int8)
    stats = {'n': 0, 'affine': 0, 'win': 0, 'bmp': 0, 'hud': 0}
    for e in ents[::-1]:                                   # entry 0 is drawn on top: paint from the last
        a0, a1, a2 = int(e['a0']), int(e['a1']), int(e['a2'])
        if (a0 & 0x300) == 0x200: continue
        eng = engine_of(int(e['mgr'])) if engine_of else 'A'; dc, vram, pal, _ = v[eng]
        oned = bool(dc & 0x10); bnd = 32 << ((dc >> 20) & 3); palc = bgr555(pal)
        mode = (a0 >> 10) & 3; shape = a0 >> 14; size = a1 >> 14
        if shape == 3: continue
        w, h = SIZES[shape][size]; aff = bool(a0 & 0x100); prio = (a2 >> 10) & 3; palno = a2 >> 12; c256 = bool(a0 & 0x2000)
        if skip_hud and prio == 0 and palno == 1 and not c256: stats['hud'] += 1; continue
        if mode == 2: stats['win'] += 1; continue
        if mode == 3: stats['bmp'] += 1; continue
        stats['n'] += 1; stats['affine'] += aff
        hf = (not aff) and bool(a1 & 0x1000); vf = (not aff) and bool(a1 & 0x2000)
        tile = a2 & 0x3FF; tw = w // 8
        yy, xx = np.mgrid[0:h, 0:w]
        sx = (w - 1 - xx) if hf else xx; sy = (h - 1 - yy) if vf else yy
        if oned:
            base = tile * bnd; tidx = (sy // 8) * tw + (sx // 8)
            if c256: addr = base + tidx * 64 + (sy % 8) * 8 + (sx % 8)
            else: addr = base + tidx * 32 + (sy % 8) * 4 + (sx % 8) // 2
        else:
            if c256: addr = (tile & ~1) * 32 + ((sy // 8) * 32 + (sx // 8) * 2) * 32 + (sy % 8) * 8 + (sx % 8)
            else: addr = tile * 32 + ((sy // 8) * 32 + (sx // 8)) * 32 + (sy % 8) * 4 + (sx % 8) // 2
        addr = addr % len(vram); b = vram[addr]
        idx = b if c256 else np.where(sx % 2, b >> 4, b & 15)
        op = idx != 0; col = palc[idx] if c256 else palc[palno * 16 + idx]
        X = int(e['x']); Y = int(e['y'])
        if aff and (a0 & 0x200): X += w // 2; Y += h // 2      # (double-size box: drawn at its centre, unrotated)
        ty = Y + yy; tx = X + xx; k = op & (ty >= 0) & (ty < H) & (tx >= 0) & (tx < W)
        sel = k & (prio <= pr[ty.clip(0, H - 1), tx.clip(0, W - 1)])
        rgb[ty[sel], tx[sel]] = col[sel]; m[ty[sel], tx[sel]] = True; pr[ty[sel], tx[sel]] = prio
    return rgb, m, pr, stats
