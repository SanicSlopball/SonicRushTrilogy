import os, sys
"""native2d.py - Phase 2 (PHASE2_SINGLE_EMULATOR.md): the single-pass sprite list of one emulator, drawn for the whole view.

Worker block (SR_P2 + SR_P2_EXPORT, hdr[30] bit 3): u32 on, u32 n, n x entry (s32 x, s32 y = view px of the entry's top-left; u16 attr0,
attr1, attr2, pad; u32 engine 0 = A / 1 = B), u32 DISPCNT A, B, OBJ palettes A, B (512 B each), u32 n changed 4 KB OBJ VRAM blocks +
(u32 index, 4096 B): 0-63 engine A (256 KB), 64-95 engine B (128 KB). The VRAM copy is kept per process.
draw() (C helper in native/srfast, numpy fallback) returns the sprite layer in the workers' capture format (compose's objv): 0x80000000 | priority << 24 | 6-bit colour expanded to
8 bits (r | g << 8 | b << 16) | semi-transparent 0x20000000 | palette low 3 bits << 26.
"""
import struct
import numpy as np

ENT = np.dtype([('x', '<i4'), ('y', '<i4'), ('a0', '<u2'), ('a1', '<u2'), ('a2', '<u2'), ('pad', '<u2'), ('eng', '<u4'), ('aff', '<i2', (4,))])
SIZES = {0: [(8, 8), (16, 16), (32, 32), (64, 64)], 1: [(16, 8), (32, 8), (32, 16), (64, 32)], 2: [(8, 16), (8, 32), (16, 32), (32, 64)]}
_VRAM = np.zeros(0x60000, np.uint8)
_SZT = np.array([SIZES[sh][k] if sh in SIZES else (-1, -1) for sh in range(4) for k in range(4)], np.int32)
def sizes_of(a0, a1):
    """m165: (n, 2) int32 sprite sizes (w, h) from attr0 / attr1, as [SIZES[a0 >> 14][a1 >> 14] ...] (shape 3 raises KeyError, as the dict did)."""
    i_ = (np.asarray(a0).astype(np.int32) >> 14) * 4 + (np.asarray(a1).astype(np.int32) >> 14)
    r_ = _SZT[i_]
    if len(r_) and (r_[:, 0] < 0).any(): raise KeyError(3)
    return r_.reshape(-1, 2)

def read_block(rd):
    on, n = struct.unpack('<II', rd(8)); e = np.frombuffer(rd(n * ENT.itemsize), ENT).copy() if n else np.zeros(0, ENT)
    dca, dcb = struct.unpack('<II', rd(8)); pa = np.frombuffer(rd(512), np.uint16).copy(); pb = np.frombuffer(rd(512), np.uint16).copy()
    nv = struct.unpack('<I', rd(4))[0]; pv = np.frombuffer(rd(nv * 32), np.uint16).copy() if nv else np.zeros(16, np.uint16)   # m190: virtual OBJ palettes (entry pad >> 8 = k + 1)
    l2 = struct.unpack('<hh', rd(4)); qa = np.frombuffer(rd(512), np.uint16).copy(); qb = np.frombuffer(rd(512), np.uint16).copy()   # m275: palettes below a mid-frame change (line per engine, -1: none)
    nd = struct.unpack('<I', rd(4))[0]
    for _ in range(nd):
        b = struct.unpack('<I', rd(4))[0]; d = rd(4096)
        if b < 96: _VRAM[b * 4096:(b + 1) * 4096] = np.frombuffer(d, np.uint8)
    lv = None
    if os.environ.get('SR_MKDBG') and len(e): print('MK', len(e), hex(int(e['eng'].max())), file=sys.stderr)
    if len(e):
        mk = e['eng'] == 0xFFFF0C00
        if mk.any(): j = int(np.flatnonzero(mk)[-1]); lv = (int(e['x'][j]), int(e['y'][j])); e = e[~mk]   # m212: marker entry = the view engine A's list was built with
    return {'on': on, 'ents': e, 'dc': (dca, dcb), 'pal': (pa, pb, pv), 'pal2': ((qa, qb), l2), 'vram': _VRAM.copy(), 'lview': lv}   # m138: this frame's VRAM with the block (read on the receiving thread while compose draws an older frame)

def _cap_colour(c):
    """BGR555 -> the capture format's colour bits (6-bit channels as the worker sends them)."""
    c = c.astype(np.uint32); x8 = lambda v: (v << 2) | (v >> 4)
    r = (c & 0x1F) << 1; g = ((c & 0x3E0) >> 4) | ((c & 0x8000) >> 15); b = (c & 0x7C00) >> 9
    return x8(r) | (x8(g) << 8) | (x8(b) << 16)

def is_hud(a0, a2):
    """The HUD rule of the workers' capture (Addendum 63): 4 bpp, palette 1, priority 0."""
    return ((a2 >> 10) & 3) == 0 and (a2 >> 12) == 1 and not (a0 & 0x2000)

_LIB = [None]
def _lib():
    if _LIB[0] is None:
        import ctypes, os, sys
        _LIB[0] = False
        if not os.environ.get('SR_NO_NATIVE'):
            p_ = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'native', 'srfast.dll' if sys.platform == 'win32' else 'srfast.so')
            try:
                L = ctypes.CDLL(p_); f = L.sr_draw_sprites; f.restype = ctypes.c_int
                f.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
                _LIB[0] = f
            except Exception as e: print('native2d: C sprite drawer not available (%s); numpy' % e, file=sys.stderr)
    return _LIB[0]

_COLC = [None, None]
def _cols(pal):
    """m165: both engines' capture colours, cached on the palette tuple (the same object for every draw of one block)."""
    if _COLC[0] is not pal: _COLC[0] = pal; _COLC[1] = np.ascontiguousarray(np.concatenate([_cap_colour(p) for p in pal]).astype(np.uint32))
    return _COLC[1]
def draw(blk, W, H, skip_hud=True, out=None, hud=(1, 1, True), mark_hud=False, crop=None):
    """hud: the game's HUD rule (priority 0, palette lo..hi, 4 bpp only): Rush (1, 1, True), Rush Adventure (0, 2, False), Colors (0, 3, False).
    crop (m165, C drawer): (x0, y0, w, h) draws only that part of the W x H view (entries shifted; the same pixels as a crop of the full draw)."""
    f = _lib(); vr_ = blk.get('vram', _VRAM)
    if f and crop is not None:
        x0_, y0_, W, H = crop; en_ = np.array(blk['ents'], copy=True); en_['x'] -= x0_; en_['y'] -= y0_; blk = dict(blk, ents=en_)
    elif crop is not None:
        o_, st_ = draw(blk, W, H, skip_hud, None, hud, mark_hud); x0_, y0_, w_, h_ = crop; return np.ascontiguousarray(o_[y0_:y0_ + h_, x0_:x0_ + w_]), st_
    if f:                                                                # C: same rules, ~0.2 ms per frame
        out = np.empty((H, W), np.uint32) if out is None else out; pr = np.empty((H, W), np.uint8)
        e = np.ascontiguousarray(blk['ents']); cols = _cols(blk['pal'])
        dc = np.array(blk['dc'], np.uint32); n = f(e.ctypes.data, len(e), vr_.ctypes.data, cols.ctypes.data, dc.ctypes.data, (0x10000 | hud[0] | (hud[1] << 8) | (0x20000 if hud[2] else 0) | (0x40000 if mark_hud else 0)) if (skip_hud or mark_hud) else 0, out.ctypes.data, pr.ctypes.data, W, H)
        return out, {'n': n}
    out = np.zeros((H, W), np.uint32) if out is None else out; out[:] = 0
    pr = np.full((H, W), 9, np.int8); stats = {'n': 0, 'affine': 0, 'skipped': 0}
    pals = [_cap_colour(p) for p in blk['pal']]
    ents = blk['ents']
    order = list(np.flatnonzero((ents['eng'] & 0xFF) == 1)[::-1]) + list(np.flatnonzero((ents['eng'] & 0xFF) == 0)[::-1])   # last entry first; engine A over B
    for k in order:
        e = ents[k]; a0, a1, a2 = int(e['a0']), int(e['a1']), int(e['a2'])
        if (a0 & 0x300) == 0x200: continue
        mode = (a0 >> 10) & 3; shape = a0 >> 14
        if shape == 3 or mode >= 2: stats['skipped'] += 1; continue   # (OBJ window / bitmap sprites: not used by stage sprites so far)
        hud_ = (skip_hud or mark_hud) and ((a2 >> 10) & 3) == 0 and mode != 1 and hud[0] <= (a2 >> 12) <= hud[1] and not ((a0 & 0x2000) and hud[2])
        if hud_ and not mark_hud: continue
        eng = int(e['eng']) & 1; dc = blk['dc'][eng]
        if not (dc & 0x1000): continue
        vb = 0 if eng == 0 else 0x40000; vl = 0x40000 if eng == 0 else 0x20000
        w, h = SIZES[shape][a1 >> 14]; aff = bool(a0 & 0x100); prio = (a2 >> 10) & 3; palno = a2 >> 12; c256 = bool(a0 & 0x2000)
        stats['n'] += 1; stats['affine'] += aff
        hf = (not aff) and bool(a1 & 0x1000); vf = (not aff) and bool(a1 & 0x2000)
        X, Y = int(e['x']), int(e['y']); bw, bh = (2 * w, 2 * h) if (aff and (a0 & 0x200)) else (w, h)
        x0, x1, y0, y1 = max(0, X), min(W, X + bw), max(0, Y), min(H, Y + bh)
        if x1 <= x0 or y1 <= y0: continue
        yy, xx = np.mgrid[y0 - Y:y1 - Y, x0 - X:x1 - X]
        if aff:
            pa, pb, pc, pd = (int(v) for v in e['aff']); dx = xx - bw // 2; dy = yy - bh // 2
            sx = ((pa * dx + pb * dy) >> 8) + w // 2; sy = ((pc * dx + pd * dy) >> 8) + h // 2; inside = (sx >= 0) & (sx < w) & (sy >= 0) & (sy < h)
            sx = np.clip(sx, 0, w - 1); sy = np.clip(sy, 0, h - 1)
        else:
            sx = (w - 1 - xx) if hf else xx; sy = (h - 1 - yy) if vf else yy; inside = True
        tile = (a2 & 0x3FF) | (0 if eng else ((int(e['eng']) >> 10) & 3) << 10)   # m191: tile high bits (sprite graphics beyond 64 KB)
        if dc & 0x10:
            base = tile * (32 << ((dc >> 20) & 3)); tidx = (sy // 8) * (w // 8) + (sx // 8)
            addr = base + tidx * 64 + (sy % 8) * 8 + (sx % 8) if c256 else base + tidx * 32 + (sy % 8) * 4 + (sx % 8) // 2
        else:
            addr = (tile & ~1) * 32 + ((sy // 8) * 32 + (sx // 8) * 2) * 32 + (sy % 8) * 8 + (sx % 8) if c256 else tile * 32 + ((sy // 8) * 32 + (sx // 8)) * 32 + (sy % 8) * 4 + (sx % 8) // 2
        b = vr_[vb + addr % vl]; idx = b if c256 else np.where(sx % 2, b >> 4, b & 15)
        idx = idx.astype(np.int32); op = (idx != 0) & inside
        vk = int(e['pad']) >> 8
        col = pals[2][(vk - 1) * 16 + idx] if (vk and not c256) else pals[eng][idx if c256 else palno * 16 + idx]
        sub = out[y0:y1, x0:x1]; sp = pr[y0:y1, x0:x1]; sel = op & (prio <= sp)
        v = np.uint32(0x80000000) | np.uint32(prio << 24) | col | (np.uint32(0x20000000) if mode == 1 else np.uint32(0)) | (np.uint32(0x40000000) if hud_ else np.uint32(0))
        if not c256: v = v | np.uint32((palno & 7) << 26)
        sub[sel] = v[sel]; sp[sel] = prio
    return out, stats

_LIBA = [None]
def draw_art(blk, W, H, xk=340, x0=0, hud=(0, 3, False), mark_hud=True, artx=None):
    """m292: the sprite list at Colors' art resolution (see sr_draw_sprites_art): W x H art px, art column 0 = screen column x0 * 256 / xk.
    Same output format as draw(). Returns None without the C helper."""
    if _LIBA[0] is None:
        _LIBA[0] = False
        try:
            import ctypes
            L = ctypes.CDLL(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'native', 'srfast.dll' if sys.platform == 'win32' else 'srfast.so'))
            f = L.sr_draw_sprites_art; f.restype = ctypes.c_int
            f.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p] + [ctypes.c_int] * 4 + [ctypes.c_void_p]
            _LIBA[0] = f
        except Exception as e: print('native2d: art sprite drawer not available (%s)' % e, file=sys.stderr)
    f = _LIBA[0]
    if not f: return None
    vr_ = blk.get('vram', _VRAM); out = np.empty((H, W), np.uint32); pr = np.empty((H, W), np.uint8)
    e = np.ascontiguousarray(blk['ents']); cols = _cols(blk['pal']); dc = np.array(blk['dc'], np.uint32)
    ax_ = None if artx is None else np.ascontiguousarray(artx, np.uint8)
    f(e.ctypes.data, len(e), vr_.ctypes.data, cols.ctypes.data, dc.ctypes.data, (0x10000 | hud[0] | (hud[1] << 8) | (0x20000 if hud[2] else 0) | (0x40000 if mark_hud else 0)), out.ctypes.data, pr.ctypes.data, W, H, int(xk), int(x0), None if ax_ is None else ax_.ctypes.data)
    return out
