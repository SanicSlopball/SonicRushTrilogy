#!/usr/bin/env python3
"""wideplay.py - live widescreen Sonic Rush: 3 hooked emulator workers (camera shifted -256/0/+256 at DRAW readers only)
+ exact-priority compositor on a continuous canvas. Usage:
  python3 wideplay.py ROM --exe melonDS/wideworker                       # interactive (pygame window)
  python3 wideplay.py ROM --exe ... --script script2.txt --frames 300 --out out_dir [--from 1500] [--check]   # headless
Keys: arrows, Z=A, X=B, Enter=Start, RShift=Select, A/S=L/R, F12=screenshot, Esc=quit."""
import argparse, os, re, struct, sys, time
from collections import deque
import numpy as np
import scipy.ndimage as nd
import sr_widescreen_viewer as v
import workerlib as wl
import inputs as inp

class StageAssets:
    def __init__(self, rom, name):
        self.name = name; self.st = v.Stage(rom, name)
        _c, _t, _p, _l = v.stage_parts(rom, name)
        tiles = np.frombuffer(_t, np.uint8).reshape(1024, 8, 8); pal = v.bgr555(np.frombuffer(_p, '<u2'))
        e = (self.st.cells.reshape(-1, 8, 8).astype(np.int32))                      # (N cells, 8 ty, 8 tx) entries... see below
        ents = self.st.cells.reshape(-1, 64).astype(np.int32)
        N = len(ents); t = tiles[ents & 0x3ff]                                     # (N,64,8,8) [tile][py][px]
        hf = (ents & 0x400) != 0; vf = (ents & 0x800) != 0
        t = np.where(hf[..., None, None], t[..., :, ::-1], t); t = np.where(vf[..., None, None], t[..., ::-1, :], t)
        t = t.reshape(N, 8, 8, 8, 8).transpose(0, 1, 3, 2, 4).reshape(N, 64, 64)  # (N, y, x) palette indices
        self.cell_rgb = pal[t].astype(np.uint8); self.cell_mask = t != 0
        self.cell_idx = t.astype(np.uint8); self.terpal = np.frombuffer(_p, '<u2').astype(np.int32) & 0x7FFF   # Addendum 100: palette indices, for live-palette recolouring (SRA water)
        self.cell_rgb[~self.cell_mask] = 0
        self.layers = {k: np.asarray(L, np.int32) for k, L in self.st.layers.items()}; self.bg = self.st.bg; self.bg_idx = getattr(self.st, 'bg_idx', None)
        self.bgpal = None                                                             # backdrop's ROM palette (BGR555) = the DS standard BG palette when untinted
        try:
            import struct as _st; b = v.load_narc_any(rom.read(f'narc/{name}_eve.narc'))[3]
            if b[:4] == b'BBG\0': size, oa, ob, oc = _st.unpack_from('<4I', b, 4); self.bgpal = np.frombuffer(v.bcomp(b[oc:size]), '<u2').astype(np.int32) & 0x7FFF
        except Exception: pass
        if self.bgpal is None and name[:1] == 'z' and v.Rom.__name__ and getattr(rom, 'd', b'')[12:15] in (b'A3Y', b'BXS'):   # Addendum 80: SRA: the terrain palette is the reference for the underwater tint
            try:                                                                    # Addendum 80: SRA: the live standard BG palette = the backdrop file's palette (as Rush)
                import struct as _st; bn_ = f'bg/{name}.bbg' if f'bg/{name}.bbg' in rom.files else f'bg/{name[:2]}1.bbg'; b = rom.read(bn_); size, oa, ob, oc = _st.unpack_from('<4I', b, 4)
                self.bgpal = np.frombuffer(v.bcomp(b[oc:size]), '<u2').astype(np.int32) & 0x7FFF
            except Exception: pass
    def layer(self, key, x0, y0, W, H):
        L = self.layers[key]; gx0, gy0 = x0 // 64, y0 // 64; gx1, gy1 = (x0 + W - 1) // 64, (y0 + H - 1) // 64
        ids = np.zeros((gy1 - gy0 + 1, gx1 - gx0 + 1), np.int32)
        ys = np.arange(gy0, gy1 + 1); xs = np.arange(gx0, gx1 + 1)
        okY = (ys >= 0) & (ys < L.shape[0]); okX = (xs >= 0) & (xs < L.shape[1])
        ids[np.ix_(okY, okX)] = L[np.ix_(ys[okY], xs[okX])]
        ids = np.where(ids < len(self.cell_rgb), ids, 0)
        rgb = self.cell_rgb[ids].transpose(0, 2, 1, 3, 4).reshape(ids.shape[0] * 64, ids.shape[1] * 64, 3)
        m = self.cell_mask[ids].transpose(0, 2, 1, 3).reshape(ids.shape[0] * 64, ids.shape[1] * 64)
        ox, oy = x0 - gx0 * 64, y0 - gy0 * 64
        return rgb[oy:oy + H, ox:ox + W], m[oy:oy + H, ox:ox + W]
    def layer_idx(self, key, x0, y0, W, H):
        """Addendum 100: like layer(), the palette indices (uint8)."""
        L = self.layers[key]; gx0, gy0 = x0 // 64, y0 // 64; gx1, gy1 = (x0 + W - 1) // 64, (y0 + H - 1) // 64
        ids = np.zeros((gy1 - gy0 + 1, gx1 - gx0 + 1), np.int32)
        ys = np.arange(gy0, gy1 + 1); xs = np.arange(gx0, gx1 + 1)
        okY = (ys >= 0) & (ys < L.shape[0]); okX = (xs >= 0) & (xs < L.shape[1])
        ids[np.ix_(okY, okX)] = L[np.ix_(ys[okY], xs[okX])]
        ids = np.where(ids < len(self.cell_idx), ids, 0)
        ix = self.cell_idx[ids].transpose(0, 2, 1, 3).reshape(ids.shape[0] * 64, ids.shape[1] * 64)
        ox, oy = x0 - gx0 * 64, y0 - gy0 * 64
        return ix[oy:oy + H, ox:ox + W]
    def backdrop(self, bx, by, W, H):
        bh, bw = self.bg.shape[:2]; return self.bg[(np.arange(H) + by) % bh][:, (np.arange(W) + bx) % bw]

GPU_WANT = os.environ.get('SR_GPU', '1') != '0'; GPU_CHECK = bool(os.environ.get('SR_GPU_CHECK')); GPU_DIFF = []; _GP = {}
def gpu_painter(W, H):
    """GPU layer mixer for this canvas size, or None (SR_GPU=0, or no OpenGL 3.3 / moderngl): then the CPU paint_layers is used."""
    if not GPU_WANT: return None
    if (W, H) not in _GP:
        try:
            import gpucomp; _GP[(W, H)] = gpucomp.GPUPaint(W, H); print('GPU compositing on:', _GP[(W, H)].renderer, flush=True)
        except Exception as e:
            _GP[(W, H)] = None; print('GPU compositing unavailable (%s); using the CPU' % e, flush=True)
    return _GP[(W, H)]
ART_W, ART_H = 640, 360   # m292: Colors art-resolution view (16:9, exactly 3x 1080p / 6x 4K)
ART_MODE = [os.environ.get('SR_COL_ART', '1') != '0']
def native2d_art(blk, W, H, xk, x0):
    import native2d as _n2; return _n2.draw_art(blk, W, H, xk, x0, artx=blk.get('artx'))
BLEND = (16, 0)   # EVA, EVB (0..16) of the frame's alpha blend (Addendum 76)
def paint_layers(H, W, prio, layers, d3v, objv):
    """NDS priority compositing on a uint8 canvas, touching only the pixels each layer covers. layers: key -> (rgb, mask or None = opaque).
    Same rules as before: priority 3..0, at equal priority BG3 behind BG2 behind BG1, then BG0 (3D, 5-bit alpha), then sprites of that priority."""
    canvas = np.empty((H, W, 3), np.uint8)
    d3i = np.flatnonzero((d3v >> 24) & 31); obi = np.flatnonzero(objv >> 31)
    flat = canvas.reshape(-1, 3); first = True
    for p in (3, 2, 1, 0):
        for key in ('bg3', 'bg2', 'bg1'):
            if prio[key] == p:
                rgb, m = layers[key]
                if m is None: canvas[...] = rgb; first = False
                else:
                    if first: canvas[...] = 0; first = False
                    np.copyto(canvas, rgb, where=m[..., None])
        if first: canvas[...] = 0; first = False
        if prio['bg0'] == p and len(d3i):
            v = d3v.reshape(-1)[d3i]; af = ((v >> 24) & 31).astype(np.int32)[:, None]
            src = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], 1).astype(np.int32)
            flat[d3i] = ((af * src + (31 - af) * flat[d3i].astype(np.int32)) // 31).astype(np.uint8)
        if len(obi):
            v = objv.reshape(-1)[obi]; sel = ((v >> 24) & 3) == p
            if sel.any():
                v = v[sel]; ix_ = obi[sel]; src_ = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], 1).astype(np.int32)
                semi_ = ((v >> 29) & 1).astype(bool)
                if semi_.any():                                                  # Addendum 76: semi-transparent sprites (SRA water) alpha-blend with the layers below
                    ea_, eb_ = BLEND; src_[semi_] = np.minimum(255, (ea_ * src_[semi_] + eb_ * flat[ix_[semi_]].astype(np.int32)) // 16)
                flat[ix_] = src_.astype(np.uint8)
    return canvas

# Burning Blaze: ramp from the final-boss model's palette (mod/e_blz.nsbmd), by brightness: coat purples -> deep reds, fur lavenders -> pink-reds (Addendum 55)
BLAZE_RAMP = np.array([(0.10, 115, 0, 0), (0.25, 189, 8, 0), (0.38, 246, 0, 0), (0.50, 246, 65, 65), (0.62, 246, 106, 106), (0.74, 246, 131, 131), (0.88, 255, 189, 189), (1.00, 255, 222, 222)])
def paint_layers_under(H, W, prio, layers, objv):
    """Addendum 139: paint_layers without the 3D layer, plus the mask of pixels where an opaque 3D pixel would be the top layer
    (same rules as gpucomp's umode 1): replaces the two extra paints (no 3D / opaque probe 3D) of the native full-resolution frame."""
    canvas = np.empty((H, W, 3), np.uint8); cov = np.zeros((H, W), bool); obi = np.flatnonzero(objv >> 31)
    flat = canvas.reshape(-1, 3); cf = cov.reshape(-1); first = True
    for p in (3, 2, 1, 0):
        for key in ('bg3', 'bg2', 'bg1'):
            if prio[key] == p:
                rgb, m = layers[key]
                if m is None: canvas[...] = rgb; first = False; cov[...] = False
                else:
                    if first: canvas[...] = 0; first = False
                    np.copyto(canvas, rgb, where=m[..., None]); cov[m] = False
        if first: canvas[...] = 0; first = False
        if prio['bg0'] == p: cov[...] = True
        if len(obi):
            v = objv.reshape(-1)[obi]; sel = ((v >> 24) & 3) == p
            if sel.any():
                v = v[sel]; ix_ = obi[sel]; src_ = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], 1).astype(np.int32)
                semi_ = ((v >> 29) & 1).astype(bool)
                if semi_.any(): ea_, eb_ = BLEND; src_[semi_] = np.minimum(255, (ea_ * src_[semi_] + eb_ * flat[ix_[semi_]].astype(np.int32)) // 16)
                flat[ix_] = src_.astype(np.uint8); cf[ix_] = False
    return canvas, cov
def blaze_recolor(d3v, sel=None, wide=False):
    i = np.flatnonzero(((d3v >> 24) & 31) if sel is None else sel)
    if not len(i): return d3v
    v = d3v.reshape(-1)[i]; r = (v & 255).astype(np.int32); g = ((v >> 8) & 255).astype(np.int32); b = ((v >> 16) & 255).astype(np.int32)
    pur = (b > g + 25) & (r > g + 10)                                                    # purple / lavender (coat, fur); gold, white, skin untouched
    if wide: pur |= (b > g + 15) & (r > g) & (b + 40 > r)                      # Addendum 88: player pixels only: dim/blue-lit purples too
    if not pur.any(): return d3v
    L = np.clip((r + g + b)[pur] / (3 * 255.0) * 1.25, 0, 1)
    nr = np.interp(L, BLAZE_RAMP[:, 0], BLAZE_RAMP[:, 1]); ng = np.interp(L, BLAZE_RAMP[:, 0], BLAZE_RAMP[:, 2]); nb = np.interp(L, BLAZE_RAMP[:, 0], BLAZE_RAMP[:, 3])
    out = d3v.copy().reshape(-1); vv = v[pur]
    out[i[pur]] = (vv & 0xFF000000) | (nb.astype(np.uint32) << 16) | (ng.astype(np.uint32) << 8) | nr.astype(np.uint32)
    return out.reshape(d3v.shape)
# Super Sonic: ramp from the final-boss model's palette (mod/e_son.nsbmd), by brightness (Addendum 55)
SONIC_RAMP = np.array([(0.00, 120, 104, 40), (0.20, 164, 148, 65), (0.40, 197, 172, 41), (0.58, 222, 197, 41), (0.72, 238, 205, 20), (0.86, 246, 213, 8), (1.00, 255, 232, 96)])
def super_recolor(d3v, sel=None, gain=1.35, wide=False):
    """Super Sonic: map the model's blue pixels (blue clearly dominant) to a gold ramp by brightness; other colours (eyes, skin, shoes,
    other 3D objects) are kept. Works on packed layer values (alpha in bits 24-28 kept)."""
    i = np.flatnonzero(((d3v >> 24) & 31) if sel is None else sel)
    if not len(i): return d3v
    v = d3v.reshape(-1)[i]; r = (v & 255).astype(np.int32); g = ((v >> 8) & 255).astype(np.int32); b = ((v >> 16) & 255).astype(np.int32)
    blue = (b > r + 40) & (b > g + 20)
    if wide: blue |= (b > g + 5) & (b + 30 > r) & (r < 200)                    # Addendum 88: only on the player's own pixels: dark/purple-lit blues too (SRA forests light
    if not blue.any(): return d3v                                               # the model purple; the strict test left purple speckles on the gold ball). Shoes/skin/eyes still fail
    L = np.clip((r + g + b)[blue] / (3 * 200.0) * gain, 0, 1)
    nr = np.interp(L, SONIC_RAMP[:, 0], SONIC_RAMP[:, 1]); ng = np.interp(L, SONIC_RAMP[:, 0], SONIC_RAMP[:, 2]); nb = np.interp(L, SONIC_RAMP[:, 0], SONIC_RAMP[:, 3])
    out = d3v.copy().reshape(-1); vv = v[blue]
    out[i[blue]] = (vv & 0xFF000000) | (nb.astype(np.uint32) << 16) | (ng.astype(np.uint32) << 8) | nr.astype(np.uint32)
    if wide and not os.environ.get('SR_SUPER_GREENEYES'):                   # Addendum 111: Super Sonic's eyes are red (player pixels only, as Addendum 103)
        eye = ((g > r + 50) & (g > b + 40) | (g > r + 100) & (g + 6 > b)) & ~blue   # m140: Rush 1's eyes are teal / cyan-green (24,197,180), (52,255,255) at full resolution: red too
        if eye.any(): ve_ = v[eye]; out[i[eye]] = (ve_ & 0xFF000000) | np.clip(g[eye] * 1.2, 0, 255).astype(np.uint32)
    return out.reshape(d3v.shape)

# Addendum 103: Super Sonic as the games' own final-battle model (Rush Adventure narc/pldm_66_00 tex_sons_*, Colors narc/player_ex): paired
# texel by texel with the normal model, fur blue (0,24,180) -> gold (246,205,0), the white highlight mix -> light gold (255,238,172), green eyes -> red.
# A lit fur pixel = a * white + c * fur blue (a = R / 255, c = (B - R) / 180, both carry the lighting); rebuilt as a * light gold + c * gold.
GOLD_T = np.array([246, 205, 0], np.float32); LGOLD_T = np.array([255, 238, 172], np.float32)
def super_recolor_tex(d3v, sel=None, gain=1.0, wide=False):
    i = np.flatnonzero(((d3v >> 24) & 31) if sel is None else sel)
    if not len(i): return d3v
    v = d3v.reshape(-1)[i]; r = (v & 255).astype(np.float32); g = ((v >> 8) & 255).astype(np.float32); b = ((v >> 16) & 255).astype(np.float32)
    blue = (b > r + 40) & (b > g + 20)
    grey = np.zeros_like(blue)
    if wide:
        blue |= (b > g + 5) & (b + 30 > r) & (r < 200)
        if not os.environ.get('SR_SUPER_OLDSHADE'):                           # Addendum 111: shaded white gloves / socks (bluish grey, e.g. 125,125,158) went khaki:
            grey = blue & (r > 48) & (np.abs(r - g) < 24) & (b < 1.5 * np.maximum(r, g)); blue &= ~grey   # keep them white (neutral grey)
    out = d3v.copy().reshape(-1)
    if blue.any():
        a_ = (r[blue] / 255.0)[:, None]; c_ = np.clip((b[blue] - r[blue]) / 180.0, 0, 1.3)[:, None]
        gt_ = GOLD_T if os.environ.get('SR_SUPER_OLDSHADE') else GOLD_T * np.concatenate([np.ones_like(c_), np.clip(c_, 0.05, 1) ** 0.35, np.ones_like(c_)], 1)   # darker fur leans orange
        n_ = np.clip(a_ * LGOLD_T + c_ * gt_, 0, 255).astype(np.uint32); vv = v[blue]               # (shadow / edge outline: brown-orange, not olive)
        out[i[blue]] = (vv & 0xFF000000) | (n_[:, 2] << 16) | (n_[:, 1] << 8) | n_[:, 0]
    if grey.any():
        m_ = ((r[grey] + g[grey] + b[grey]) / 3).astype(np.uint32); vv = v[grey]
        out[i[grey]] = (vv & 0xFF000000) | (m_ << 16) | (m_ << 8) | m_
    if wide:                                                                    # eyes (player pixels only: never grass)
        eye = (g > r + 50) & (g > b + 40) & ~blue
        if eye.any():
            nr_ = np.clip(g[eye] * 1.2, 0, 255).astype(np.uint32); vv = v[eye]
            out[i[eye]] = (vv & 0xFF000000) | nr_
    return out.reshape(d3v.shape)

OBJH = []
def _bbox(m, pad):
    """Addendum 94: bounding box of a mask's True pixels + pad (clipped), or None."""
    ys_, xs_ = np.nonzero(m)
    if not len(ys_): return None
    return max(0, ys_.min() - pad), min(m.shape[0], ys_.max() + pad + 1), max(0, xs_.min() - pad), min(m.shape[1], xs_.max() + pad + 1)
def _rgb_same(a, b):
    """m133: per-pixel equality of two (H, W, 3) uint8 pictures (fast form of ~(a != b).any(2))."""
    x_ = np.bitwise_xor(a, b); return (x_[..., 0] | x_[..., 1] | x_[..., 2]) == 0
def _box_any(m, pad):
    """m133: bounding box of a mask's True pixels + pad (clipped), or None (row/column any: no index arrays)."""
    r_ = np.flatnonzero(m.any(1))
    if not len(r_): return None
    c_ = np.flatnonzero(m[r_[0]:r_[-1] + 1].any(0))
    return max(0, r_[0] - pad), min(m.shape[0], r_[-1] + pad + 1), max(0, c_[0] - pad), min(m.shape[1], c_[-1] + pad + 1)
def _dilate_box(m, it):
    """m133: nd.binary_dilation(m, iterations=it) computed on the True pixels' box grown by it + 1 (same result)."""
    out_ = np.zeros_like(m); b_ = _box_any(m, it + 1)
    if b_ is not None: y0_, y1_, x0_, x1_ = b_; out_[y0_:y1_, x0_:x1_] = nd.binary_dilation(m[y0_:y1_, x0_:x1_], iterations=it)
    return out_
def _hud_tile_boxes(self, m_):
    """m165: the HUD elements' boxes (4 px tiles grown two tiles, labelled): ([(row slice, col slice)], [(y0, y1, x0, x1)]), cached on the
    tile mask (the same boxes as from the pixel mask: they depend on the tiles only; the per-pixel key missed every frame as the timer runs)."""
    hh_, ww_ = m_.shape; t_ = m_[:hh_ // 4 * 4, :ww_ // 4 * 4].reshape(hh_ // 4, 4, ww_ // 4, 4).any((1, 3))
    k_ = (t_.shape, np.packbits(t_).tobytes()); hc_ = self.__dict__.setdefault('_hudtb', {}); r_ = hc_.get(k_)
    if r_ is None:
        if len(hc_) > 64: hc_.clear()
        bx_ = _SRF.tile_boxes(m_) if (_SRF is not None and getattr(_SRF, 'has_tboxes', False) and not os.environ.get('SR_TBOX_PY')) else None
        if bx_ is None:
            lb_, _n = nd.label(nd.binary_dilation(t_, iterations=2)); bx_ = [(a_.start * 4, a_.stop * 4, b_.start * 4, b_.stop * 4) for a_, b_ in (q_ for q_ in nd.find_objects(lb_) if q_ is not None)]
        r_ = hc_[k_] = ([(slice(y0_, y1_), slice(x0_, x1_)) for y0_, y1_, x0_, x1_ in bx_], bx_)
    return r_
def _and_not_opaque(m, d3v):
    """m165: m & ~(3D alpha > 0), computed on m's box only (m is empty elsewhere): the same mask as with the full-view alpha test."""
    out_ = np.zeros_like(m); b_ = _box_any(m, 0)
    if b_ is not None: y0_, y1_, x0_, x1_ = b_; out_[y0_:y1_, x0_:x1_] = m[y0_:y1_, x0_:x1_] & ~(((d3v[y0_:y1_, x0_:x1_] >> 24) & 31) > 0)
    return out_
def _up2(img):
    """m165: np.repeat(np.repeat(img, 2, 0), 2, 1), columns first (the row repeat then copies whole rows: ~35 % faster, same array)."""
    return np.repeat(np.repeat(img, 2, 1), 2, 0)
_TRAILG = {}
def _stage_poly_super(r0):
    """m166 (user: the Super colour mask leaked onto nearby objects; blue patches came back on the body): in stages the Super / Burning
    Blaze colours are applied by the native renderer to the player's own polygons (polygon IDs 32-63: the player model in all three
    games' stage lists; everything else in a stage uses lower IDs), at 1x and full resolution alike, as the Rush 1 arenas do (m159).
    No screen-space blob, mask or dilation: nothing near the player can be tinted and every player pixel is covered. Returns the render
    flag (32) or 0 (not Super, native 3D off, no player polygons in the list: the old path). SR_SUPER_MASK=1: the old path always."""
    h = r0['hdr']; blk = r0.get('w3d')
    if not h[26] or blk is None or not NATIVE_USE or os.environ.get('SR_SUPER_MASK') or not hasattr(N3MOD_, 'set_super_ids'): return 0
    if len(h) > 31 and (h[31] & 1): return 0                                   # m174: the Super model itself is drawn (already coloured)
    c_ = r0.get('_spoly')
    if c_ is None:
        n_ = int(blk.get('n') or 0)
        if n_:
            P_ = np.frombuffer(blk['polys'], np.uint8, count=n_ * 124).reshape(n_, 124)
            c_ = bool((((P_[:, :4].copy().view(np.uint32)[:, 0] >> 24) & 63) >= 32).any())
        else: c_ = False
        r0['_spoly'] = c_
    if not c_: return 0
    try:
        fn_ = blaze_recolor if h[28] == 1 else (super_recolor_tex if GAME in SRA_LIKE and not os.environ.get('SR_SUPER_OLDRAMP') else super_recolor)
        N3MOD_.set_lut(fn_.__name__, fn_, wide=True); N3MOD_.set_super_ids(0, 0xFFFFFFFF)   # (the same table as the full-resolution mask path)
    except Exception: return 0
    return 32
def _strip_rows(e_, ox):
    """m167: index arrays (sorted by x) of the screen-wide sprite rows in an entry array: >= 8 entries of one size, palette, priority,
    mode and engine on one line, edge to edge, covering the whole DS screen (columns ox .. ox + 255) - see _extend_strips."""
    out = []
    if len(e_) < 8: return out
    import native2d as _n2
    ok3_ = (e_['a0'] >> 14) != 3; sz_ = np.zeros((len(e_), 2), np.int32)   # (m198: Colors lists hold shape-3 entries: size 0, never part of a row)
    if ok3_.any(): sz_[ok3_] = _n2.sizes_of(e_['a0'][ok3_], e_['a1'][ok3_])
    y_ = e_['y'].astype(np.int64); x_ = e_['x'].astype(np.int64)
    key_ = (y_ << 40) | (sz_[:, 0].astype(np.int64) << 32) | (sz_[:, 1].astype(np.int64) << 24) | ((e_['a2'].astype(np.int64) >> 10) << 8) | ((e_['a0'].astype(np.int64) >> 8) & 0xFF) | ((e_['eng'].astype(np.int64) & 1) << 22)
    for k_ in np.unique(key_):
        ix_ = np.flatnonzero(key_ == k_)
        if len(ix_) < 8 or sz_[ix_[0], 0] == 0: continue
        w_ = int(sz_[ix_[0], 0]); o_ = ix_[np.argsort(x_[ix_], kind='stable')]; xs_ = x_[o_]
        if np.all(np.diff(xs_) == w_) and xs_[0] <= ox and xs_[-1] + w_ >= ox + 256: out.append(o_)
    return out
def _wrapdup(e_, ox, e, src=None):
    """m236: entries plus a copy at their DS-screen place where that differs from their view place by whole OAM wraps (y 256, x 512; within 24 px): an
    object the wide view keeps below / beside the DS screen is shown by the DS at its wrapped OAM place (a ghost the HUD / bank capture saw)."""
    if os.environ.get('SR_R1_WRAPDUP_OLD'): return e_
    s_ = e_ if src is None else src                                         # (src: the list the DS screen shows, one frame older)
    if not len(s_): return e_
    ox9_ = s_['a1'].astype(np.int32) & 0x1FF; ox9_ = np.where(ox9_ >= 256, ox9_ - 512, ox9_); oy8_ = s_['a0'].astype(np.int32) & 0xFF; oy8_ = np.where(oy8_ >= 192, oy8_ - 256, oy8_)
    ddx_ = s_['x'].astype(np.int32) - ox - ox9_; ddy_ = s_['y'].astype(np.int32) - 192 * e - oy8_
    ry_ = np.rint(ddy_ / 256.0).astype(np.int32); rx_ = np.rint(ddx_ / 512.0).astype(np.int32)   # (the list's place can be a few px off the OAM's)
    w_ = (np.abs(ddy_ - 256 * ry_) <= 24) & (np.abs(ddx_ - 512 * rx_) <= 24) & ((ry_ != 0) | (rx_ != 0))
    if not w_.any(): return e_
    c_ = s_[w_].copy(); c_['x'] = (ox + ox9_[w_]).astype(c_['x'].dtype); c_['y'] = (192 * e + oy8_[w_]).astype(c_['y'].dtype)
    return np.concatenate([e_, c_])
def _water_line_rows(e_, ox):
    """m198: the water-surface line rows of a captured list: >= 8 entries 8 px tall of one size / palette / priority / mode on one line,
    edge to edge, covering the DS screen (the m166 strip rule). Returns [(engine, DS-screen row (OAM y, wrapped), key)]."""
    if e_ is None or len(e_) < 8: return []
    import native2d as _n2
    ok3_ = (e_['a0'] >> 14) != 3; sz_ = np.zeros((len(e_), 2), np.int32)
    if ok3_.any(): sz_[ok3_] = _n2.sizes_of(e_['a0'][ok3_], e_['a1'][ok3_])
    y_ = e_['y'].astype(np.int64); x_ = e_['x'].astype(np.int64)
    key_ = (y_ << 40) | (sz_[:, 0].astype(np.int64) << 32) | (sz_[:, 1].astype(np.int64) << 24) | ((e_['a2'].astype(np.int64) >> 10) << 8) | ((e_['a0'].astype(np.int64) >> 8) & 0xFF) | ((e_['eng'].astype(np.int64) & 1) << 22)
    out_ = []
    for k_ in np.unique(key_[(sz_[:, 1] == 8) & ((e_['eng'] & 0x100) == 0)]):
        ix_ = np.flatnonzero(key_ == k_)
        if len(ix_) < 8: continue
        w_ = int(sz_[ix_[0], 0]); xs_ = np.sort(x_[ix_])
        if w_ == 0 or not np.all(np.diff(xs_) == w_) or xs_[0] > ox or xs_[-1] + w_ < ox + 256: continue
        oy_ = int(e_['a0'][ix_[0]]) & 0xFF; oy_ = oy_ - 256 if oy_ >= 192 else oy_
        out_.append((int(e_['eng'][ix_[0]]) & 1, oy_, int(k_)))
    return out_
_STRIPROWS = []   # m198: screen-wide strip rows found this frame (engine, view row, height)
def _extend_strips(b_, W, ox, yshift=None, target=None, scrcam=None):
    """m166 (user: Water Palace water line): the game draws screen-wide decorations (the water surface line, the Altitude Limit cloud bank
    rows) as a row of identical sprite tiles laid edge to edge across its DS screen (plus a margin). With one emulator for the 16:9 view
    such a row stopped at the DS screen's sides (the water line covered ~310 of 683 columns). A row is: >= 8 entries of one size,
    palette, priority and mode on one line, each starting where the previous ends, together covering the whole DS screen; its tile
    pattern (period 1-4) is continued to both view edges with new entries (the game's own tiles). Rows of objects (rings, spikes,
    bridges) never cover a whole DS screen edge to edge. SR_R1_NOSTRIPX=1: off.
    yshift (m167, user: the water line must sit on the water, not at a fixed place in the view): {engine: rows}. The game draws the
    row at its DS-screen row; with one emulator that landed at the same view row whatever the camera, so the line floated over dry
    wall. Rows of that engine are moved by its camera's place in the view (world row = DS row + camera)."""
    mv_ = []
    e_ = b_['ents']
    if len(e_) < 8: return b_
    import native2d as _n2
    ok3_ = (e_['a0'] >> 14) != 3; sz_ = np.zeros((len(e_), 2), np.int32)   # (m198: Colors lists hold shape-3 entries: size 0, never part of a row)
    if ok3_.any(): sz_[ok3_] = _n2.sizes_of(e_['a0'][ok3_], e_['a1'][ok3_])
    y_ = e_['y'].astype(np.int64); x_ = e_['x'].astype(np.int64)
    key_ = (y_ << 40) | (sz_[:, 0].astype(np.int64) << 32) | (sz_[:, 1].astype(np.int64) << 24) | ((e_['a2'].astype(np.int64) >> 10) << 8) | ((e_['a0'].astype(np.int64) >> 8) & 0xFF) | ((e_['eng'].astype(np.int64) & 1) << 22)
    add_ = []
    for k_ in np.unique(key_):
        ix_ = np.flatnonzero(key_ == k_)
        if len(ix_) < 8 or sz_[ix_[0], 0] == 0: continue
        w_ = int(sz_[ix_[0], 0]); o_ = ix_[np.argsort(x_[ix_], kind='stable')]; xs_ = x_[o_]
        if not np.all(np.diff(xs_) == w_): continue                               # edge to edge, one line
        if xs_[0] > ox or xs_[-1] + w_ < ox + 256: continue                        # covers the whole DS screen
        tl_ = (e_['a2'][o_] & 0x3FF).astype(np.int64); per_ = next((p_ for p_ in (1, 2, 3, 4) if np.all(tl_[p_:] == tl_[:-p_])), 0)
        if not per_: continue
        if yshift is None: _STRIPROWS.append((int(e_['eng'][o_[0]]) & 1, int(y_[o_[0]]), int(sz_[o_[0], 1])))
        if scrcam is not None and target is None and yshift is None and int(sz_[o_[0], 1]) == 8 and os.environ.get('SR_WSYNC_SCRCAM'):   # m208 (user: Plant Kingdom's water line drawn ~100 px under the surface): without a known surface row the captured place is kept (as m197); m198: the water line at its DS row on its own screen
            oy_ = int(e_['a0'][o_[0]]) & 0xFF; oy_ = oy_ - 256 if oy_ >= 192 else oy_                     #  (view row = OAM y + that screen's camera - view top): the
            d_ = oy_ + int(scrcam[int(e_['eng'][o_[0]]) & 1]) - int(y_[o_[0]])                            #  same camera and scanline the palette edge comes from
            if not (2 < oy_ < 178) and not os.environ.get('SR_WSYNC_KEEPEDGE'): d_ = -100000   # m200: parked at the screen edge (water off screen) and no water row yet: not drawn
            if d_: mv_.append((o_, d_)); _STRIPROWS.append(('moved', int(y_[o_[0]]) + d_))
            if os.environ.get('SR_WLWORLD'): print('WLWORLD', int(e_['eng'][o_[0]]) & 1, oy_, int(scrcam[int(e_['eng'][o_[0]]) & 1]), file=sys.stderr)
        elif target is not None and yshift is None and int(sz_[o_[0], 1]) == 8:   # m198: the water line (8 px rows only) onto the frame's water surface row (view row of its top)
            d_ = int(target) - int(y_[o_[0]])
            if d_: mv_.append((o_, d_)); _STRIPROWS.append(('moved', int(y_[o_[0]]) + d_))   # (m200: always - a line the game parked at its screen edge goes to the water row, on or off view)
        n_l = int(-(-int(xs_[0]) // w_)) if xs_[0] > 0 else 0; n_r = int(-(-(W - int(xs_[-1] + w_)) // w_)) if xs_[-1] + w_ < W else 0
        if yshift is not None:
            sh_ = int(yshift.get(int(e_['eng'][o_[0]]) & 1, 0)); hold_ = yshift.get('hold')
            if hold_ is not None and os.environ.get('SR_R1_WLDV'):                    # (test, superseded by the camera history below) m172: the game's row
                eg_ = int(e_['eng'][o_[0]]) & 1; cm_ = int(yshift.get(eg_, 0)) + int(yshift.get('vy', 0))   #  is two frames behind the camera: with the camera moving
                pc_ = hold_.get(('cam', eg_)); hold_[('cam', eg_)] = cm_                 #  7 px a frame the line sat 14 px too low. The camera's move is taken
                if pc_ is not None and abs(cm_ - pc_) <= 24: sh_ -= 2 * (cm_ - pc_)       #  back twice (frame-to-frame; screen swaps / jumps excluded)
                if os.environ.get('SR_WLDBG'): print('WLDBG', eg_, cm_, pc_, sh_, file=sys.stderr)
            if hold_ is not None and not os.environ.get('SR_R1_WLNOHOLD'):           # m170 (user: the water line still jumped away from the water at times): at DS screen
                vy_ = yshift.get('vy', 0); w_ = int(y_[o_[0]]) + sh_ + vy_       # swaps the row's engine and the cameras disagree for a few frames (the line landed
                pw_ = hold_.get('w')                                              # 192 px off); of the two cameras' places take the one nearest the line's last world row
                if pw_ is not None:
                    c_ = min([int(yshift.get(k_, 0)) + o2_ for k_ in (0, 1) for o2_ in (0, -192, 192)], key=lambda c: abs(int(y_[o_[0]]) + c + vy_ - pw_))   # (a row's DS line can also be counted on the other screen: +-192)
                    if abs(int(y_[o_[0]]) + c_ + vy_ - pw_) + 24 < abs(w_ - pw_): sh_ = c_
                hold_['w'] = int(y_[o_[0]]) + sh_ + vy_
            mv_.append((o_, sh_))
            _STRIPROWS.append((int(e_['eng'][o_[0]]) & 1, int(y_[o_[0]]) + sh_, int(sz_[o_[0], 1])))
        if WLINELOG and yshift is not None: WLINELOG.write('%d %d %d %d\n' % (int(e_['eng'][o_[0]]) & 1, int(xs_[0]), int(y_[o_[0]]), mv_[-1][1])); WLINELOG.flush()
        for j_ in range(1, n_l + 1):                                              # entry m of the row shows tile pattern m mod period
            t_ = e_[o_[(-j_) % per_]].copy(); t_['x'] = xs_[0] - j_ * w_; add_.append(t_)
        for j_ in range(1, n_r + 1):
            t_ = e_[o_[(len(o_) - 1 + j_) % per_]].copy(); t_['x'] = xs_[-1] + j_ * w_; add_.append(t_)
    if not add_ and not mv_: return b_
    ne_ = e_.copy(); ad_ = np.array(add_, dtype=e_.dtype) if add_ else np.zeros(0, e_.dtype)
    for o_, d_ in mv_:                                                           # the row and its added copies move together
        yr_ = int(e_['y'][o_[0]]); ne_['y'][o_] += d_
        if len(ad_): ad_['y'][ad_['y'] == yr_] += d_
    return dict(b_, ents=np.concatenate([ne_, ad_]))
def _extend_banners(b_, ox, W):
    """m194 (user: results screens laid out for 16:9): the act-clear panels draw their bars as a left cap at the DS screen's left edge, a
    run of equal pieces and a right cap ending at its right edge. Such a bar is stretched to the view: the caps move to the view edges and
    the gaps are filled with copies of the first / last middle piece. Text on the bars stays centred. Only bars whose caps differ in size
    from the middle pieces (rows of equal sprites are widened elsewhere). SR_NO_BANNER=1: off."""
    e_ = b_['ents']
    if os.environ.get('SR_NO_BANNER') or not len(e_) or W <= ox + 256: return b_
    import native2d as _n2
    try: wh_ = _n2.sizes_of(e_['a0'], e_['a1'])
    except KeyError: return b_
    dbl_ = ((e_['a0'] & 0x300) == 0x300).astype(np.int32) + 1; bw_ = wh_[:, 0] * dbl_
    A_ = ((e_['eng'] & 1) == 0) & ((e_['a0'] & 0x300) != 0x200)
    xs_, ys_ = e_['x'].astype(np.int32), e_['y'].astype(np.int32); R_ = W - (ox + 256)
    moves_ = {}; add_ = []
    same_ = lambda k, m: ys_[k] == ys_[m] and bw_[k] == bw_[m] and wh_[k, 1] == wh_[m, 1] and (int(e_['a2'][k]) >> 12) == (int(e_['a2'][m]) >> 12)
    for li_ in np.flatnonzero(A_ & (xs_ == ox)):
        x_ = ox + int(bw_[li_]); mid_ = []; ri_ = None
        while x_ < ox + 256:
            c_ = list(np.flatnonzero(A_ & (xs_ == x_) & (bw_ > 0)))
            rc_ = [k for k in c_ if x_ + int(bw_[k]) == ox + 256]
            if mid_ and rc_: ri_ = rc_[0]; break
            mm_ = [k for k in c_ if not mid_ or same_(k, mid_[0])]
            if not mm_: break
            mid_.append(mm_[0]); x_ += int(bw_[mm_[0]])
        if ri_ is None or len(mid_) < 2 or li_ in moves_ or ri_ in moves_: continue
        if bw_[li_] == bw_[mid_[0]] and wh_[li_, 1] == wh_[mid_[0], 1]: continue
        mw_ = int(bw_[mid_[0]]); moves_[li_] = -ox; moves_[ri_] = R_
        for x2_ in range(int(bw_[li_]), ox + int(bw_[li_]), mw_): t_ = e_[mid_[0]].copy(); t_['x'] = x2_; add_.append(t_)
        for x2_ in range(int(xs_[ri_]), int(xs_[ri_]) + R_, mw_): t_ = e_[mid_[-1]].copy(); t_['x'] = x2_; add_.append(t_)
    if not moves_: return b_
    ne_ = e_.copy()
    for k_, d_ in moves_.items(): ne_['x'][k_] += d_
    if os.environ.get('SR_BANNERLOG'): print('BANNER', len(moves_) // 2, 'bars', len(add_), 'pieces added', file=sys.stderr)
    return dict(b_, ents=np.concatenate([ne_, np.array(add_, dtype=e_.dtype)]) if add_ else ne_)
def _results_scene(h):
    """m194 (user: the act-clear results screens were drawn over the stage view with broken layouts): the results phase shows the two DS
    screens as they are (as Colors already does). Rush 1: worker flag (hdr[30] bit 5: act-clear state and the results BG set-up).
    Rush Adventure: engine A shows only BG0 / BG1 (the stage's BG2 / BG3 off) and engine B turns its OBJ window on. SR_NO_RESULTS2=1: off."""
    if os.environ.get('SR_NO_RESULTS2'): return False
    if GAME == 'ASC': return bool(int(h[30]) & 32)
    if GAME == 'A3Y': return (int(h[6]) & 0x0C00) == 0 and (int(h[7]) & 0x8000) != 0
    return False
def _aura_objects(comp, objv, so_, y0, y1, x0, x1):
    """m193 (user: Super colours must never bleed onto other objects): the 2D sprites that turn gold are chosen by identity, not by
    distance. The player's boost aura, boost burst and the dust left after a boost are sprite objects drawn with one palette (the
    player's effect palette: slot + virtual palette). The old pixel test (so_: sprite shapes hugging the body) only votes for that
    palette - semi-transparent objects with >= 25% of their pixels in so_ - and every sprite object drawn with the winning palette
    near the player (the box grown by 128 px) is recoloured whole; nothing else is (grass, rings, splashes, enemies touching him keep
    their colours). The captured list carries the object in 'eng' bits 16-31 (worker m193). Returns ((y0, y1, x0, x1), mask)."""
    blk = getattr(comp, '_p2blk', None); none_ = ((y0, y1, x0, x1), np.zeros_like(so_))
    if blk is None: return none_
    b_, W, H = blk; e_ = b_['ents']
    if not len(e_): return none_
    import native2d as _n2
    ob_ = (e_['eng'] >> 16).astype(np.int64) if GAME != 'ASC' else np.arange(1, len(e_) + 1, dtype=np.int64)   # (Rush 1: no object in the capture: each entry on its own)
    sh_ = (e_['a0'] >> 14).astype(np.int32); ok_ = ((e_['eng'] & 1) == 0) & (sh_ != 3) & (ob_ != 0) & ((e_['a0'] & 0x300) != 0x200)
    if not ok_.any(): return none_
    wh_ = np.zeros((len(e_), 2), np.int32); wh_[ok_] = _n2.sizes_of(e_['a0'][ok_], e_['a1'][ok_])
    dbl_ = ((e_['a0'] & 0x300) == 0x300).astype(np.int32) + 1; bw_ = wh_[:, 0] * dbl_; bh_ = wh_[:, 1] * dbl_
    ex0_, ey0_ = e_['x'].astype(np.int32), e_['y'].astype(np.int32); ex1_, ey1_ = ex0_ + bw_, ey0_ + bh_
    X0, X1, Y0, Y1 = max(0, x0 - 128), min(W, x1 + 128), max(0, y0 - 64), min(H, y1 + 64)
    hit_ = ok_ & (ex1_ > X0) & (ex0_ < X1) & (ey1_ > Y0) & (ey0_ < Y1)
    pk_ = (e_['a2'] >> 12).astype(np.int64) | ((e_['pad'] >> 8).astype(np.int64) << 4)   # palette key: slot + virtual palette (k + 1)
    cand_ = np.unique(ob_[hit_])
    if not len(cand_) or len(cand_) > 64: return none_
    hud_ = {'A3Y': (0, 2, False), 'BXS': (0, 3, False)}.get(GAME, (1, 1, True)); objs_ = []; vote_ = {}
    for o_ in cand_:
        s_ = ok_ & (ob_ == o_); pks_ = np.unique(pk_[s_])
        if len(pks_) != 1 or int(s_.sum()) > 24: continue
        bx0_, by0_ = max(0, int(ex0_[s_].min())), max(0, int(ey0_[s_].min())); bx1_, by1_ = min(W, int(ex1_[s_].max())), min(H, int(ey1_[s_].max()))
        if bx1_ <= bx0_ or by1_ <= by0_ or bx1_ - bx0_ > 256 or by1_ - by0_ > 224: continue   # (not a row of water surface, a long vine)
        objs_.append((o_, int(pks_[0]), s_, bx0_, by0_, bx1_, by1_))
        if bool((((e_['a0'][s_] >> 10) & 3) == 1).all()):                       # vote: a semi-transparent object hugging the body (the aura)
            iy0_, iy1_, ix0_, ix1_ = max(by0_, y0), min(by1_, y1), max(bx0_, x0), min(bx1_, x1)
            if iy1_ > iy0_ and ix1_ > ix0_:
                inn_ = int(so_[iy0_ - y0:iy1_ - y0, ix0_ - x0:ix1_ - x0].sum())
                if inn_ >= 16: vote_[int(pks_[0])] = vote_.get(int(pks_[0]), 0) + inn_
    V = getattr(comp, '_aura_votes', None)
    if V is None or V.get('_scene') != (getattr(comp, 'last', None) or ('',))[0]: V = comp._aura_votes = {'_scene': (getattr(comp, 'last', None) or ('',))[0]}
    for k_ in list(V):
        if k_ != '_scene': V[k_] *= 0.995                                         # slow decay: palettes are re-laid out between acts
    for k_, n_ in vote_.items(): V[k_] = V.get(k_, 0.0) + min(1.0, n_ / 200.0)
    ks_ = [(v_, k_) for k_, v_ in V.items() if k_ != '_scene']
    best_ = max(ks_)[1] if ks_ and max(ks_)[0] >= 0.9 else None
    if os.environ.get('SR_AURAOBJLOG'): print('AURAOBJ', getattr(comp, 'cur_f', -1), 'objects', len(objs_), 'votes', {k: round(v, 1) for k, v in V.items() if k != '_scene'}, 'palette', best_, file=sys.stderr)
    if best_ is None: return none_
    sel_ = [t for t in objs_ if t[1] == best_]
    asc_ = GAME == 'ASC' and not os.environ.get('SR_AURA_R1ANY')   # m273 (user: Dead Line, Super Sonic: the blue flying robot and the blue spike balls drawn gold):
    if asc_: sel_ = [t for t in sel_ if bool((((e_['a0'][t[2]] >> 10) & 3) == 1).all())]   #  Rush 1's capture has no object IDs and those enemies share the aura's
    if not sel_: return none_ if not asc_ else ((y0, y1, x0, x1), so_)                   #  palette slot: only semi-transparent entries (the aura) by palette; opaque
    ny0, ny1 = min([y0] + [t[4] for t in sel_]), max([y1] + [t[6] for t in sel_]); nx0, nx1 = min([x0] + [t[3] for t in sel_]), max([x1] + [t[5] for t in sel_])
    m_ = np.zeros((ny1 - ny0, nx1 - nx0), bool)
    for o_, k_, s_, bx0_, by0_, bx1_, by1_ in sel_:
        L_ = _n2.draw(dict(b_, ents=e_[s_]), W, H, skip_hud=False, hud=hud_, mark_hud=True, crop=(bx0_, by0_, bx1_ - bx0_, by1_ - by0_))[0]
        m_[by0_ - ny0:by1_ - ny0, bx0_ - nx0:bx1_ - nx0] |= (L_ != 0) & (objv[by0_:by1_, bx0_:bx1_] == L_)   # its visible pixels only
    if asc_: m_[y0 - ny0:y1 - ny0, x0 - nx0:x1 - nx0] |= so_          #  pieces only by the pixel test (shapes hugging the body). SR_AURA_R1ANY=1: old
    return (ny0, ny1, nx0, nx1), m_
def _super_trail(r0):
    """m165 (user: blue blocky boost trail behind Super Sonic): the boost trail is a strip of untextured, translucent, modulated
    polygons with blue vertex colours (Rush Adventure: 5,5,31). While Super Sonic is on (not Burning Blaze), their vertex colours become
    Super Sonic's gold (GOLD_T; SR_TRAIL_FN=1: the body's colour function), so the native renderer draws the trail gold at 1x and at full
    resolution, and the Super step no longer cuts it near the player as a shield (r0['_w3tc'] = its 1x colour). The block is made once
    per frame record. SR_SUPER_BLUETRAIL=1: old behaviour."""
    blk = r0.get('w3d')
    if blk is None: return blk
    if os.environ.get('SR_POLYDUMP') and blk.get('n') and int(r0['hdr'][26]): np.save(os.environ['SR_POLYDUMP'] + '_%d.npy' % int(r0['hdr'][1]), np.frombuffer(blk['polys'], np.uint8, count=int(blk['n']) * 124).reshape(int(blk['n']), 124))
    t_ = r0.get('_w3t')
    if t_ is not None: return t_
    h = r0['hdr']; r0['_w3t'] = blk
    if not h[26] or h[28] == 1 or not blk.get('n') or os.environ.get('SR_SUPER_BLUETRAIL'): return blk
    n_ = int(blk['n']); P_ = np.frombuffer(blk['polys'], np.uint8, count=n_ * 124).reshape(n_, 124)
    hd_ = P_[:, :12].copy().view(np.uint32); attr_, tp_ = hd_[:, 0], hd_[:, 1]; al_ = (attr_ >> 16) & 31; nv_ = P_[:, 20].astype(np.int32)
    cand_ = (((tp_ >> 26) & 7) == 0) & (((attr_ >> 4) & 3) == 0) & (al_ > 0) & (al_ < 31) & (nv_ >= 3) & ((P_[:, 21] & 2) == 0)
    if not cand_.any(): return blk
    ok_ = cand_.copy()
    for k_ in range(4):
        c_ = P_[:, 44 + 24 * k_:47 + 24 * k_].astype(np.int32); use_ = nv_ > k_
        ok_ &= ~use_ | ((c_[:, 2] >= c_[:, 0] + 8) & (c_[:, 2] >= c_[:, 1] + 8))
    if not ok_.any(): return blk
    fn_ = super_recolor_tex if GAME in SRA_LIKE and not os.environ.get('SR_SUPER_OLDRAMP') else super_recolor
    Q_ = P_.copy(); tc_ = None
    for k_ in range(4):
        sel_ = ok_ & (nv_ > k_)
        if not sel_.any(): continue
        c5_ = Q_[sel_, 44 + 24 * k_:47 + 24 * k_]
        for key_ in {tuple(int(x) for x in row) for row in c5_}:
            g_ = _TRAILG.get((fn_.__name__, key_))
            if g_ is None:
                x8_ = lambda c: ((2 * c + 1) << 2 | (2 * c + 1) >> 4) if c else 0
                v_ = np.array([[(31 << 24) | (x8_(key_[2]) << 16) | (x8_(key_[1]) << 8) | x8_(key_[0])]], np.uint32)
                g8_ = tuple(int(c) for c in GOLD_T) if not os.environ.get('SR_TRAIL_FN') else (lambda o_: (o_ & 255, (o_ >> 8) & 255, (o_ >> 16) & 255))(int(fn_(v_, np.ones((1, 1), bool), wide=True)[0, 0]))   # Super Sonic's own gold (the colour function saturates pure blue to lemon)
                g5_ = tuple(max(0, ((c >> 2) - 1) // 2) if c >= 4 else 0 for c in g8_)
                rgb_ = tuple(x8_(c) for c in g5_); g_ = _TRAILG[(fn_.__name__, key_)] = (g5_, rgb_[0] | (rgb_[1] << 8) | (rgb_[2] << 16))
            m_ = sel_ & np.all(Q_[:, 44 + 24 * k_:47 + 24 * k_] == np.array(key_, np.uint8), axis=1)
            Q_[m_, 44 + 24 * k_:47 + 24 * k_] = np.array(g_[0], np.uint8); tc_ = g_[1] if tc_ is None else tc_
    nb_ = dict(blk, polys=Q_.tobytes()); r0['_w3t'] = nb_; r0['_w3tc'] = tc_
    if os.environ.get('SR_TRAILLOG'): print('TRAIL', int(ok_.sum()), 'polys', _TRAILG, file=sys.stderr)
    return nb_
def _uw_pals(uw):
    """Addendum 128: distinct live palettes of the underwater rows (order of first use)."""
    out = []
    for _, p_ in uw:
        if not any(np.array_equal(p_, q_) for q_ in out): out.append(p_)
    return out
def _uw_rows(uw):
    """Per view row: 0 dry, 1 / 2 = which live palette (later entries win, as in the CPU path)."""
    pl_ = _uw_pals(uw); r_ = np.zeros(len(uw[0][0]), np.int32)
    for rows_, p_ in uw: r_[rows_] = 1 + next(k_ for k_, q_ in enumerate(pl_) if np.array_equal(p_, q_))
    return r_
_NZC = {}
def _nz_or(a, b):
    """Addendum 127: np.nonzero(a | b), memoised on the (cached, unchanged) HUD mask objects (hud_both returns the same arrays on a cache hit)."""
    k_ = (id(a), id(b)); c_ = _NZC.get(k_)
    if c_ is not None and c_[0] is a and c_[1] is b: return c_[2]
    r_ = np.nonzero(a if b is None else (a | b))
    if len(_NZC) > 64: _NZC.clear()
    _NZC[k_] = (a, b, r_); return r_
def _hud_pieces(hov):
    """m252: the HUD overlay as small RGBA pieces (one bounding box per quarter of the frame) [(rgba, x, y)]."""
    out = []; H_, W_ = hov.shape[:2]
    for y0, y1 in ((0, H_ // 2), (H_ // 2, H_)):
        for x0, x1 in ((0, W_ // 2), (W_ // 2, W_)):
            a_ = hov[y0:y1, x0:x1, 3]
            if not a_.any(): continue
            ys_ = np.nonzero(a_.any(1))[0]; xs_ = np.nonzero(a_.any(0))[0]
            out.append((np.ascontiguousarray(hov[y0 + ys_[0]:y0 + ys_[-1] + 1, x0 + xs_[0]:x0 + xs_[-1] + 1]), x0 + int(xs_[0]), y0 + int(ys_[0])))
    return out
def _hud_scale():
    """m291 (user: Colors HUD at an exact pixel scale, then twice as large): HUD size in DS pixels per view row unit. Colors' view is two
    DS screens tall (384 rows), so at the old 1x its HUD was half the size of Rush / Rush Adventure's (192-row view); 2 = the same
    on-screen size as theirs. SR_COL_HUDSCALE=1: the old size (still drawn at a whole-pixel scale)."""
    try: return max(0.5, float(os.environ.get('SR_COL_HUDSCALE', '2')))
    except ValueError: return 2.0
def _hud_place(pieces, fx, fy, fw, fh, W, H, hs=None):
    """m291: where the Colors HUD pieces go on the screen, in target px. (fx, fy, fw, fh): the frame's rectangle there (W x H canvas px).
    Every piece is drawn at ONE whole-number scale n (nearest the frame's own scale x hs, at least 1): each DS pixel is an n x n square,
    never 3,3,2-px columns or a filtered blur. Pieces at the view's edges keep their DS margins (x n) from their edge / corner; a piece away
    from the edges (a bonus banner) keeps its centre's place. If the nearest whole scale makes two pieces overlap (the boost gauge and the
    lives at 1080 rows: 5.625 -> 6) the next smaller one is used. Returns [(rgba, x, y, n)]."""
    if hs is None: hs = _hud_scale()
    k_ = fh / float(H); n0_ = max(1, int(round(k_ * hs)))
    for n_ in range(n0_, 0, -1):
        out = []
        for pc_, px_, py_ in pieces:
            h_, w_ = pc_.shape[:2]; pw_, ph_ = w_ * n_, h_ * n_
            if px_ < W * 0.25: x_ = fx + px_ * n_
            elif px_ + w_ > W * 0.75: x_ = fx + fw - (W - px_ - w_) * n_ - pw_
            else: x_ = fx + (px_ + w_ / 2.0) * k_ - pw_ / 2.0
            if py_ < H * 0.25: y_ = fy + py_ * n_
            elif py_ + h_ > H * 0.75: y_ = fy + fh - (H - py_ - h_) * n_ - ph_
            else: y_ = fy + (py_ + h_ / 2.0) * k_ - ph_ / 2.0
            out.append((pc_, int(round(x_)), int(round(y_)), n_))
        ov_ = any(a_[1] < b_[1] + b_[0].shape[1] * n_ and b_[1] < a_[1] + a_[0].shape[1] * n_ and a_[2] < b_[2] + b_[0].shape[0] * n_ and b_[2] < a_[2] + a_[0].shape[0] * n_
                  for i_, a_ in enumerate(out) for b_ in out[i_ + 1:])
        if not ov_ or n_ == 1: return out
    return out
def _hud_up(rgba, k):
    """m252: a HUD piece enlarged k times (whole steps, nearest: sharp pixels whatever the window filter)."""
    k = max(1, int(k)); return np.ascontiguousarray(rgba.repeat(k, 0).repeat(k, 1)) if k > 1 else rgba
def rgb_of(vals): return np.stack([vals & 255, (vals >> 8) & 255, (vals >> 16) & 255], -1).astype(np.uint8)

try: PAUSE_TPL = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pause_banner.npy'))   # [mask, colours] of the PAUSE banner sprite, region y 70:125, x 80:180
except Exception: PAUSE_TPL = None

HUD_ZONES = np.zeros((192, 256), bool); HUD_ZONES[:26, :] = True; HUD_ZONES[:, :34] = True; HUD_ZONES[26:150, :60] = True; HUD_ZONES[150:, :64] = True   # top bar, left column, gauge + boost spark (x~48), lives
CHEATS = [('Level Select', 'level'), ('Level Select character', 'char'), ('Super Forms', 8), ('Unlock Emeralds', 16), ('Unlimited Rings', 1), ('Unlimited Boost', 2), ('Unlimited Lives', 4), ('Unlimited Time', 32)]   # Addendum 117: Unlimited Time: clock held at 0:00:01
ZONE_NAMES = ['Leaf Storm', 'Water Palace', 'Mirage Road', 'Night Carnival', 'Huge Crisis', 'Altitude Limit', 'Dead Line', 'Zone 8']
LEVELS = [(z, a) for z in range(8) for a in range(3)]          # (zone index, act index); act index 2 = boss
SRA_ZONES = {'1': 'Plant Kingdom', '2': 'Machine Labyrinth', '3': 'Coral Cave', '4': 'Haunted Ship', '5': 'Blizzard Peaks', '6': 'Sky Babylon',
             '7': 'Pirates\' Island', '8': 'Deep Core', '9': 'Extra'}
SRA_STAGES = ['z11', 'z12', 'z1t', 'z1boss', 'z21', 'z22', 'z2boss', 'z31', 'z32', 'z91', 'z3boss', 'z41', 'z42', 'z4boss', 'z51', 'z52', 'z5boss',
              'z61', 'z62', 'z92', 'z6boss', 'z71', 'z72', 'z7boss', 'z8boss', 'z93', 'z33', 'z94']   # Addendum 68: the game's stage table order (0x0210DCC0)
GAME = 'ASC'
SRA_LIKE = ('A3Y', 'BXS')
STAGE_RE = r'z[0-9f][0-9t]?'   # Addendum 113: Colors adds tutorials (ztN), missions (mZN) and extra stages (rzXY): set in main()
X2_MODE = os.environ.get('SR_X2', '');   # resolved per game in main() (Rush 1: on; others: auto)
X2_ON = float(os.environ.get('SR_X2_ON', '0.15')); X2_OFF = float(os.environ.get('SR_X2_OFF', '0.30')); X2S = {'left': 0, 'hist': []}   # Addendum 102: 2x ARM9 clock: auto / on / off (Colors)
_P3DT = np.dtype([('attr', '<u4'), ('tp', '<u4'), ('pal', '<u4'), ('vp', '<u2', 4), ('nv', 'u1'), ('fl', 'u1'), ('shy', '<i2'), ('shx', '<i2'), ('pad', 'u1', 2), ('v', [('p', '<i4', 4), ('c', 'u1', 3), ('pd', 'u1'), ('t', '<i2', 2)], 4)])   # m310: native 3D polygon record (124 B)
def _WW():
    """m316: Colors: world columns the DS screen shows: 256 (the original game), 340 (a zoom-out patched ROM)."""
    return int(round(256 * XK))
XK = 1.0   # Addendum 90: world px per screen px in X. Colors DS draws a 340 px wide world slice squeezed into 256 (BG2/3 affine pa = 340/256,
          # sprite positions scaled the same): its views and terrain live in world px, the canvas in screen px. 1.0 for Rush / SRA.   # Addendum 90: Sonic Colors DS follows the Rush Adventure paths (two camera records, stage tag from the worker, one backdrop picture)
_SRA_BPL = {'f': None, 'n': 1 << 20}
_HS_FR = set(int(x_) for x_ in os.environ.get('SR_HUDSCAN_FR', '').split(',') if x_)   # m226 scan: frames whose DS screens are saved
_SRA_ARENA_SCENES = (10, 11, 13, 14, 17)   # m229: 11 = arena load / card of the Zone 7 / 8 bosses
def _sra_boss_ok(h):
    """m224 (user: after backing out of a boss into the Rush Adventure menus the two-screen view sometimes did not come back): the stage tag
    stays the last stage's in the menus, so a 3D menu / results screen after a boss (tag zNboss, BG0 3D + OBJ) tested as a boss arena and
    was drawn as one screen. The worker sends hdr[30] bit 7 (player task present) and bits 8-15 (the game's scene). A boss tag counts as
    an arena while the player exists or the scene is an arena scene (10 load / card, 13 / 14 arena, 17 Extra boss); otherwise, after 3
    frames, the DS screens are shown. SR_SRA_BOSSTAG_OLD=1: old rule."""
    if os.environ.get('SR_SRA_BOSSTAG_OLD'): return True
    f_ = int(h[1]); h30_ = int(h[30])
    if _SRA_BPL['f'] != f_:
        _SRA_BPL['f'] = f_; ok_ = bool(h30_ & 128) or ((h30_ >> 8) & 0xFF) in _SRA_ARENA_SCENES
        _SRA_BPL['n'] = 0 if ok_ else _SRA_BPL['n'] + 1
        if os.environ.get('SR_BPLLOG'): print('BPL', f_, h30_ & 128, _SRA_BPL['n'], hex(int(h[6]) & 0xffffffff), (h30_ >> 8) & 0xFF, file=sys.stderr)
    return _SRA_BPL['n'] < 3
_HUDLAY = {}
def _hud_layout(game, zone, core=False):
    """m226 (user: broken HUD pieces in the view corner, every level): the HUD-rule pixels found in the DS HUD zones also took world
    sprites drawn with a HUD-like palette (Night Carnival wheels, Huge Crisis poles, ...): they were moved into the view's corner and
    cut out of their own place. The games' HUD layout was measured in every act (hud_layout.npz: pixels that are HUD in >= 25% of an
    act's frames in any act, and pixels seen as HUD in >= 1% of the frames of half the acts - the act-start boost gauge sweep; 3 px
    margin); only HUD-mask pixels inside it are the HUD. Rush 1 Zone 8 races add the rival's timer (top right)."""
    k_ = (game, zone[:3] in ('z81', 'z82'), core)                       # core=True: the HUD's always-present pixels (in >= 75% of the acts)
    if k_ not in _HUDLAY:
        try:
            z_ = np.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hud_layout.npz')); g_ = game + ('_core' if core else '')
            m_ = np.unpackbits(z_[g_])[:192 * 256].reshape(192, 256).astype(bool) if g_ in z_.files else None
            if m_ is not None and k_[1] and not core: m_ = m_.copy(); m_[2:26, 196:] = True; m_[104:190, :112] = True
            if m_ is not None and game == 'ASC' and not core and not os.environ.get('SR_R1_STARGAP_OLD'): m_ = m_.copy(); m_[22:31, 0:21] = True   # m241 (user: a few pixels of the
                                                                                                    #  spinning star atop the boost gauge stuck mid-view, top): the layout had a gap at rows 26-30
                                                                                                    #  (measured with Sonic, whose star sits lower); the star sprite's box (16 px at DS 1, 26 + margin) is HUD
            if m_ is not None and game == 'ASC' and not core and os.environ.get('SR_R1_GAUGECOL'): m_ = m_.copy(); m_[26:150, :60] = True   # m226 widening (m228: off:
                                                                                                    #  it took world objects beside the gauge, e.g. Altitude Limit rail ends)
        except Exception: m_ = None
        _HUDLAY[k_] = m_
    return _HUDLAY[k_]
_COLRL = []
def _col_layout(lay):
    """m316 (GitHub issue 2): Colors' HUD layout. hud_layout.npz was measured on a zoom-out patched ROM, whose HUD is squeezed with the stage;
    the original game's is wider (measured on the DS screens): rings to x 44, gauge x 3-29 / y 24-172, clock and timer from x 175, lives and
    stars y 176-191 to x 88. With the npz layout the clock, the fifth star and pieces of the digits / gauge stayed at their DS place mid-view."""
    if XK != 1.0 or os.environ.get('SR_COL_RETAILHUD_OFF'): return lay
    if not _COLRL:
        l_ = np.zeros((192, 256), bool); l_[0:27, 0:46] = True; l_[0:21, 168:] = True; l_[22:174, 0:32] = True; l_[174:192, 0:92] = True; _COLRL.append(l_)
    return _COLRL[0]
def _col_zones():
    """the DS HUD zones of the ROM in use (see _col_layout; the patched ROM's as before)."""
    hz_ = np.zeros((192, 256), bool); hz_[:26, :] = True
    if XK == 1.0: hz_[:27, :60] = True; hz_[150:, :96] = True; hz_[20:174, :32] = True
    else: hz_[150:, :96] = True; hz_[20:169, :26] = True   # Addendum 117: + the boost gauge column (rows 20-168, x < 26)
    HUD_ZONES[:] = hz_
_Z8Z = []
def _z8_zones():
    """m226 (A/B scan, Rush 1 Zone 8 races): the lap-time list (rows ~108-185) is wider than the left HUD zone (x < 60 / 64): its right
    half stayed at the DS place as a column of digits mid-view. In the races the zone (and the layout) reach x < 112 there."""
    if not _Z8Z: z_ = HUD_ZONES.copy(); z_[104:190, :112] = True; _Z8Z.append(z_)
    return _Z8Z[0]
def _z8_lapscreen(hm):
    """m228: the mask holds the Zone 8 lap list, not the HUD (< 30% of the HUD's core)."""
    c_ = _hud_layout('ASC', '', core=True)
    return c_ is not None and int((hm & c_).sum()) < 0.3 * max(1, int(c_.sum()))
_SKY_PRE = {}; _SKYEX = None
def _sky_load(rom, tag):
    """m225: Rush Adventure boss panorama (bg/zNboss.bbg) decoded and box-blurred (8 px, for the coarse search) off the frame path."""
    sk_ = v.decode_bbg(rom.read(f'bg/{tag}.bbg')).astype(np.int32)
    c_ = np.cumsum(np.concatenate([sk_, sk_[:, :8]], 1), 1, dtype=np.int32); return sk_, ((c_[:, 8:] - c_[:, :-8]) >> 3)
def _sky_prefetch(rom, tag):
    """m225 (user: hitch at the first frame of a Rush Adventure boss arena): the panorama is loaded on a thread as soon as the boss tag
    appears (Stage Select / loading, ~1.5 s before the arena), not on the arena's first frame (~16 ms decode + blur)."""
    global _SKYEX
    if tag in _SKY_PRE or os.environ.get('SR_SKY_M224'): return
    if _SKYEX is None: import concurrent.futures as cf_; _SKYEX = cf_.ThreadPoolExecutor(1)
    _SKY_PRE.clear(); _SKY_PRE[tag] = _SKYEX.submit(_sky_load, rom, tag)
def sra_stage_name(t):
    z = SRA_ZONES.get(t[1], t)
    if t.endswith('boss'): return z + ' Boss'
    if t[2] == 't': return z + ' Tutorial'
    return '%s %s %s' % (z, 'Act' if t[1] != '9' else 'Stage', t[2])
COL_ZONES = ['Tropical Resort', 'Sweet Mountain', 'Starlight Carnival', 'Planet Wisp', 'Aquarium Park', 'Asteroid Coaster', 'Terminal Velocity']
COL_STAGES = ['z11', 'z12', 'z1boss', 'z21', 'z22', 'z2boss', 'z31', 'z32', 'z3boss', 'z41', 'z42', 'z4boss', 'z51', 'z52', 'z5boss',
              'z61', 'z62', 'z6boss', 'z71', 'z7boss', 'exboss']   # Addendum 90: Colors stage index order (load list table 0x020F53BC)
def col_stage_name(t):
    if t == 'exboss': return 'Final Boss (Extra)'
    z = COL_ZONES[int(t[1]) - 1]
    if t.endswith('boss'): return z + ' Boss'
    return '%s Act %s' % (z, t[2])
def level_name(i):
    if GAME == 'A3Y': return sra_stage_name(SRA_STAGES[i])
    if GAME == 'BXS': return col_stage_name(COL_STAGES[i])
    z, a = LEVELS[i]; return '%s %s' % (ZONE_NAMES[z], 'Boss' if a == 2 else 'Act %d' % (a + 1))   # (label, worker flag bit; None = not available yet)

def _fold_(tab, n_before, n_after):
    """Extend a 192-line scroll table beyond its screen: smooth trend (held at the edge value) + periodic wave (folded by its period)."""
    tab = tab.astype(np.int32); L = len(tab)
    k = 33; pad = np.pad(tab, k // 2, mode='edge'); trend = np.convolve(pad, np.ones(k) / k, mode='valid')[:L]
    res = tab - trend
    if np.abs(res).max() < 1: per = 0
    else:
        cr_ = np.correlate(res, res, 'full')[L - 1 + 8:L - 1 + 97]; ac = cr_ / (L - np.arange(8, 97)); per = 8 + int(np.argmax(ac))   # Addendum 117: one correlate instead of 89 dots
    idx = np.arange(-n_before, L + n_after)
    tr = np.interp(idx, np.arange(L), trend)
    if per: wv = res[np.mod(idx, per) + (L // per - 1) * per * 0]                # periodic part, same phase grid as the table
    else: wv = np.zeros(len(idx))
    out = np.rint(tr + wv).astype(np.int32); out[n_before:n_before + L] = tab
    return out

_FOLDC = {}
def _fold(tab, n_before, n_after):
    """m165: _fold_ memoised on (table, before, after): the scroll tables repeat from frame to frame (4 calls per frame)."""
    t_ = np.ascontiguousarray(tab); k_ = (t_.dtype.str, t_.tobytes(), int(n_before), int(n_after)); r_ = _FOLDC.get(k_)
    if r_ is None:
        if len(_FOLDC) > 256: _FOLDC.clear()
        r_ = _FOLDC[k_] = _fold_(tab, n_before, n_after); r_.setflags(write=False)
    return r_
def row_engine(h, vy, H):
    """For each view row: 0 or 1 = the engine whose DS screen is nearest to that world row."""
    wy = vy + np.arange(H); d = []
    for e, cy in enumerate((h[3] / 256.0, h[4] / 256.0)):
        l = wy - cy; d.append(np.where(l < 0, -l, np.where(l > 191, l - 191, 0)))
    return np.where(d[1] < d[0], 1, 0)

def line_offsets(passes, h, vy, H, anchor=None):
    """Per view row (dx, dy) to add to the backdrop scroll, from the DS's per-scanline BG1 scroll tables (worker 'lines', SR_CAPLINE).
    Each row uses the engine whose screen shows that world row; rows on neither screen extend the nearer engine's table (_fold).
    Offsets are relative to engine A's first line, the backdrop's base scroll."""
    r0 = passes.get(0) or next(iter(passes.values()))
    if 'lines' not in r0: return np.zeros(H, np.int32), np.zeros(H, np.int32)
    Ls = r0['lines'][:, :, :10].astype(np.int32)   # Addendum 117: only the scroll (+ blend log) fields
    if os.environ.get('SR_BLDLOG'): print('BLD', [hex(x) for x in Ls[0, ::24, 8].tolist()], [hex(x) for x in Ls[0, ::24, 9].tolist()], 'B', [hex(x) for x in Ls[1, ::24, 8].tolist()], [hex(x) for x in Ls[1, ::24, 9].tolist()], 'dispA %x dispB %x' % (h[6] & 0xffff, h[7] & 0xffff), 'bgcnt', [hex(h[8 + k] & 0xffff) for k in range(4)], file=sys.stderr)
    if os.environ.get('SR_LINELOG'): print('LINES A x', Ls[0, ::16, 1].tolist(), 'y', Ls[0, ::16, 5].tolist(), 'B y', Ls[1, ::16, 5].tolist(), file=sys.stderr)
    if (Ls[:, :, 1] == Ls[:, :1, 1]).all() and (Ls[:, :, 5] == Ls[:, :1, 5]).all(): return np.zeros(H, np.int32), np.zeros(H, np.int32)
    if anchor is not None:                                                   # Addendum 65: view row = that engine's scanline (picture anchored to it)
        e = anchor; return _fold(Ls[e, :, 1] - Ls[e, 0, 1], 0, H - 192)[:H].astype(np.int32), _fold(Ls[e, :, 5] - Ls[e, 0, 5], 0, H - 192)[:H].astype(np.int32)
    camy = (h[3] / 256.0, h[4] / 256.0); wy = vy + np.arange(H)
    baseX, baseY = Ls[0, 0, 1], Ls[0, 0, 5]
    dx = np.zeros(H, np.int32); dy = np.zeros(H, np.int32); best = np.full(H, 1e9)
    for e in (0, 1):
        line = np.rint(wy - camy[e]).astype(np.int32)
        dist = np.where(line < 0, -line, np.where(line > 191, line - 191, 0))
        nb, na = max(0, -line.min()), max(0, line.max() - 191)
        fx = _fold(Ls[e, :, 1] - Ls[e, 0, 1], nb, na); fy = _fold(Ls[e, :, 5] - Ls[e, 0, 5], nb, na)
        use = dist < best
        if e == 0: offx, offy = 0, 0
        else:   # engine B's table relative to its own base, re-based onto A's base via line 0 of each
            offx, offy = 0, 0
        dx = np.where(use, fx[line + nb] + offx, dx); dy = np.where(use, fy[line + nb] + offy, dy); best = np.where(use, dist, best)
    return dx, dy

_EXP5 = np.array([(c << 3) | (c >> 2) for c in range(32)], np.uint8)
_PTC = {}
def palette_tint(A, pal):
    """Memoised by (stage assets, live palette): the palette rarely changes from frame to frame (Addendum 117)."""
    if A.bgpal is None or pal is None: return None
    k_ = (A.bgpal[:256].tobytes(), pal.tobytes())
    if k_ not in _PTC:
        if len(_PTC) > 64: _PTC.clear()
        _PTC[k_] = _palette_tint(A, pal)
    return _PTC[k_]
_BDLP = {}
def _bd_idx(A, bg):
    """m258: palette index per pixel of the backdrop picture in use (A.bg, the joined A.bgj, or a same-size variant); pixels whose colour is
    not their index's ROM colour (crossfades, blends) get 0xFFFF (never recoloured). Cached per picture object."""
    c_ = getattr(A, '_bdix', None)
    if c_ is not None and c_[0] is bg: return c_[1]
    ix = getattr(A, 'bg_idx', None)
    if ix is None: ix = getattr(A.st, 'bg_idx', None)
    if ix is None or A.bgpal is None: return None
    gap_ = getattr(A, 'bgj_gap', None)
    if bg.shape[0] != ix.shape[0] and gap_ is not None and ix.shape[0] == gap_[3]:
        g0, g1, K, _ = gap_; ix = np.concatenate([ix[:g0 - K], np.full((K, ix.shape[1]), 0xFFFF, np.uint16), ix[g1 + K:]], 0)
    if ix.shape != bg.shape[:2]: A._bdix = (bg, None); return None
    rgb_ = v.bgr555((A.bgpal.astype(np.int32) & 0x7FFF).astype(np.uint16)).astype(np.int32)
    ok_ = ix < len(rgb_); ixc_ = np.where(ok_, ix, 0)
    ok_ &= (np.asarray(bg[..., :3], np.int32) == rgb_[ixc_]).all(-1)
    ix = np.where(ok_, ix, 0xFFFF).astype(np.uint16); A._bdix = (bg, ix)
    if os.environ.get('SR_BDLPLOG'): print('BDIX', A.name, bg.shape, 'matched', round(float(ok_.mean()), 3), file=sys.stderr)
    return ix
def bd_live_pal(A, bg, r0):
    """m258 (user: Dead Line's backdrop red lights static): the backdrop picture is decoded once with the ROM palette, but the games cycle a
    few entries of the live standard BG palette (Dead Line: 154-156, the station band's red lights). When only a few entries differ
    (< UW_FRAC; a tint changes most of them and is palette_tint's), the pixels of those entries (per-pixel palette index, _bd_idx) take the
    live colours. Memoised per (picture, live entries): cycles have a few states."""
    if A.bgpal is None or 'bgpal' not in r0 or bg is None: return bg
    n = min(256, len(A.bgpal)); rp = A.bgpal[:n].astype(np.int32) & 0x7FFF
    lp = np.asarray(r0['bgpal'][0][:n]).astype(np.int32) & 0x7FFF
    ch = np.flatnonzero(lp != rp)
    if not len(ch) or len(ch) >= UW_FRAC * n: return bg
    k_ = (id(bg), lp[ch].tobytes(), ch.tobytes())
    hit = _BDLP.get(k_)
    if hit is not None and hit[0] is bg: return hit[1]
    ix = _bd_idx(A, bg)
    if ix is None: return bg
    m_ = np.isin(ix, ch)
    if os.environ.get('SR_BDLPLOG'): print('BDLP', A.name, ch.tolist(), int(m_.sum()), file=sys.stderr)
    if not m_.any(): out = bg
    else:
        lrgb_ = v.bgr555(lp.astype(np.uint16)).astype(np.int32)
        out = bg.copy(); out[..., :3][m_] = lrgb_[ix[m_]].astype(bg.dtype)
    if len(_BDLP) > 48: _BDLP.clear()
    _BDLP[k_] = (bg, out)
    return out
def _palette_tint(A, pal):
    """Subtractive per-channel tint (dR, dG, dB in 5-bit units) the game applied to the live BG palette vs the stage's ROM palette
    (Water Palace underwater: R-10, G-1). None when untinted or unknown."""
    if A.bgpal is None or pal is None: return None
    n = min(len(A.bgpal), 256); rp = A.bgpal[:n]; lp = pal[:n].astype(np.int32) & 0x7FFF
    if np.mean(rp == lp) > 0.97: return None
    d = []
    for sh in (0, 5, 10):
        a = (rp >> sh) & 31; b = (lp >> sh) & 31; ok = a > 12          # entries bright enough not to clip at 0
        if ok.sum() < 8: return None
        diff = a[ok] - b[ok]; v_, c_ = np.unique(diff, return_counts=True); d.append(int(v_[np.argmax(c_)]))
    if not any(d) or min(d) < 0: return None
    pr_ = [np.maximum(((rp >> sh) & 31) - dd, 0) for sh, dd in zip((0, 5, 10), d)]   # Addendum 80: the whole palette must fit "ROM minus tint"
    fit_ = np.mean((pr_[0] == (lp & 31)) & (pr_[1] == ((lp >> 5) & 31)) & (pr_[2] == ((lp >> 10) & 31)))   # (else another palette, e.g. Sky Babylon Act 2 with Act 1's backdrop file)
    if fit_ < 0.8: return None
    return tuple(d)
def tint_lut(d):
    """256-entry per-channel LUTs mapping our 8-bit expanded colours through the 5-bit subtraction."""
    return [ _EXP5[np.maximum(0, (np.arange(256) >> 3) - k)] for k in d ]
_TLUT = {}
def apply_tint(img, rows, d):
    if d is None or not rows.any(): return img
    lr, lg, lb = _TLUT[d] if d in _TLUT else _TLUT.setdefault(d, tint_lut(d)); sub = img[rows]
    sub = np.stack([lr[sub[..., 0]], lg[sub[..., 1]], lb[sub[..., 2]]], -1); img = img.copy(); img[rows] = sub; return img

FBLOG = [] if os.environ.get('SR_FBLOG') else None
TIMELOG = open(os.environ['SR_TIMELOG'], 'w', buffering=1) if os.environ.get('SR_TIMELOG') else None
NORGB = [0, 0, 0]   # Addendum 117: consecutive stage-view frames (the full worker's BG picture is skipped after 30)
import native3d as N3MOD_   # Addendum 135 (lazy: loads its library on first use)
def _native_setting():   # Addendum 136: F1 menu '3D resolution' (settings.json 'native3d': 0 off, 2/3/4 = scale; applied at the next start)
    if os.environ.get('SR_NATIVE_SCALE') or os.environ.get('SR_WIDE3D'): return None
    try:                                                                # m299 (user: a fresh folder had no 'native3d', so the 3D ran at the DS's 1x):
        import json; d_ = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json')))   #  a missing setting means 4x
        v_ = int(d_.get('native3d', 0) or 0)                            #  m302 (user: for distribution the default is the DS's 1x; raise it in F1)
    except Exception: v_ = 0
    if v_ > 1: os.environ['SR_NATIVE_SCALE'] = str(v_)
    return v_
NATIVE_SETTING = _native_setting()
LANGS = [(1, 'English'), (2, 'Fran\u00e7ais'), (3, 'Deutsch'), (4, 'Italiano'), (5, 'Espa\u00f1ol')]   # m315: DS system language (firmware), F1 'Language'
LANG_KEY = 'lang'                                                             # m316: the Japanese Sonic Colors: its own setting (Japanese first)
def _lang_rom(path):
    """m316: the Japanese Sonic Colors has all six languages: Japanese is offered first and is its default."""
    try:
        with open(path, 'rb') as f_: f_.seek(12); c_ = f_.read(4)
    except Exception: return False
    if c_ != b'BXSJ': return False
    if 0 not in dict(LANGS): LANGS.insert(0, (0, 'Japanese'))
    globals()['LANG_KEY'] = 'lang_jp'
    if not LANG_ENV:
        v_ = 0
        try:
            import json; v_ = int(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json'))).get('lang_jp', 0) or 0)
        except Exception: pass
        os.environ['SR_LANG'] = str(v_ if v_ in dict(LANGS) else 0)
    return True
LANG_ENV = bool(os.environ.get('SR_LANG'))
def _lang_setting():   # m315 (user: European / US ROMs - pick the language in F1): settings.json 'lang' (DS firmware language 1-5), applied at the next start
    if os.environ.get('SR_LANG'): return int(os.environ['SR_LANG'])
    try:
        import json; v_ = int(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json'))).get('lang', 1) or 1)
    except Exception: v_ = 1
    if v_ not in dict(LANGS): v_ = 1
    os.environ['SR_LANG'] = str(v_); return v_
LANG_SETTING = _lang_setting()
def _lang_of(st):
    d_ = 0 if LANG_KEY == 'lang_jp' else 1
    try: return int(st.get(LANG_KEY, d_) or d_)
    except Exception: return d_
def _rom_region(path):   # m315: 4th letter of the game code: E (USA), P (Europe), J (Japan), ...
    try:
        with open(path, 'rb') as f_: return f_.read(16)[15:16].decode('ascii', 'replace')
    except Exception: return '?'
def _solo_setting():   # Phase 2: F1 'Engine (next start)': settings.json 'solo' true = single emulator (Rush 1 stages; experimental)
    try:
        import json
        pass   # m148: settings.json 'solo' is ignored (single emulator always)
    except Exception: pass
_solo_setting()
_N3F = [False]
_SCRK = {}
_SCRI = [None]; _SCRS = {}; _SCRD = {}   # m245: the last accepted screen's (match score, non-dark match score); per screen tag: the same for the frame; consecutive frames a screen was dropped
_SCRC = {}   # m141: 1x renders per (list, size, scale, x origin)
_LAYK = {}   # m249: per screen tag: [chosen list index, frames since the last check]
def screen_hires_lay(S, lay, cands, scale, tag):
    """m249 (user: stray pixels and slowdown on the menu 3D; rush05-recomp's per-scanline layer approach): the worker exports, per screen, the
    picture with the 3D layer empty and a mask of the pixels where the 3D shows untouched (engine A drawn twice more per line with the 3D line
    empty / an opaque marker; master brightness and 2D in front / blended over it make the mask 0 there). The full-resolution 3D is blended over
    the under-picture by its own alpha on the GPU (n3d_hires): no matching of the 3D against the finished screen, no clean-up, and in the direct
    window no readback. None when this screen shows no live 3D (then the old path runs)."""
    if lay is None or not cands or _n3fail(None): return None
    u_, m_, ln_ = lay
    m_ = np.asarray(m_); bm_ = None                                             # m302: brightened (3..18 = 2 + y) / darkened (21..36 = 20 + y) 3D pixels
    if int(m_.max()) > 1:                                                       #  (Colors results' whitened Sonic): the most common factor goes to the 3D
        hb_ = np.bincount(m_.reshape(-1), minlength=37); hb_[:2] = 0; md_ = int(hb_.argmax())   #  through the recolour lookup, those pixels pass as live 3D
        bm_ = ('b', md_ - 2) if md_ < 20 else ('d', md_ - 20)
        if bm_[1] <= 0: bm_ = None
    if os.environ.get('SR_LAYSAVE'):   # debug (m253): the screen, its under-picture and mask
        from PIL import Image as _I; _LAYK['_n'] = _LAYK.get('_n', 0) + 1
        if _LAYK['_n'] % 20 == 0: _I.fromarray(np.concatenate([np.asarray(S, np.uint8)[..., :3], np.asarray(u_, np.uint8)[..., :3], np.repeat((np.asarray(m_) * 60).astype(np.uint8)[..., None], 3, 2)], 1)).save(os.path.join(os.environ['SR_LAYSAVE'], 'L%s_%05d.png' % (tag, _LAYK['_n'])))
    if int(m_.sum()) < 16: return None
    t0_ = time.perf_counter(); W, H = 256, 192
    st_ = _LAYK.setdefault(tag, [0, 999])
    st_[1] += 1
    def _score(k_, sc_=None):                                                  # m313: how well list k explains this screen's live-3D pixels (None: too few)
        sc_ = scale if sc_ is None else sc_                                    # (m315: the per-frame check renders at 1x: the full-scale render + readback
        ck_ = (id(cands[k_]), W, H, sc_, 0); ce_ = _SCRC.get(ck_)               #  every frame made fades to white stutter)
        if ce_ is not None and ce_[0] is cands[k_]: n1_ = ce_[1]
        else: n1_ = N3MOD_.render(cands[k_], W, H, sc_, 0, 0); _SCRC[ck_] = (cands[k_], n1_)
        if len(_SCRC) > 12: del _SCRC[next(iter(_SCRC))]
        a_ = ((n1_ >> 24) & 31) == 31; sel_ = a_ & (m_ > 0)
        if sel_.sum() < 16: return None
        v_ = n1_[sel_]; sv_ = np.asarray(S, np.int32)[sel_]
        if bm_ is not None:
            c3_ = np.stack([v_ & 255, (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.int32)
            c3_ = c3_ + ((255 - c3_) * bm_[1]) // 16 if bm_[0] == 'b' else c3_ - (c3_ * bm_[1]) // 16
            v_ = (v_ & 0xFF000000) | c3_[:, 0].astype(np.uint32) | (c3_[:, 1].astype(np.uint32) << 8) | (c3_[:, 2].astype(np.uint32) << 16)
        ok_ = (np.abs(sv_[:, 0] - (v_ & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 1] - ((v_ >> 8) & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 2] - ((v_ >> 16) & 255).astype(np.int32)) <= 12)
        if not os.environ.get('SR_LAYPICK_OLD'):
            rv_ = np.stack([(v_ & 255), (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.float32); uv_ = np.asarray(u_, np.float32)[sel_][:, :3]
            r3_ = rv_ - uv_; s3_ = sv_[:, :3].astype(np.float32) - uv_; al_ = np.clip((s3_ * r3_).sum(1) / np.maximum((r3_ * r3_).sum(1), 1.0), 0.0, 1.0)
            ok_ = ok_ | (np.abs(s3_ - al_[:, None] * r3_).max(1) <= 12)
        return float(ok_.mean())
    if (st_[1] < int(os.environ.get('SR_LAY_RECHECK', '120')) and st_[0] < len(cands) and not os.environ.get('SR_LAY_KEEP_OLD')):
        sk_ = _score(st_[0], 1 if not os.environ.get('SR_LAY_KEEPFULL') else None)   # m313 (user video: Rush Adventure opening, a screen flickering to the other screen's
        if sk_ is None or sk_ < 0.6 * (st_[2] if len(st_) > 2 else 1.0): st_[1] = 999   # (well below its score when picked: Colors results' whitened 3D scores ~0.7 throughout)
        if os.environ.get('SR_LAYDBG'): print('LAYKEEP', tag, st_[0], sk_, st_[2] if len(st_) > 2 else None, file=sys.stderr)   #  shot every frame): the kept list is checked every frame; when it no longer explains the
    if st_[1] >= int(os.environ.get('SR_LAY_RECHECK', '120')) or st_[0] >= len(cands):   #  screen (screens drawn in turn, capture), the pick is made again at once
        st_[1] = 0; best_ = None                                               # which exported list the screen shows (the 3D engine draws one frame late)
        for k_ in range(len(cands)):
            ck_ = (id(cands[k_]), W, H, scale, 0); ce_ = _SCRC.get(ck_)
            if ce_ is not None and ce_[0] is cands[k_]: n1_ = ce_[1]
            else: n1_ = N3MOD_.render(cands[k_], W, H, scale, 0, 0); _SCRC[ck_] = (cands[k_], n1_)
            if len(_SCRC) > 12: del _SCRC[next(iter(_SCRC))]
            a_ = ((n1_ >> 24) & 31) == 31; sel_ = a_ & (m_ > 0)
            if sel_.sum() < 16: continue
            v_ = n1_[sel_]; sv_ = np.asarray(S, np.int32)[sel_]
            if bm_ is not None:                                                 # (m302: compare against the brightened / darkened render)
                c3_ = np.stack([v_ & 255, (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.int32)
                c3_ = c3_ + ((255 - c3_) * bm_[1]) // 16 if bm_[0] == 'b' else c3_ - (c3_ * bm_[1]) // 16
                v_ = (v_ & 0xFF000000) | c3_[:, 0].astype(np.uint32) | (c3_[:, 1].astype(np.uint32) << 8) | (c3_[:, 2].astype(np.uint32) << 16)
            ok_ = (np.abs(sv_[:, 0] - (v_ & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 1] - ((v_ >> 8) & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 2] - ((v_ >> 16) & 255).astype(np.int32)) <= 12)
            if not os.environ.get('SR_LAYPICK_OLD'):                          # m253 (user: stray pixels on the Rush 1 zone map's Sonic / Blaze): the map blends the 2D under
                rv_ = np.stack([(v_ & 255), (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.float32); uv_ = np.asarray(u_, np.float32)[sel_][:, :3]   #  the 3D (glass dome) into it:
                r3_ = rv_ - uv_; s3_ = sv_[:, :3].astype(np.float32) - uv_; al_ = np.clip((s3_ * r3_).sum(1) / np.maximum((r3_ * r3_).sum(1), 1.0), 0.0, 1.0)   #  the screen is 3D * a + under * (1 - a)
                ok_ = ok_ | (np.abs(s3_ - al_[:, None] * r3_).max(1) <= 12)      #  per pixel; a list is right when the screen fits such a blend (old exact test: ~43 %, always
            sc_ = float(ok_.mean())                                             #  rejected -> the old screen matching every frame, its stray pixels)
            if os.environ.get('SR_LAYSAVE') and _LAYK.get('_n', 0) % 20 == 0:   # debug (m253): candidate render / mismatch
                from PIL import Image as _I; a_ = n1_.astype(np.uint32); bad_ = np.zeros((H, W), np.uint8); bad_[sel_] = np.where(ok_, 80, 255)
                _I.fromarray(np.concatenate([np.stack([a_ & 255, (a_ >> 8) & 255, (a_ >> 16) & 255], -1).astype(np.uint8), np.repeat(bad_[..., None], 3, 2)], 1)).save(os.path.join(os.environ['SR_LAYSAVE'], 'D%s_%05d_%d.png' % (tag, _LAYK['_n'], k_)))
            if best_ is None or sc_ > best_[0]: best_ = (sc_, k_)
        if os.environ.get('SR_LAYDBG'): print('LAYPICK', tag, len(cands), best_, file=sys.stderr)
        if best_ is None or best_[0] < 0.5: st_[1] = 999; return None
        st_[0] = best_[1]
        s1_ = best_[0] if os.environ.get('SR_LAY_KEEPFULL') else (_score(best_[1], 1) or best_[0])   # m315: the kept list's 1x score at the pick
        if len(st_) < 3: st_.append(s1_)
        else: st_[2] = s1_
    k_ = st_[0]
    if os.environ.get('SR_LAYSAVE') and _LAYK.get('_n', 0) % 20 == 0:   # debug (m253): the full-resolution 3D alone
        from PIL import Image as _I; n1_ = N3MOD_.render(cands[k_], W, H, scale, 0, 0); a_ = n1_.astype(np.uint32)
        _I.fromarray(np.stack([a_ & 255, (a_ >> 8) & 255, (a_ >> 16) & 255, np.minimum(255, ((a_ >> 24) & 31) * 8)], -1).astype(np.uint8)).save(os.path.join(os.environ['SR_LAYSAVE'], 'D%s_%05d.png' % (tag, _LAYK['_n'])))
        N3MOD_.LASTR = [None]
    if getattr(N3MOD_, 'LASTR', [None])[0] != (id(cands[k_]), W, H, scale, 0, 0): N3MOD_.render(cands[k_], W, H, scale, 0, 0, flags=2)   # left on the GPU
    gpu_ = bool(DGL['on'] and N3MOD_.shared() and hasattr(N3MOD_, 'GPUScreens') and not os.environ.get('SR_LAY_READBACK'))
    ul_ = False; mk_ = (m_ == 1).astype(np.uint8)
    if bm_ is not None:
        k9_, y9_ = bm_; f9_ = np.float32(y9_ / 16.0)
        def _bfn(v, sel, wide=True, k9_=k9_, f9_=f9_):
            c = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], -1).astype(np.float32)
            c = c + (255.0 - c) * f9_ if k9_ == 'b' else c * (1.0 - f9_)
            c = np.clip(c + 0.5, 0, 255).astype(np.uint32); return (v & 0xFF000000) | c[..., 0] | (c[..., 1] << 8) | (c[..., 2] << 16)
        if hasattr(N3MOD_, 'set_lut_chan') and not os.environ.get('SR_LUT_SLOW'):   # m315: per-channel table, cached (fades to white stuttered:
            c9_ = np.arange(256, dtype=np.float32); c9_ = c9_ + (255.0 - c9_) * f9_ if k9_ == 'b' else c9_ * (1.0 - f9_)   #  ~70 ms per brightness step)
            N3MOD_.set_lut_chan(('lay-bright', k9_, y9_), np.clip(c9_ + 0.5, 0, 255).astype(np.uint8))
        else: N3MOD_.set_lut(('lay-bright', k9_, y9_), _bfn)
        ul_ = True
        mk_ = np.where(m_ == 1, 1, np.where(m_ > 1, 3, 0)).astype(np.uint8)   # (bit 1: through the lookup)
    r_ = N3MOD_.hires(np.ascontiguousarray(S, np.uint8), np.ascontiguousarray(u_, np.uint8), np.ascontiguousarray(mk_, np.uint8), 0, 0, ul_, W, H, scale, gpu_only=gpu_)
    _SCRS[tag] = (1.0, 1.0)
    if _SECT['on']: _SECT['acc']['scr-lay'] = _SECT['acc'].get('scr-lay', 0.0) + time.perf_counter() - t0_
    return r_
def screen_hires(S, cands, W, H, ox, scale, tag='', keep=None):
    """Addendum 137: full-resolution version of one finished DS screen (or a row of them, W wide) that shows a 3D list - live, or through
    display capture (Rush Adventure / Colors arenas, two-screen view). cands: recent exported lists, newest first. The list whose 1x render
    matches the screen's opaque 3D pixels best is drawn at scale; under translucent 3D the background is recovered from the screen
    (S = 3D * a/31 + bg * (31 - a)/31), under opaque 3D it is the nearest recovered one. Pixels that do not match (sprites, HUD, other
    pictures) stay 1x. Returns (H*scale, W*scale, 3) or None when no list matches."""
    if not cands or _n3fail(None): return None
    bo_ = _SCRB.setdefault(tag, [0, 0])                                       # m133: [frames to skip, failures in a row]: a screen that shows no exported
    if bo_[0] > 0 and not os.environ.get('SR_SCREEN_NOBACKOFF'): bo_[0] -= 1; _SCRS[tag] = None; return None   #  list (menus) is not matched every frame
    t0_ = time.perf_counter()
    ck_ = None
    if not os.environ.get('SR_SCREEN_NOCACHE'):                               # m155: same screen picture and same 3D lists as last frame (static cut-scene
        import hashlib; Sb_ = np.ascontiguousarray(S)                         #  frames): reuse the last result (no render, no readback)
        ck_ = (hashlib.blake2b(Sb_.tobytes(), digest_size=16).digest(), tuple((id(c_), c_.get('vgen')) for c_ in cands), W, H, ox, scale,
               None if keep is None else hashlib.blake2b(np.ascontiguousarray(keep).tobytes(), digest_size=8).digest())
        pc_ = _SCRC2.get(tag)
        if pc_ is not None and pc_[0] == ck_:
            if _SECT['on']: _SECT['acc']['scr-cached'] = _SECT['acc'].get('scr-cached', 0.0) + time.perf_counter() - t0_
            _SCRS[tag] = pc_[2] if len(pc_) > 2 else None; return pc_[1]
    _SCRI[0] = None; r_ = _screen_hires(S, cands, W, H, ox, scale, tag, keep); _SCRS[tag] = _SCRI[0] if r_ is not None else None
    if ck_ is not None:
        if isinstance(r_, N3MOD_.GPUFrame): _SCRC2.pop(tag, None)               # m157: GPU frames live in a ring of textures: never reused
        else: _SCRC2[tag] = (ck_, r_, _SCRS.get(tag))
    if _SECT['on']: _SECT['acc']['scr-hires'] = _SECT['acc'].get('scr-hires', 0.0) + time.perf_counter() - t0_   # m155: two-screen hi-res time in the perf log
    if r_ is None: bo_[1] += 1; bo_[0] = 0 if bo_[1] < 3 else min(15, 1 << min(4, bo_[1] - 3))   # (single misses: no skip, no flicker)
    else: bo_[0] = bo_[1] = 0
    return r_
_SCRB = {}
_COLSTG = [-1e9]   # m203: time of the last stage frame (Colors' results brightness fit runs only shortly after stage play)
_RESNOW = [False]   # m196: this frame is an act-clear results screen (two-screen layout)
def _scr_gpu(tag=''):   # m157: two-screen scenes keep each screen's frame on the GPU (direct window): no readback, no join, no upload
    # m158: only the Colors / Rush Adventure two-screen arenas (Rush 1 arenas switch the renderer between the arena and the screens:
    #  a screen frame on the GPU lost its texture -> the 4x arena broke in the direct window)
    return bool(DGL['on'] and N3MOD_.shared() and hasattr(N3MOD_, 'GPUScreens') and not os.environ.get('SR_SCREEN_READBACK')
                and ((GAME != 'ASC' and str(tag).startswith(('two', 'cbw'))) or (_RESNOW[0] and str(tag).startswith('ds') and not os.environ.get('SR_RES_READBACK'))))   # m196 (user perf log: Rush 1 results 36 ms/frame at 4x): the results' screens stay on the GPU too
def _join_screens(hs_, pics_, scale):
    """m157: the two screens' full-resolution frames -> one frame: a GPUScreens when any is on the GPU, else the stacked arrays."""
    if any(isinstance(h_, N3MOD_.GPUFrame) for h_ in hs_):
        it_ = [h_ if isinstance(h_, N3MOD_.GPUFrame) else (h_ if h_ is not None else N3MOD_.up_bgra(p_, scale)) for h_, p_ in zip(hs_, pics_)]
        return N3MOD_.GPUScreens(it_, sum(p_.shape[0] for p_ in pics_) * scale, pics_[0].shape[1] * scale)
    return np.concatenate([h_ if h_ is not None else N3MOD_.up_bgra(p_, scale) for h_, p_ in zip(hs_, pics_)], 0)
_BBGPAL = {}   # m186: Colors backdrop palettes by file (col_match_bg)
_SCRC2 = {}   # m155: per screen: (key, last result)
_SHT = [0.0]
def _shT(name):   # m157: sub-sections of the per-screen path (perf log 'sh-...')
    if not _SECT['on']: return
    t_ = time.perf_counter(); _SECT['acc']['sh-' + name] = _SECT['acc'].get('sh-' + name, 0.0) + t_ - _SHT[0]; _SHT[0] = t_
def _contd(cand_, out_, S_, bg_):
    """m242: candidate pixels whose screen colour (within 12) continues into out_ within 4 px (and, with bg_, differs there from the
    background estimate by > 8): 2D drawn across the 3D model's edge. Evaluated at the candidates only."""
    ys_, xs_ = np.nonzero(cand_); r_ = np.zeros(len(ys_), bool); h_, w_ = cand_.shape; c_ = S_[ys_, xs_]
    for dy_ in range(-4, 5):
        for dx_ in range(-4, 5):
            yy_ = np.clip(ys_ + dy_, 0, h_ - 1); xx_ = np.clip(xs_ + dx_, 0, w_ - 1); q_ = S_[yy_, xx_]
            t_ = out_[yy_, xx_] & (np.abs(c_ - q_).max(1) <= 12)
            if bg_ is not None: t_ &= np.abs(c_ - bg_[yy_, xx_]).max(1) > 8
            r_ |= t_
    m_ = np.zeros(cand_.shape, bool); m_[ys_[r_], xs_[r_]] = True; return m_


def _mx3(x_): return np.maximum(np.maximum(x_[..., 0], x_[..., 1]), x_[..., 2])   # m244: max over the 3 colour channels (a reduce over a 3-wide axis is slow)
def _al3(x_): return x_[..., 0] & x_[..., 1] & x_[..., 2]

def _contd_vec(cand_, out_, S_, bg_):
    """m244 (user: the character select / 3D cutscenes ran at 17-25 fps at 4x): _contd with the same result, but one batched gather
    instead of 81 passes over the candidates (np.pad 'edge' is the clip of the loop); candidates with no out_ pixel within 4 px skipped."""
    m_ = np.zeros(cand_.shape, bool)
    if not cand_.any() or not out_.any(): return m_
    cand_ = cand_ & (nd.maximum_filter(out_.astype(np.uint8), size=9, mode='nearest') > 0)
    ys_, xs_ = np.nonzero(cand_)
    if not len(ys_): return m_
    P_ = 4; o_ = np.arange(-P_, P_ + 1)
    T_ = np.pad(out_, P_, mode='edge')[ys_[:, None, None] + P_ + o_[None, :, None], xs_[:, None, None] + P_ + o_[None, None, :]]
    i_, a_, b_ = np.nonzero(T_)
    if not len(i_): return m_
    ny_ = ys_[i_] + P_ + o_[a_]; nx_ = xs_[i_] + P_ + o_[b_]; pw_ = ((P_, P_), (P_, P_), (0, 0))
    c_ = S_[ys_[i_], xs_[i_]]; t_ = _mx3(np.abs(c_ - np.pad(S_, pw_, mode='edge')[ny_, nx_])) <= 12
    if bg_ is not None: t_ &= _mx3(np.abs(c_ - np.pad(bg_, pw_, mode='edge')[ny_, nx_])) > 8
    hit_ = np.zeros(len(ys_), bool); hit_[i_[t_]] = True
    m_[ys_[hit_], xs_[hit_]] = True; return m_
_DBGF = [0]
def _screen_hires(S, cands, W, H, ox, scale, tag, keep=None):   # keep: pixels that stay 1x (m149: the screen's sprites, HUD)
    _SHT[0] = time.perf_counter()
    S = np.ascontiguousarray(S, np.uint8); Si = S.astype(np.int32); best = None
    hk_ = _SCRK.setdefault(tag, [])                                           # this screen's last choices: try the expected list first (capture arenas
    order_ = list(range(len(cands)))                                          #  alternate current / previous every frame)
    if len(hk_) >= 2 and len(cands) > 1: exp_ = (1 - hk_[-1]) if hk_[-1] != hk_[-2] else hk_[-1]; order_ = [exp_] + [k for k in order_ if k != exp_]
    elif hk_ and hk_[-1] < len(cands): order_ = [hk_[-1]] + [k for k in order_ if k != hk_[-1]]
    last_ = None
    try:
        for k_ in order_:
            blk_ = cands[k_]; ck_ = (id(blk_), W, H, scale, ox)
            ce_ = _SCRC.get(ck_)                                                   # m141: each list's 1x render is kept (a list is tried for several
            if ce_ is not None and ce_[0] is blk_: n1_ = ce_[1]                    #  frames and both screens: one GPU render + readback per list, not per try)
            else:
                _shT('pre'); n1_ = N3MOD_.render(blk_, W, H, scale, ox, 0); _SCRC[ck_] = (blk_, n1_); _shT('render1x')
                if len(_SCRC) > 12: del _SCRC[next(iter(_SCRC))]
            if _SRF is not None and getattr(_SRF, 'has_match', False) and not os.environ.get('SR_SCREEN_PY'):   # m165: the score in C (same sample, same test)
                nop_, nok_, nsm_ = _SRF.match_score(n1_, S)
                if nop_ < 64: continue
                sc_ = nok_ / nsm_; last_ = k_
                if best is None or sc_ > best[0]: best = (sc_, k_, n1_)
                if sc_ >= 0.8: break
                continue
            oi_ = np.flatnonzero((n1_.reshape(-1) >> 24) & 31 == 31)            # m142: the match score on every 3rd opaque pixel only (full arrays for the chosen list)
            if len(oi_) < 64: continue
            sm_ = oi_[::3]; v_ = n1_.reshape(-1)[sm_]; ok_ = np.zeros(len(sm_), bool); yy_, xx_ = sm_ // W, sm_ % W
            vr_, vg_, vb_ = (v_ & 255).astype(np.int32), ((v_ >> 8) & 255).astype(np.int32), ((v_ >> 16) & 255).astype(np.int32)
            for dy_, dx_ in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):   # m149: 3x3 neighbourhood (rasteriser texel differences)
                sv_ = Si[np.clip(yy_ + dy_, 0, H - 1), np.clip(xx_ + dx_, 0, W - 1)]
                ok_ |= (np.abs(sv_[:, 0] - vr_) <= 12) & (np.abs(sv_[:, 1] - vg_) <= 12) & (np.abs(sv_[:, 2] - vb_) <= 12)
            sc_ = float(ok_.mean())
            last_ = k_
            if best is None or sc_ > best[0]: best = (sc_, k_, n1_)
            if sc_ >= 0.8: break                                              # clearly this one
        if os.environ.get('SR_SCRLOG'): print('SCRMATCH', tag, None if best is None else round(best[0], 3), len(cands), file=sys.stderr)
        bright_ = 0.0
        if GAME == 'BXS' and (time.monotonic() - _COLSTG[0] < 30.0 or os.environ.get('SR_SCREEN_BRIGHTALL')) and best is not None and best[0] < float(os.environ.get('SR_SCREEN_MATCH', '0.35')) and not os.environ.get('SR_SCREEN_NOBRIGHT'):   # m203: only within 30 s after stage play (results); the menus' 3D took 40-60 ms frames (user perf log), as Rush Adventure's intro  #   # (m199: Colors only - user perf log: Rush Adventure's fading intro screens took this path every frame: 4x readback + CPU brightening, 70-80 ms)
            # m194 (user: Colors results, Sonic's screen distorted): the screen shows its 3D brightened (BLDY / master brightness: c + (255 - c) * e),
            # so no list matched and the screen stayed 1x. Fit e on the opaque pixels; if the brightened render matches, use it (the hi-res 3D gets e too).
            n1b0_ = best[2]; op0_ = ((n1b0_ >> 24) & 31) == 31
            if op0_.sum() >= 64:
                rgb0_ = np.stack([n1b0_ & 255, (n1b0_ >> 8) & 255, (n1b0_ >> 16) & 255], -1).astype(np.float64)[op0_]; s0_ = Si[op0_].astype(np.float64)
                den_ = ((255.0 - rgb0_) ** 2).sum(); e_ = float(((s0_ - rgb0_) * (255.0 - rgb0_)).sum() / den_) if den_ > 0 else 0.0
                if 0.04 < e_ < 0.9:
                    v_ = n1b0_.astype(np.uint32); ch_ = [((v_ >> (8 * c)) & 255).astype(np.float64) for c in range(3)]; ch_ = [np.clip(np.round(x_ + (255.0 - x_) * e_), 0, 255).astype(np.uint32) for x_ in ch_]
                    n1t_ = (v_ & 0xFF000000) | ch_[0] | (ch_[1] << 8) | (ch_[2] << 16)
                    if _SRF is not None and getattr(_SRF, 'has_match', False) and not os.environ.get('SR_SCREEN_PY'): nop_, nok_, nsm_ = _SRF.match_score(np.ascontiguousarray(n1t_), S); sct_ = nok_ / max(1, nsm_)
                    else:
                        oi_ = np.flatnonzero(op0_.reshape(-1))[::3]; vv_ = n1t_.reshape(-1)[oi_]; sv_ = Si.reshape(-1, 3)[oi_]
                        sct_ = float(((np.abs(sv_[:, 0] - (vv_ & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 1] - ((vv_ >> 8) & 255).astype(np.int32)) <= 12) & (np.abs(sv_[:, 2] - ((vv_ >> 16) & 255).astype(np.int32)) <= 12)).mean())
                    if os.environ.get('SR_SCRLOG'): print('SCRBRIGHT', tag, 'e %.3f' % e_, 'score %.3f -> %.3f' % (best[0], sct_), file=sys.stderr)
                    if sct_ >= float(os.environ.get('SR_SCREEN_MATCH', '0.35')): best = (sct_, best[1], n1t_); bright_ = e_
        if os.environ.get('SR_SCRDUMP') and best is not None and tag == 'ds0':
            from PIL import Image as _I; v_ = best[2].astype(np.uint32); _I.fromarray(np.concatenate([S, np.stack([v_ & 255, (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.uint8), np.repeat(((((v_ >> 24) & 31) * 8).astype(np.uint8))[..., None], 3, 2)], 1)).save(os.environ['SR_SCRDUMP'].replace('NNN', str(_DBGF[0])))
        if best is None or best[0] < float(os.environ.get('SR_SCREEN_MATCH', '0.35')): return None
        _shT('match')
        sc_, k_, n1_ = best
        _SCRI[0] = (sc_, None)
        if GAME == 'ASC' and sc_ < 0.95 and str(tag).startswith('ds'):         # m245 (user: ghost of the 3D on the skip panel in the emerald cut-scenes and the fly-away): does the screen show any of the 3D's coloured (non-dark) pixels?
            nd_ = np.flatnonzero((((n1_ >> 24) & 31) == 31).reshape(-1) & ((((n1_ & 255) + ((n1_ >> 8) & 255) + ((n1_ >> 16) & 255))) > 60).reshape(-1))
            if len(nd_) >= 64:                                                 # (a black backdrop matches any black screen: that alone says nothing)
                nd_ = nd_[::3]; v_ = n1_.reshape(-1)[nd_]; yy_, xx_ = nd_ // W, nd_ % W; ok_ = np.zeros(len(nd_), bool)
                vr_, vg_, vb_ = (v_ & 255).astype(np.int32), ((v_ >> 8) & 255).astype(np.int32), ((v_ >> 16) & 255).astype(np.int32)
                for dy_, dx_ in ((0, 0), (0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                    sv_ = Si[np.clip(yy_ + dy_, 0, H - 1), np.clip(xx_ + dx_, 0, W - 1)]
                    ok_ |= (np.abs(sv_[:, 0] - vr_) <= 12) & (np.abs(sv_[:, 1] - vg_) <= 12) & (np.abs(sv_[:, 2] - vb_) <= 12)
                _SCRI[0] = (sc_, float(ok_.mean()))
        hk_.append(k_); del hk_[:-4]
        if getattr(N3MOD_, 'LASTR', [None])[0] != (id(cands[k_]), W, H, scale, ox, 0): N3MOD_.render(cands[k_], W, H, scale, ox, 0, flags=2); _shT('renderhi')   # the chosen list must be the one left on the GPU (m141: no readback)
        A_ = ((n1_ >> 24) & 31); ry_ = np.flatnonzero(A_.any(1)); rx_ = np.flatnonzero(A_.any(0))   # m143: the rest on the 3D's bounding box (+26 px) only
        Y0, Y1, X0, X1 = max(0, int(ry_[0]) - 26), min(H, int(ry_[-1]) + 27), max(0, int(rx_[0]) - 26), min(W, int(rx_[-1]) + 27)
        n1b_ = n1_[Y0:Y1, X0:X1]; Sib_ = Si[Y0:Y1, X0:X1]; hb_, wb_ = n1b_.shape
        if os.environ.get('SR_SCREENDUMP') and tag in ('two1', 'two0'): np.savez(os.environ['SR_SCREENDUMP'] + '_' + tag + '.npz', n1=n1b_, S=S[Y0:Y1, X0:X1])
        Sm_ = S[Y0:Y1, X0:X1]
        nbr_ = GAME == 'ASC' and not os.environ.get('SR_SCREEN_NBR_OLD') and (os.environ.get('SR_SCREEN_NBR_ALL') or int((A_ == 31).sum()) < 0.9 * A_.size)    # m242: Rush 1 only (its character-select / menu models; Colors and SRA unchanged); m245 (user: blue outline on Sonic in the cut-scenes): not for a 3D scene with a full-screen opaque backdrop (SR_SCREEN_NBR_ALL=1: m244)
        if nbr_:                                                              # m242 (user: distortion behind the Rush 1 character-select models at 4x)
            a9_ = (n1b_ >> 24) & 31; op9_ = a9_ == 31; hb9_, wb9_ = a9_.shape
            Sb9_ = Sm_.astype(np.int16); rg9_ = np.stack([n1b_ & 255, (n1b_ >> 8) & 255, (n1b_ >> 16) & 255], -1).astype(np.int16)
            src9_ = ~nd.binary_dilation(a9_ > 0, iterations=2)                 # clean background: >= 2 px clear of the 3D (not the DS's outline / edge blend)
            if src9_.any() and not src9_.all(): by9_, bx9_ = nd.distance_transform_edt(~src9_, return_distances=False, return_indices=True)
            else: by9_ = bx9_ = None
            cy_, cx_ = np.nonzero(op9_ & (_mx3(np.abs(Sb9_ - rg9_)) > 12))  # opaque 3D the screen shows a few levels off (the DS's lighting rounding) or one
            if len(cy_):                                                      #  pixel apart (the model turning): 3D, not 'unexplained' (it stayed 1x: blocky
                yy_ = cy_[:, None, None] + 1 + np.arange(-1, 2)[None, :, None]; xx_ = cx_[:, None, None] + 1 + np.arange(-1, 2)[None, None, :]   # (m244: the 3x3 neighbours of every candidate in one gather)
                ok_ = (np.pad(op9_, 1, mode='edge')[yy_, xx_] & (_mx3(np.abs(Sb9_[cy_, cx_][:, None, None, :] - np.pad(rg9_, ((1, 1), (1, 1), (0, 0)), mode='edge')[yy_, xx_])) <= 40)).reshape(len(cy_), -1).any(1)   # any 3x3 neighbour (opaque 3D) within 40 of the screen colour
                fix_ = np.zeros(op9_.shape, bool); fix_[cy_[ok_], cx_[ok_]] = True   #  patches in the hi-res model)
                if fix_.any(): fix_ &= ~_contd_vec(fix_, src9_, Sb9_, None)       # 2D drawn in front (the black ring over the shoes) continues outside: stays 2D
                if fix_.any(): Sm_ = Sm_.copy(); Sm_[fix_] = rg9_[fix_].astype(Sm_.dtype); Sib_ = Sib_.copy(); Sib_[fix_] = rg9_[fix_]
            rng_ = (a9_ == 0) & ~src9_                                        # the fringe just outside the model: a blend of the edge and the background stayed
            if by9_ is not None and rng_.any():                               #  1x around the hi-res model. A fringe pixel whose colour lies between its
                ry_, rx_ = np.nonzero(rng_); bg_ = Sb9_[by9_[ry_, rx_], bx9_[ry_, rx_]]; c_ = Sb9_[ry_, rx_]   #  background and a neighbouring model colour takes the background
                O_ = np.pad(op9_, 2, mode='edge')[ry_[:, None, None] + 2 + np.arange(-2, 3)[None, :, None], rx_[:, None, None] + 2 + np.arange(-2, 3)[None, None, :]].reshape(len(ry_), 25)   # m244: the 5x5 in one gather
                hit_ = O_.any(1); k_ = O_.argmax(1); mc_ = c_.copy(); hi_ = np.flatnonzero(hit_)   # first model pixel in the old loop's scan order (dy outer, dx inner)
                if len(hi_): mc_[hi_] = Sb9_[np.clip(ry_[hi_] + k_[hi_] // 5 - 2, 0, hb9_ - 1), np.clip(rx_[hi_] + k_[hi_] % 5 - 2, 0, wb9_ - 1)]
                mix_ = hit_ & _al3((c_ >= np.minimum(bg_, mc_) - 16) & (c_ <= np.maximum(bg_, mc_) + 16)) & (_mx3(np.abs(c_ - bg_)) > 8)
                if mix_.any():
                    mm_ = np.zeros(rng_.shape, bool); mm_[ry_[mix_], rx_[mix_]] = True
                    bgf_ = Sb9_[by9_, bx9_]; mm_ &= ~_contd_vec(mm_, src9_, Sb9_, bgf_)   # (2D whose colour continues away from the model is not fringe)
                    if mm_.any():
                        Sm_ = Sm_.copy() if not Sm_.flags.writeable or np.shares_memory(Sm_, S) else Sm_; Sm_[mm_] = bgf_[mm_].astype(Sm_.dtype)
                        Sib_ = Sib_.copy(); Sib_[mm_] = bgf_[mm_]
        def _clean_und(und_box_):                                             # m242: the background behind the model from clean pixels only (>= 2 px clear of
            if not nbr_ or by9_ is None: return und_box_                      #  the 3D: not the DS's outline / edge blend, which put navy / blue streaks into
            a8_ = (n1b_ >> 24) & 31; cov_ = nd.binary_dilation(a8_ > 0, iterations=1)   #  every gap the 4x model leaves); real translucent areas (>= 5 px thick)
            tra_ = nd.binary_opening((a8_ > 0) & (a8_ < 31), iterations=2)            #  keep their own estimate
            r8_ = np.array(und_box_, copy=True); m8_ = cov_ & ~tra_; Sb8_ = Sfull_[Y0:Y1, X0:X1]; r8_[m8_] = Sb8_[by9_, bx9_][m8_]; return r8_
        Sfull_ = S
        if not np.shares_memory(Sm_, S): Sfull_ = S.copy(); Sfull_[Y0:Y1, X0:X1] = Sm_   # m242: the fixed fringe for the 1x part too
        cm_ = _SRF.screen_masks(n1b_, Sm_) if (_SRF is not None and getattr(_SRF, 'has_masks', False) and not os.environ.get('SR_SCREEN_PY')) else None
        if cm_ is not None:                                                    # m146: the steps below in C (native/srfast), one pass
            show_ = np.zeros((H, W), np.uint8); show_[Y0:Y1, X0:X1] = cm_[1]; undf_ = Sfull_.copy(); undf_[Y0:Y1, X0:X1] = _clean_und(cm_[0])
            if os.environ.get('SR_SCREENLOG'): print('SCREENHI', tag, 'list', -k_, 'match %.2f' % sc_, int(show_.sum()), file=sys.stderr)
            if keep is not None: show_[keep] = 0
            if os.environ.get('SR_SCREENDUMP') and tag == 'two1': np.savez(os.environ['SR_SCREENDUMP'] + '_m.npz', show=show_, keep=(keep if keep is not None else np.zeros(1)), S=S, und=undf_)
            _shT('masks'); r_ = N3MOD_.hires(Sfull_, undf_, show_, 0, 0, False, W, H, scale, gpu_only=_scr_gpu(tag) and not bright_); _shT('hires'); return _bright_hi(r_, show_, scale, bright_)
        a_ = ((n1b_ >> 24) & 31).astype(np.int32); op_ = a_ == 31
        rg_ = np.stack([n1b_ & 255, (n1b_ >> 8) & 255, (n1b_ >> 16) & 255], -1).astype(np.int32)
        d_ = np.abs(Sib_ - rg_); mop_ = op_ & (d_[..., 0] <= 12) & (d_[..., 1] <= 12) & (d_[..., 2] <= 12)
        tr_ = (a_ > 0) & (a_ < 31); und_ = Sib_.copy()
        if tr_.any():
            af_ = a_[tr_][:, None]; u_ = (Sib_[tr_] * 31 - rg_[tr_] * af_) // np.maximum(31 - af_, 1)
            ok_ = (u_ >= -12).all(1) & (u_ <= 267).all(1); und_[tr_] = np.clip(u_, 0, 255); trv_ = np.zeros_like(tr_); trv_[tr_] = ok_
        else: trv_ = tr_
        src_ = trv_ | (a_ == 0)                                               # pixels whose background colour is known
        if src_.any() and (~src_).any():
            _, (iy_, ix_) = nd.distance_transform_edt(~src_, return_indices=True); und_ = und_[iy_, ix_]
        mis_ = (a_ == 31) & ~mop_                                              # opaque 3D the screen does not show: keep only solid areas (sprites, banners,
        if mis_.any(): mis_ = nd.binary_opening(mis_, iterations=int(os.environ.get('SR_SCREEN_OPEN', '1')))   #  other pictures); 1-2 px speckles are the DS's own rounding
        showb_ = ((a_ == 31) & ~mis_) | trv_
        showb_ |= (a_ == 0) & nd.binary_dilation(showb_, iterations=1)        # silhouette edges may grow into the next 1x pixel
        show_ = np.zeros((H, W), bool); show_[Y0:Y1, X0:X1] = showb_
        undf_ = Sfull_.copy(); undf_[Y0:Y1, X0:X1] = _clean_und(und_)
        if os.environ.get('SR_SCREENLOG'): print('SCREENHI', tag, 'list', -k_, 'match %.2f' % sc_, int(show_.sum()), file=sys.stderr)
        if keep is not None: show_[keep] = False
        return _bright_hi(N3MOD_.hires(Sfull_, undf_.astype(np.uint8), show_.astype(np.uint8), 0, 0, False, W, H, scale, gpu_only=_scr_gpu(tag) and not bright_), show_, scale, bright_)
    except Exception as e_:
        _n3fail(e_); return None
def _bright_hi(r_, show_, scale, e_):
    """m194: the screen's brightening (fitted by _screen_hires) applied to the hi-res 3D pixels of its frame."""
    if not e_ or not isinstance(r_, np.ndarray): return r_
    sh_ = np.asarray(show_).astype(bool)
    if sh_.shape[0] * scale != r_.shape[0] or sh_.shape[1] * scale != r_.shape[1] or not sh_.any(): return r_
    if os.environ.get('SR_BRIGHT_OLD'):
        m_ = np.repeat(np.repeat(sh_, scale, 0), scale, 1); c_ = r_[..., :3]; v_ = c_[m_].astype(np.float32); c_[m_] = np.clip(v_ + (255.0 - v_) * e_, 0, 255).astype(np.uint8); return r_
    # m221 (user perf log: Colors act-clear results 53 ms / frame at 4x, 36 ms of it here): a 256-entry table on the 3D's bounding box only
    ry_ = np.flatnonzero(sh_.any(1)); rx_ = np.flatnonzero(sh_.any(0)); y0, y1, x0, x1 = int(ry_[0]), int(ry_[-1]) + 1, int(rx_[0]), int(rx_[-1]) + 1
    v0_ = np.arange(256, dtype=np.float32); lut_ = np.clip(v0_ + (255.0 - v0_) * np.float32(e_), 0, 255).astype(np.uint8)   # (as the old per-pixel float32 formula)
    if _SRF is not None and getattr(_SRF, 'has_bright', False) and r_.flags['C_CONTIGUOUS'] and r_.dtype == np.uint8 and r_.ndim == 3:
        m8_ = np.ascontiguousarray(sh_, dtype=np.uint8)
        _SRF.L.sr_bright(r_.ctypes.data, r_.strides[0], r_.shape[2], m8_.ctypes.data, sh_.shape[1], y0, y1, x0, x1, int(scale), lut_.ctypes.data); return r_
    h_, w_ = y1 - y0, x1 - x0; c_ = r_[y0 * scale:y1 * scale, x0 * scale:x1 * scale, :3]
    c5_ = c_.reshape(h_, scale, w_, scale, 3)                                  # (a view when r_ is contiguous: the mask broadcasts, no repeat)
    if np.shares_memory(c5_, r_): np.copyto(c5_, lut_[c5_], where=sh_[y0:y1, x0:x1][:, None, :, None, None])
    else: m_ = np.repeat(np.repeat(sh_[y0:y1, x0:x1], scale, 0), scale, 1)[..., None]; c_[...] = np.where(m_, lut_[c_], c_)
    return r_
_D3 = {'f': None, 'n': 0}
def _d3log(msg):
    """m297: 3D resolution diagnostics (user: 3D in bosses / menus / cut-scenes stays 1x on their PC, not here): wide/diag3d.txt, rewritten
    each session, at most 600 lines: which path drew each two-screen 3D frame (held art / matched hi-res / 1x) and every failure."""
    try:
        if _D3['f'] is None:
            _D3['f'] = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'diag3d.txt'), 'w')
            _D3['f'].write('# build %s native3d %s scale %d use %s\n' % (BUILD, NATIVE3D, NATIVE_SCALE, NATIVE_USE))
        if _D3['f'] and _D3['n'] < 600: _D3['n'] += 1; _D3['f'].write(msg + '\n'); _D3['f'].flush()
    except Exception: _D3['f'] = False
def _n3fail(e):   # Addendum 136: the native renderer failed (no OpenGL 3.3, driver error): normal 3D for the rest of the session
    if e is not None and not _N3F[0]: _N3F[0] = True; print('native 3D disabled for this session:', e, flush=True); globals()['NATIVE_USE'] = False
    return _N3F[0]
SOLO = os.environ.get('SR_SOLO', '1') not in ('0', '')   # m148: the single emulator is the engine (SR_SOLO=0: the old six-emulator build, development only)   # Phase 2 (PHASE2_SINGLE_EMULATOR.md): one emulator; sprites from its single wide pass, 3D from the native renderer
NATIVE3D = bool(os.environ.get('SR_WIDE3D') or os.environ.get('SR_NATIVE_SCALE') or SOLO)   # Addendum 135: the centre worker exports its 3D list (native 3D renderer)
NATIVE_SCALE = int(os.environ.get('SR_NATIVE_SCALE', '1') or 1); NATIVE_USE = NATIVE3D and not os.environ.get('SR_NATIVE_CMPONLY')   # Addendum 135: the native 3D replaces the stitched worker 3D
PASSREC = (lambda p_: (p_[0], int(p_[1]), int(p_[2]), []) if len(p_) == 3 else None)(os.environ.get('SR_PASSREC', '').split(':'))   # SR_PASSREC=file:first_frame:count (Addendum 117)
BDLOG = [] if os.environ.get('SR_BDLOG') else None
AURALOG = [] if os.environ.get('SR_AURALOG') else None   # Addendum 121: per frame (frame, 2D sprite pixels recoloured gold, of them outside the player's reach)
UW_FRAC = float(os.environ.get('SR_UW_FRAC', '0.25'))
OBJ_WH = (((8, 8), (16, 16), (32, 32), (64, 64)), ((16, 8), (32, 8), (32, 16), (64, 32)), ((8, 16), (8, 32), (16, 32), (32, 64)), ((8, 8), (8, 8), (8, 8), (8, 8)))   # OBJ shape x size
SRA_BD_ONEIMAGE = set(os.environ.get('SR_SRA_BD_ONEIMAGE', 'z2').split(','))   # m261: Rush Adventure zones whose backdrop is one continuous picture
COL_BANDS = set(os.environ.get('SR_COL_BANDS', 'z21,z22,z41,z42,z32').split(','))   # m259b: Colors stages whose DS backdrop has parts at different speeds   # Addendum 120: share of terrain palette entries that must differ before the live palette recolours the terrain
SEAMLOG = [] if os.environ.get('SR_SEAMLOG') else None   # Addendum 89: sprite seam audit -> SR_SEAMLOG file (frame D1 D2 engine pixels mismatched)

class AudioOut:
    """Plays the centre worker's DS audio (48 kHz stereo s16). Chunks of ~2 frames are queued one ahead on a mixer channel; if more than
    0.2 s piles up (the game ran slower than real time) the oldest audio is dropped so sound never lags the picture."""
    CH = 1600 * 4
    def __init__(self):
        import pygame
        pygame.mixer.init(48000, -16, 2, 512); self.pg = pygame; self.ch = pygame.mixer.Channel(0); self.buf = bytearray()
        fr, sz, chn = pygame.mixer.get_init(); self.rate = fr                    # the device may give another rate (e.g. 44100): the emulator then outputs at this rate
        if sz != -16 or chn != 2: raise RuntimeError('mixer opened as %r' % (pygame.mixer.get_init(),))
        self.CH = int(fr / 30) * 4
        self.sfx = None; self.sfx_pos = 0
    def play_sfx(self, arr):
        """m262: a short effect (int16 stereo at self.rate) mixed into the game audio from the next pushed chunk on."""
        self.sfx = arr; self.sfx_pos = 0
    def push(self, pcm):
        if not pcm: return
        if self.sfx is not None:                                             # m262: mix the pending effect into this chunk (clipped)
            pc_ = np.frombuffer(pcm, np.int16).reshape(-1, 2).astype(np.int32); n_ = min(len(pc_), len(self.sfx) - self.sfx_pos)
            pc_[:n_] += self.sfx[self.sfx_pos:self.sfx_pos + n_]; self.sfx_pos += n_
            if self.sfx_pos >= len(self.sfx): self.sfx = None
            pcm = np.clip(pc_, -32768, 32767).astype(np.int16).tobytes()
        self.buf += pcm
        if len(self.buf) > self.rate * 4 // 5: del self.buf[:len(self.buf) - self.rate * 4 // 10]
        while len(self.buf) >= self.CH and self.ch.get_queue() is None:
            snd = self.pg.mixer.Sound(buffer=bytes(self.buf[:self.CH])); del self.buf[:self.CH]
            if self.ch.get_busy(): self.ch.queue(snd)
            else: self.ch.play(snd)

SUPER_SFX_GAMES = tuple(os.environ.get('SR_SUPER_SFX_GAMES', 'ASC,A3Y,BXS').split(','))   # m262: Rush 1 / Rush Adventure; m289: Colors too (it has no such sound: Rush's is used)
SUPER_SFX_ST = {'off': 0, 'n': 0}
_SUPER_SFX = {}
_SFXGEN = {'pcm': None, 'rate': 48000, 'state': 'idle', 'src': ''}
def _sfx_prepare(romdir):
    """m289: the super-transformation sound is not shipped: it is rendered on this machine from the user's own Sonic Rush ROM (sr.nds;
    else Rush Adventure's sra.nds) next to the game ROMs - Rush's SE_Item (Rush Adventure: SE_Item_on) via sdat_render - and cached in
    <rom folder>/cache/super_transform_sfx.wav. Runs in a background thread at start (first time ~1 s)."""
    if _SFXGEN['state'] != 'idle': return
    _SFXGEN['state'] = 'busy'
    def run_():
        try:
            import wave
            cd_ = os.path.join(romdir, 'cache'); cf_ = os.environ.get('SR_SUPER_SFX_FILE') or os.path.join(cd_, 'super_transform_sfx.wav')
            if os.path.exists(cf_):
                w_ = wave.open(cf_); a_ = np.frombuffer(w_.readframes(w_.getnframes()), np.int16).reshape(-1, w_.getnchannels())
                if a_.shape[1] == 1: a_ = np.repeat(a_, 2, 1)
                _SFXGEN.update(pcm=a_, rate=w_.getframerate(), state='done', src=cf_); return
            import sdat_render
            for rn_ in ('sr.nds', 'sra.nds'):
                rp_ = os.path.join(romdir, rn_)
                if not os.path.exists(rp_): continue
                a_, nm_ = sdat_render.render(rp_, rate=48000)
                if a_ is None: continue
                try:
                    os.makedirs(cd_, exist_ok=True); w_ = wave.open(cf_, 'wb'); w_.setnchannels(2); w_.setsampwidth(2); w_.setframerate(48000); w_.writeframes(a_.tobytes()); w_.close()
                except Exception as e_: print('super sound cache not written:', e_, file=sys.stderr)
                _SFXGEN.update(pcm=a_, rate=48000, state='done', src=nm_); print('super transformation sound made from', rn_, '(' + nm_ + ')', flush=True); return
            _SFXGEN['state'] = 'fail'; print('super transformation sound: no sr.nds / sra.nds next to the ROM - no sound', file=sys.stderr)
        except Exception as e_: _SFXGEN['state'] = 'fail'; print('super transformation sound not made:', e_, file=sys.stderr)
    import threading; threading.Thread(target=run_, daemon=True).start()
def _super_sfx(rate):
    """The cached / rendered sound as int32 stereo at the mixer rate, volume SR_SUPER_SFX_VOL (None until ready)."""
    if rate in _SUPER_SFX: return _SUPER_SFX[rate]
    if _SFXGEN['pcm'] is None: return None
    a_ = _SFXGEN['pcm'].astype(np.float64); r_ = _SFXGEN['rate']
    n_ = int(round(len(a_) * rate / r_)); t_ = np.arange(n_) * (r_ / rate)
    a_ = np.stack([np.interp(t_, np.arange(len(a_)), a_[:, c_]) for c_ in (0, 1)], 1) * float(os.environ.get('SR_SUPER_SFX_VOL', '1.0'))
    arr_ = np.round(a_).astype(np.int32); _SUPER_SFX[rate] = arr_; return arr_

GFX_MODES = ['windowed', 'borderless']
GFX_LANG = [False]   # m315: the F1 'Language' row (European / US ROMs)
def _gfx_n(): return 8 if GFX_LANG[0] else 7
GFX_LABEL = {'windowed': 'Windowed', 'borderless': 'Borderless fullscreen'}
SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json')
NATIVE_OPTS = (0, 2, 3, 4); NATIVE_LABEL = {0: 'Off (DS 3D)', 2: 'Native 2x', 3: 'Native 3x', 4: 'Native 4x (4K)'}   # Addendum 136
FILTERS = ('sharp', 'smooth', 'pixel')   # Addendum 41: scaling filter (sharp = 3x nearest prescale, then GPU bilinear)
FILTER_LABEL = {'sharp': 'Sharp bilinear', 'smooth': 'Smooth (bilinear)', 'pixel': 'Pixel (nearest)'}
def prescale(st): return 2 if st.get('filter', 'smooth') == 'sharp' else 1   # 2x (was 3x): the CPU enlarge + bigger upload cost frames (Addendum 44)
def load_settings():
    import json
    st = {'display': 'windowed', 'vsync': True, 'menus': 'side', 'filter': 'smooth', 'gpu': True}
    try: st.update(json.load(open(SETTINGS_PATH)))
    except Exception: pass
    if st['display'] not in GFX_MODES: st['display'] = 'windowed'
    if st.get('filter') not in FILTERS: st['filter'] = 'sharp'
    if st.get('colview_rev') != 257: st.pop('unsqueeze', None); st['colview_rev'] = 257   # m257 (user): Colors starts in "As on DS"; a view saved by older builds is reset once
    return st
def _wb_save(st, flags):
    """m308: Colors 'Widescreen bosses' (cheat bit 128) is remembered between runs."""
    try:
        if GAME == 'BXS' and isinstance(st, dict) and bool(st.get('col_wideboss', True)) != bool(flags & 128): st['col_wideboss'] = bool(flags & 128); save_settings(st)
    except Exception: pass
def save_settings(st):
    import json
    try: json.dump(st, open(SETTINGS_PATH, 'w'), indent=1)
    except Exception: pass
_HZ = []
def _hz60():
    """Addendum 61: True when the desktop runs at ~60 Hz, so VSync alone paces the game at the DS's 60 fps."""
    if not _HZ:
        try:
            import pygame; r_ = pygame.display.get_desktop_refresh_rates()[0]; _HZ.append(58 <= r_ <= 61)
        except Exception: _HZ.append(False)
    return _HZ[0]
_PACE = [None]
def _pace60():
    """m180 (user perf log, Rush Adventure Dino boss, direct window, 57.7 fps): clock.tick(60) pads a short frame to 16.7 ms but never
    gives back the time a long one took, so heavy / light frame pairs (3D every second frame: ~20 + ~10 ms) averaged 17.3 ms. Each frame
    now ends at its own slot on a fixed 60 Hz schedule: a light frame makes up for the heavy one before it. More than 2 frames behind
    (loading, a hitch): the schedule restarts from now (no burst of fast frames)."""
    now_ = time.perf_counter(); t_ = _PACE[0]
    if t_ is None or now_ - t_ > 2.0 / 60: _PACE[0] = now_; return
    t_ += 1.0 / 60; _PACE[0] = t_; d_ = t_ - now_
    if d_ <= 0: return
    if d_ > 0.002: time.sleep(d_ - 0.0015)
    while time.perf_counter() < t_: pass
def _hz_desc():   # m182: the desktop refresh rate(s) for the perf log header
    try:
        import pygame; return '/'.join('%d Hz' % r_ for r_ in pygame.display.get_desktop_refresh_rates()) + (' (60 Hz path)' if _hz60() else '')
    except Exception as e_: return 'refresh unknown (%s)' % str(e_)[:40]
DGL = {'on': False, 'ui': None, 'desc': None, 'fill': (0, 0, 0), 'map': (0.0, 0.0, 1.0), 'linear': True, 'frames': 0}   # Addendum 140: direct OpenGL window
def _dgl_log(msg):   # m131: direct-window diagnostics (console + wide/direct_gl_log.txt)
    print('direct OpenGL window:', msg, flush=True)
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'direct_gl_log.txt'), 'a') as f_: f_.write(time.strftime('%Y-%m-%d %H:%M:%S ') + msg + '\n')
    except Exception: pass
BUILD = 'm316'
def want_direct(st):
    if st.get('direct_gl') is False and st.get('direct_gl_auto') and st.get('direct_gl_auto') != BUILD:   # m133: switched off automatically by an older
        st['direct_gl'] = True; st.pop('direct_gl_auto', None); _dgl_log('new build %s: trying the direct path again' % BUILD)   #  build: one new try
    return _want_direct(st)
def _want_direct(st): return NATIVE3D and NATIVE_SCALE > 1 and st.get('direct_gl', True) and os.environ.get('SR_DIRECT_GL', '1') != '0'
def _dgl_wait():
    """m134: wait for the frame being presented on the compose thread (own presentation)."""
    f_ = DGL.get('pfut'); DGL['pfut'] = None
    if f_ is not None:
        try: f_.result()
        except Exception as e_: print('direct window present failed:', e_, flush=True)
def _dgl_after(ok_, map_, desc_, own_):
    DGL['map'] = map_; DGL['frames'] += 1; kinds_ = '+'.join(it_[0] for it_ in (desc_ or ())) or 'none'
    if DGL['frames'] in (1, 60, 300) or (ok_ is None and DGL['frames'] < 5): _dgl_log('frame %d%s: %s, drawn %s | %s' % (DGL['frames'], ' (own context)' if own_ else '', kinds_, ok_, N3MOD_.status()))
    if own_ and ok_ is None and (getattr(N3MOD_, '_CFG', [None])[0] is None or DGL.get('ownfail', 0) < 30):   # m152: before the renderer exists (frame 1), or a few refusals: try again next frame
        DGL['ownfail'] = DGL.get('ownfail', 0) + (0 if getattr(N3MOD_, '_CFG', [None])[0] is None else 1); return
    if own_ and ok_ is not None: DGL['ownfail'] = 0
    if own_ and ok_ is None:                                              # m134: own presentation refused: the window context draws from now on
        DGL['own'] = False; N3MOD_.OWN[0] = False; _dgl_log('own-context presentation not available here; using the window context | %s' % N3MOD_.status()); return
    if ok_ is None and DGL['frames'] >= 3 and not DGL.get('own') and not DGL.get('cantdraw') and DGL.get('st') is not None:   # m131: the window cannot draw at all: compatible path from the next start
        DGL['cantdraw'] = True; DGL['st']['direct_gl'] = False; DGL['st']['direct_gl_pending'] = False; DGL['st']['direct_gl_auto'] = BUILD; save_settings(DGL['st'])
        _dgl_log('the direct window cannot draw here; the next start uses the compatible display path')
    if DGL['frames'] == 60 and DGL.get('st') is not None and DGL['st'].get('direct_gl_pending'):   # 1 s of frames shown: the direct path works here (m133: was 5 s)
        DGL['st']['direct_gl_pending'] = False; DGL['st']['direct_gl_fails'] = 0; save_settings(DGL['st'])
def _flip(wait=True):
    """Present the frame: direct OpenGL window (frame textures + overlay, no readback) or the SDL path (Addendum 140).
    m134: on Windows the renderer's own context draws and swaps the window on the compose thread (no cross-thread GL work: a shared
    context stalled for the window thread's VSync wait). wait=False: the frame is presented after the running compose (main loop)."""
    import pygame
    if DGL['on']:
        _dgl_wait()
        try:
            dw_, dh_ = pygame.display.get_window_size(); DGL['wsize'] = (dw_, dh_)
            if DGL.get('own'):
                ov_ = N3MOD_.overlay(DGL['ui'], DGL.get('ovr')) or (); DGL['ovr_prev'] = DGL.get('ovr'); desc_ = list(DGL['desc'] or ()); fill_ = DGL['fill']; lin_ = DGL['linear']; vs_ = bool((DGL.get('st') or {}).get('vsync', True)) and not DGL.get('scr_novs')
                def job_():
                    t_ = time.perf_counter()
                    try: ok_, map_ = N3MOD_.present(desc_, fill_, DGL['ui'], dw_, dh_, lin_, own=True, vsync=vs_, ov=ov_)
                    except Exception as e_: print('own-context present failed:', e_, flush=True); ok_, map_ = None, DGL['map']   # m136: falls back to the window context
                    DGL['pt'] = DGL.get('pt', 0.0) + time.perf_counter() - t_; _dgl_after(ok_, map_, desc_, True)
                    if ok_ is None: DGL['redo'] = True
                f_ = _CEX.submit(job_)
                if wait or os.environ.get('SR_DGL_WAIT'): DGL['pfut'] = f_; _dgl_wait()
                else: DGL['pfut'] = f_
                if not DGL.pop('redo', False): return                     # (a refused frame is drawn again below by the window context)
            ov2_ = N3MOD_.overlay(DGL['ui'], DGL.get('ovr')) or (); DGL['ovr_prev'] = DGL.get('ovr'); ok_, map_ = N3MOD_.present(DGL['desc'], DGL['fill'], DGL['ui'], dw_, dh_, DGL['linear'], ov=ov2_); _dgl_after(ok_, map_, DGL['desc'], False)
        except Exception as e_: print('direct window present failed:', e_, flush=True)
        _gl_swap(); return
    pygame.display.flip()
_SDLS = [None]
def _gl_swap():
    """m152: swap the OpenGL window through SDL directly (ctypes releases the interpreter lock while the driver waits for VSync;
    pygame.display.flip() kept it, so the compose thread stalled ~9 ms per frame at its next native call). Falls back to pygame."""
    import pygame
    if _SDLS[0] is None:
        _SDLS[0] = False
        if not os.environ.get('SR_PYGAME_FLIP'):
            try:
                import ctypes
                d_ = os.path.dirname(pygame.__file__); names_ = ['SDL2.dll'] if sys.platform == 'win32' else ['libSDL2-2.0.so.0']
                for n_ in names_:
                    pth_ = os.path.join(d_, n_)
                    try: L_ = ctypes.CDLL(pth_ if os.path.exists(pth_) else n_); break
                    except OSError: L_ = None
                if L_ is not None:
                    L_.SDL_GL_GetCurrentWindow.restype = ctypes.c_void_p; L_.SDL_GL_SwapWindow.argtypes = [ctypes.c_void_p]
                    _SDLS[0] = L_
            except Exception: _SDLS[0] = False
    L_ = _SDLS[0]
    if L_:
        w_ = L_.SDL_GL_GetCurrentWindow()
        if w_: L_.SDL_GL_SwapWindow(w_); return
    pygame.display.flip()
def _art_pair(comp, img):
    """m294 (user: every Colors screen at the new scale, menus and two-screen scenes too): the two DS screens of a two-screen Colors
    picture, each squeezed screen replaced by the worker's art-width picture (192 x 340: the game's 340-column world drawn 1:1, its
    sprites and affine BGs at art scale). Rows the worker did not draw at art width keep the DS row, centred. -> [arr or None] x 2."""
    if GAME != 'BXS' or os.environ.get('SR_COL_ARTSCR_OFF') or not os.environ.get('SR_COL_MENU_ART') or img is None or getattr(img, 'shape', (0, 0))[:2] != (384, 256): return None   # m302 (user: menus as the native DS design, uniformly scaled): the art-width menus only with SR_COL_MENU_ART=1
    a2 = getattr(comp, '_art2', None) or (None, None)   # (every Colors two-screen picture takes this layout: one size for all menus)
    out = []
    for s_ in (0, 1):
        if a2[s_] is None: out.append(None); continue
        a_ = np.array(a2[s_][0]); bad_ = a2[s_][1] == 0
        if bad_.any(): a_[bad_] = 0; a_[bad_, 42:298] = np.asarray(img)[s_ * 192:(s_ + 1) * 192, :, :3][bad_]
        out.append(a_)
    return out
class _NPCV:
    """m309 (user: m308's arena hi-res fell back to 1x and pausing crashed): the bundled Windows Python has no OpenCV - m308's arena code
    imported cv2. The few calls it needs, in numpy only (same names / argument order as cv2, so the code reads the same)."""
    INTER_AREA, INTER_NEAREST, COLOR_RGB2GRAY, TM_CCOEFF_NORMED = 3, 0, 7, 5
    @staticmethod
    def resize(a, size, interpolation=0):
        a = np.asarray(a); w, h = int(size[0]), int(size[1]); H, W = a.shape[:2]
        if interpolation == 3 and H % h == 0 and W % w == 0:                 # area: block means (whole-number factors only)
            fy, fx = H // h, W // w; b = a.reshape((h, fy, w, fx) + a.shape[2:]).astype(np.float32).mean(axis=(1, 3))
            return np.clip(b + 0.5, 0, 255).astype(a.dtype) if a.dtype == np.uint8 else b.astype(a.dtype)
        ys = np.minimum((np.arange(h) * H) // max(1, h), H - 1); xs = np.minimum((np.arange(w) * W) // max(1, w), W - 1)
        return np.ascontiguousarray(a[ys][:, xs])
    @staticmethod
    def cvtColor(a, code=7):
        a = np.asarray(a, np.float32); return np.clip(a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114 + 0.5, 0, 255).astype(np.uint8)
    @staticmethod
    def matchTemplate(img, tpl, method=5):
        try: import scipy.fft as _F; fk_ = {'workers': 2}
        except Exception: _F = np.fft; fk_ = {}
        I = np.asarray(img, np.float32); T = np.asarray(tpl, np.float32); h, w = T.shape; Hi, Wi = I.shape
        t = T - T.mean(); tn = float(np.sqrt((t.astype(np.float64) ** 2).sum()))
        P = Hi; Q = Wi                                                     # circular correlation: the valid part (shifts 0..Hi-h) does not wrap
        if hasattr(_F, 'next_fast_len'): P = _F.next_fast_len(P, True); Q = _F.next_fast_len(Q, True)
        c = _F.irfft2(_F.rfft2(I, (P, Q), **fk_) * np.conj(_F.rfft2(t, (P, Q), **fk_)), (P, Q), **fk_)[:Hi - h + 1, :Wi - w + 1].astype(np.float64)
        I = I.astype(np.float64)
        S1 = np.pad(I, ((1, 0), (1, 0))).cumsum(0).cumsum(1); S2 = np.pad(I * I, ((1, 0), (1, 0))).cumsum(0).cumsum(1)
        box = lambda S: S[h:, w:] - S[:-h, w:] - S[h:, :-w] + S[:-h, :-w]
        n = float(h * w); var = np.maximum(box(S2) - box(S1) ** 2 / n, 0.0)
        return (c / np.maximum(np.sqrt(var) * tn, 1e-6)).astype(np.float32)
    @staticmethod
    def minMaxLoc(r):
        r = np.asarray(r); i0 = int(np.argmin(r)); i1 = int(np.argmax(r)); w = r.shape[1]
        return float(r.flat[i0]), float(r.flat[i1]), (i0 % w, i0 // w), (i1 % w, i1 // w)
    @staticmethod
    def convertScaleAbs(a): return np.clip(np.abs(np.asarray(a)) + 0.5, 0, 255).astype(np.uint8)
def _boss_held(comp, w_, h_):
    """m296 (user: the boss view flickers to the side-by-side layout): a Colors arena frame that took another compose path (a frame or two
    without the arena flags) keeps the arena layout and its held screens for up to 8 frames."""
    bt_ = getattr(comp, '_bart', None)
    if GAME != 'BXS' or bt_ is None or (w_, h_) != (256, 384) or getattr(comp, 'cur_f', 0) - getattr(comp, '_bart_f', -999) > 8: return None
    return (bt_[1], bt_[2]) if any(x_ is not None for x_ in bt_[1]) else None
def _scr2_geom(ws, side=True):
    """m294: touch geometry of the stacked art-width screens: (x, y, k, frame_w) of the bottom screen in logical px (frame_w -340: art width)."""
    try:
        ox_, oy_, sc_ = DGL['map']; dw_, dh_ = DGL.get('wsize') or (0, 0)
        if not dw_: return 0, 0, 0.0, -340
        x_, y_, w_, h_ = N3MOD_.scr2_layout(ws, dw_, dh_, side)[1]
        return (x_ - ox_) / sc_, (y_ - oy_) / sc_, (w_ / ws[1]) / sc_, -ws[1]
    except Exception: return 0, 0, 0.0, -340
def _mouse_pos():
    import pygame
    mx_, my_ = pygame.mouse.get_pos()
    if not DGL['on']: return mx_, my_
    ox_, oy_, sc_ = DGL['map']; return int((mx_ - ox_) / sc_), int((my_ - oy_) / sc_)   # window px -> logical px
def _ui_clear(screen, opaque=(0, 0, 0)):
    screen.fill((0, 0, 0, 0) if DGL['on'] else opaque); DGL['ovr'] = None   # (menus: drawn anywhere; the overlay is scanned)
def apply_display(size, st):
    _dgl_wait()
    DGL['st'] = st                                                       # m179: (the perf log header reports the setting on the SDL path too)
    if want_direct(st):                                                   # Addendum 140: the game window is an OpenGL window; full-resolution frames are drawn
        r_ = _apply_display_direct(size, st)                              #  straight from the renderer's textures (no readback, no SDL upload)
        if r_ is not None: return r_
    DGL['on'] = False
    return _apply_display_sdl(size, st)
def _apply_display_direct(size, st):
    import pygame
    if st.get('direct_gl_pending') and not DGL.get('pend_here'):          # the last start in this mode did not reach 1 s of frames (m234: a previous run's; the
        st['direct_gl_fails'] = int(st.get('direct_gl_fails', 0)) + 1      # m219 (user perf log: one unfinished start - a quick quit or a closed
        if st['direct_gl_fails'] >= 2 or os.environ.get('SR_DGL_ONEFAIL'):  #  console - switched the direct window off and the game ran at ~55 fps):
            print('direct OpenGL window: the last two starts did not finish starting up; using the compatible display path (F1 to switch back)', flush=True)   # off only after two in a row
            st['direct_gl'] = False; st['direct_gl_pending'] = False; st['direct_gl_auto'] = BUILD; st['direct_gl_fails'] = 0; save_settings(st); return None
        _dgl_log('the last start did not finish starting up; trying the direct path once more')
    st['direct_gl_pending'] = True; save_settings(st); DGL['pend_here'] = True   #  window re-made within this run's first second - borderless switch, game start - is not a failed start)
    def _dgl_clean_exit(st=st):                                           # m186: a normal exit (even within the first second) is not a failed
        try:                                                              #  start (m185: a quick quit after frame 1 switched the direct window off);
            if st.get('direct_gl_pending') and DGL.get('frames', 0) >= 1: st['direct_gl_pending'] = False; save_settings(st)   #  a native crash / hang
        except Exception: pass                                            #  (no atexit) still falls back to SDL
    import atexit; atexit.register(_dgl_clean_exit)
    try:
        if pygame.display.get_surface() is not None: pygame.display.quit(); pygame.display.init()
        for k_, v_ in (('GL_CONTEXT_MAJOR_VERSION', 3), ('GL_CONTEXT_MINOR_VERSION', 3)): pygame.display.gl_set_attribute(getattr(pygame, k_), v_)
        pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
        L_ = (size[0] * NATIVE_SCALE, size[1] * NATIVE_SCALE)
        if st['display'] == 'borderless': wsize_, flags_ = (0, 0), pygame.OPENGL | pygame.DOUBLEBUF | pygame.FULLSCREEN
        else:
            dk_ = pygame.display.get_desktop_sizes()[0]; k_ = min(1.0, 0.85 * dk_[0] / L_[0], 0.85 * dk_[1] / L_[1])
            wsize_, flags_ = (int(L_[0] * k_), int(L_[1] * k_)), pygame.OPENGL | pygame.DOUBLEBUF | pygame.RESIZABLE
        try: pygame.display.set_mode(wsize_, flags_, vsync=1 if st['vsync'] else 0)
        except pygame.error: st['vsync'] = False; pygame.display.set_mode(wsize_, flags_, vsync=0)
        pygame.display.set_caption('Sonic Rush widescreen')
        if not N3MOD_.share_current(): raise RuntimeError('no GL context to share')
        try: N3MOD_.init(size[0], size[1], max(1, NATIVE_SCALE))         # m153: the renderer exists before the first frame (own presentation needs it; frames
        except Exception as e_: _dgl_log('renderer init at window setup failed: %s' % e_)   #  before the first 3D list were refused and the direct path was switched off)
        _dgl_log('window %dx%d, logical %dx%d, vsync %s | %s' % (pygame.display.get_window_size() + (size[0] * NATIVE_SCALE, size[1] * NATIVE_SCALE) + (st['vsync'],) + (N3MOD_.status(),)))
        DGL.update(on=True, ui=pygame.Surface(L_, pygame.SRCALPHA), desc=None, st=st, linear=st.get('filter') != 'pixel', frames=0)
        DGL['own'] = N3MOD_.own_ok() and os.environ.get('SR_DGL_OWN', '1') != '0'; N3MOD_.OWN[0] = DGL['own']   # m134
        _dgl_log('presentation: %s' % ('renderer context on the window (compose thread)' if DGL['own'] else 'window context (window thread)'))
        print('direct OpenGL window: %dx%d, frames %dx%d' % (pygame.display.get_window_size() + L_), flush=True)
        return DGL['ui']
    except Exception as e_:
        print('direct OpenGL window not available (%s); using the compatible display path' % e_, flush=True); _dgl_log('not available: %s' % e_); DGL['why'] = str(e_)[:60]
        st['direct_gl_pending'] = False; save_settings(st); DGL['on'] = False
        if pygame.display.get_surface() is not None: pygame.display.quit(); pygame.display.init()
        return None
def _apply_display_sdl(size, st):
    """(Re)create the window for the display mode and VSync setting. The picture is drawn at size and scaled by the GPU (SCALED); SDL's fullscreen
    for a scaled window is desktop-resolution borderless fullscreen. VSync falls back to off if the driver refuses it."""
    import pygame
    os.environ['SDL_RENDER_SCALE_QUALITY'] = '0' if st.get('filter') == 'pixel' else '1'   # GPU scaling filter (Addendum 41)
    m_ = NATIVE_SCALE if (NATIVE3D and NATIVE_SCALE > 1) else prescale(st); size = (size[0] * m_, size[1] * m_)   # Addendum 135: native 3D at S x: the window's picture is S x the view
    flags = pygame.SCALED | (pygame.FULLSCREEN if st['display'] == 'borderless' else pygame.RESIZABLE)
    if pygame.display.get_surface() is not None: pygame.display.quit(); pygame.display.init()   # re-creating a SCALED window in place can crash SDL (vsync/renderer change)
    try: screen = pygame.display.set_mode(size, flags, vsync=1 if st['vsync'] else 0)
    except pygame.error as e:
        print('VSync not available here (%s); using VSync off' % e); st['vsync'] = False; screen = pygame.display.set_mode(size, flags, vsync=0)
    pygame.display.set_caption('Sonic Rush widescreen')
    return screen
def draw_gfx_menu(screen, sel, st):
    import pygame
    W_, H_ = screen.get_size(); font = pygame.font.Font(None, max(18, H_ // 22)); lh = font.get_linesize() + 6
    rows = [('Display mode', '< %s >' % GFX_LABEL[st['display']]), ('VSync', 'ON' if st['vsync'] else 'OFF'),
            ('Menu / cutscene screens', 'Side by side' if st.get('menus', 'side') == 'side' else 'Stacked (original)'), ('Scaling filter', '< %s >' % FILTER_LABEL[st.get('filter', 'sharp')]), ('Compositor', 'GPU (OpenGL)' if st.get('gpu', True) else 'CPU'), ('3D resolution', '< %s >' % NATIVE_LABEL.get(int(st.get('native3d', 0) or 0), 'Off')), ('Display path', 'Direct OpenGL' if st.get('direct_gl', True) else 'Compatible (SDL)')]
    if GFX_LANG[0]: rows.append(('Language', '< %s >' % dict(LANGS).get(_lang_of(st), 'English')))   # m315: European / US ROMs
    notes = {5: 'Restart Required', 6: 'Restart Required', 7: 'Restart Required'}   # m315 (user): the three options applied at the next start
    nfont = pygame.font.Font(None, max(14, H_ // 32)); nh = nfont.get_linesize() + 2; nn_ = sum(1 for i in range(len(rows)) if i in notes)
    bw = int(W_ * 0.6); bh = lh * (len(rows) + 3) + nh * nn_; x0 = (W_ - bw) // 2; y0 = max(4, (H_ - bh) // 2)
    panel = pygame.Surface((bw, bh), pygame.SRCALPHA); panel.fill((10, 14, 40, 225)); screen.blit(panel, (x0, y0))
    pygame.draw.rect(screen, (90, 140, 255), (x0, y0, bw, bh), 2)
    screen.blit(font.render('GRAPHICS  (F1 to close)', True, (255, 215, 80)), (x0 + 16, y0 + 10))
    y = y0 + 10 + lh
    for i, (label, state) in enumerate(rows):
        if i == sel: pygame.draw.rect(screen, (50, 70, 150), (x0 + 8, y - 3, bw - 16, lh + (nh if i in notes else 0)))
        screen.blit(font.render(label, True, (230, 230, 240)), (x0 + 20, y)); t = font.render(state, True, (120, 255, 140)); screen.blit(t, (x0 + bw - t.get_width() - 20, y))
        y += lh
        if i in notes: screen.blit(nfont.render(notes[i], True, (255, 170, 90)), (x0 + 36, y - 6)); y += nh
    screen.blit(font.render('Up/Down select   Enter change   F11 fullscreen', True, (170, 180, 210)), (x0 + 16, y + lh // 2))

def draw_cheat_menu(screen, sel, flags, lsel=0, lchar=0):
    import pygame
    W_, H_ = screen.get_size(); font = pygame.font.Font(None, max(18, H_ // 22)); lh = font.get_linesize() + 6
    rows = []
    for i, (label, bit) in enumerate(CHEATS):
        on = isinstance(bit, int) and bool(flags & bit)
        state = 'not yet available' if bit is None else ('< %s >' % level_name(lsel) if bit == 'level' else ('< %s >' % ('Blaze' if lchar else 'Sonic') if bit == 'char' else ('ON' if on else 'OFF')))
        col = (120, 120, 140) if bit is None else ((120, 255, 140) if on else (230, 230, 240))
        rows.append((label, state, col))
    helps = ['Up/Down select    Left/Right change', 'Enter or Z toggle / go    F2 close']   # Addendum 51: two lines, panel sized to its contents
    lw = max(font.size(l)[0] for l, _, _ in rows); sw = max(font.size(t)[0] for _, t, _ in rows); hw = max(font.size(t)[0] for t in helps)
    bw = min(W_ - 16, max(lw + sw + 80, hw + 40, font.size('CHEATS')[0] + 40)); bh = lh * (len(rows) + 1) + lh * len(helps) + 24
    x0 = (W_ - bw) // 2; y0 = max(4, (H_ - bh) // 2)
    panel = pygame.Surface((bw, bh), pygame.SRCALPHA); panel.fill((10, 14, 40, 225)); screen.blit(panel, (x0, y0))
    pygame.draw.rect(screen, (90, 140, 255), (x0, y0, bw, bh), 2)
    screen.blit(font.render('CHEATS', True, (255, 215, 80)), (x0 + 16, y0 + 10))
    for i, (label, state, col) in enumerate(rows):
        y = y0 + 10 + lh * (i + 1)
        if i == sel: pygame.draw.rect(screen, (50, 70, 150), (x0 + 8, y - 3, bw - 16, lh))
        screen.blit(font.render(label, True, col), (x0 + 20, y)); t = font.render(state, True, col); screen.blit(t, (x0 + bw - t.get_width() - 20, y))
    for k, t in enumerate(helps):
        screen.blit(font.render(t, True, (170, 180, 210)), (x0 + 16, y0 + 14 + lh * (len(rows) + 1) + lh * k))

NOFIX = bool(os.environ.get('SR_NO_FIXFILTER'))   # test: keep side-pass sprites that match the centre pass pixel for pixel
S = 250      # pass offset in px (<=250 gives 6 px overlap so seams use clean interior columns)

_SECT = {'t': 0.0, 'acc': {}, 'n': 0, 'on': bool(os.environ.get('SR_SECT'))}
def _sect(name, end=False):
    if os.environ.get('SR_PIXTRACE'):                                        # m278 debug: every full-view buffer's value at one pixel, at each section mark
        px_, py_, f_ = map(int, os.environ['SR_PIXTRACE'].split(':')); fr_ = sys._getframe(1).f_locals; sf_ = fr_.get('self')
        if abs(getattr(sf_, 'cur_f', -999) - f_) <= 3:
            vals_ = []
            for k_, v_ in fr_.items():
                if isinstance(v_, np.ndarray) and v_.ndim >= 2 and v_.shape[0] >= 384 and v_.shape[1] >= 683:
                    try: vals_.append('%s=%s' % (k_, v_[py_, px_].tolist()))
                    except Exception: pass
            print('PIX', getattr(sf_, 'cur_f', -1), name, ' '.join(vals_), file=sys.stderr)
    if os.environ.get('SR_OBJTRACE'):                                        # m267 debug: objv pixels (top / bottom half) at each section mark
        fr_ = sys._getframe(1).f_locals; ov_ = fr_.get('objv')
        if isinstance(ov_, np.ndarray) and ov_.ndim == 2: m_ = (ov_ >> 31) == 1; print('OBJTRACE', getattr(fr_.get('self'), 'cur_f', -1), name, int(m_[:192].sum()), int(m_[192:].sum()), file=sys.stderr)
    """SR_SECT=1: wall-clock time per compose_view section, printed every 300 frames (Addendum 64)."""
    if not _SECT['on']: return
    t_ = time.perf_counter()
    if name is not None: _SECT['acc'][name] = _SECT['acc'].get(name, 0.0) + t_ - _SECT['t']
    _SECT['t'] = t_
    if end:
        _SECT['n'] += 1
        if os.environ.get('SR_SECTF'):
            pv_ = _SECT.get('pv', {}); print('SF', _SECT['n'], ' '.join('%s %.1f' % (k, (v - pv_.get(k, 0)) * 1000) for k, v in list(_SECT['acc'].items()) if (v - pv_.get(k, 0)) > 0.002), file=sys.stderr); _SECT['pv'] = dict(_SECT['acc'])
        if _SECT['n'] % 100 == 0: print('SECT', ' '.join('%s %.2f' % (k, v / _SECT['n'] * 1000) for k, v in list(_SECT['acc'].items())), file=sys.stderr, flush=True)
def _jt(name, fn, *x):
    """Run a compose job; with SR_SECT=1 also accumulate its own time under 'job:<name>' (Addendum 64)."""
    if not _SECT['on']: return fn(*x)
    t_ = time.perf_counter(); r_ = fn(*x); k_ = 'job:' + name; _SECT['acc'][k_] = _SECT['acc'].get(k_, 0.0) + time.perf_counter() - t_; return r_
_S3 = np.ones((3, 3), bool)
SPARSE_PLACE = not os.environ.get('SR_DENSE_PLACE')
class Compositor:
    want_masks = False
    def __init__(self, rom, width=683, height=384):
        self.hires = None; self._hires_src = None   # Addendum 135
        self.rom = rom; self.W = width; self.H = height; self.ox = (width - 256) // 2; self.stage = None; self.cams = deque(maxlen=3); self.bd_prev = None; self.bd_off = [0, 0]; self.layout = 'tall'; self.paused = False
        self.views = deque(maxlen=8); self.next_view = None; self.lower = None; self.d3fix = True; self.camA = deque(maxlen=8); self.d3lag = 1; self.d3cam = False; self.vofs = 0; self.vlag = 2; self.camera = 'sonic'
    def pass_offsets(self):
        n = -(-(self.ox + 3) // S)                       # side passes per side so the interior columns reach the canvas edge
        return [k * S for k in range(-n, n + 1)]
    def col_match_bg(self, A, r0):
        """Addendum 113: Colors tutorials / missions / extra stages have no bg/<tag>.bbg: the game loads one of the zone backdrops. Pick the
        bg/*.bbg whose palette matches the live standard BG palette (exact BGR555 entries), as soon as a stage frame shows it."""
        import struct as _st
        best_ = (0.0, None, None)
        for fn_ in sorted(f for f in self.rom.files if f.startswith('bg/z') and f.endswith('.bbg') and 'boss' not in f):
            try:
                c_ = _BBGPAL.get(fn_)                                     # m186: each backdrop file decompressed once (was every frame while the
                if c_ is None:                                            #  stage fades in, up to 120 frames)
                    b = self.rom.read(fn_); b = v.lz10(b) if b[:1] == b'\x10' else b
                    if b[:4] != b'BBG\0': _BBGPAL[fn_] = False; continue
                    size, oa, ob, oc = _st.unpack_from('<4I', b, 4); c_ = _BBGPAL[fn_] = (b, np.frombuffer(v.bcomp(b[oc:size]), '<u2').astype(np.int32) & 0x7FFF)
                if c_ is False: continue
                b, pal_ = c_
                n_ = min(len(pal_), 256)
                for e_ in (0, 1):
                    lv_ = r0['bgpal'][e_][:n_].astype(np.int32) & 0x7FFF; nz_ = pal_[:n_] != 0
                    if nz_.sum() < 8: continue
                    sc_ = float(np.mean(lv_[nz_] == pal_[:n_][nz_]))
                    if sc_ > best_[0]: best_ = (sc_, fn_, (b, pal_))
            except Exception: continue
        if best_[1] is not None and best_[0] >= 0.6:
            try:
                A.bg, A.bg_idx = v.decode_bbg(best_[2][0], True); A.st.bg = A.bg; A.bgpal = best_[2][1]; A._bgtried = True
                print('Colors backdrop for %s: %s (palette match %.2f)' % (A.name, best_[1], best_[0]), file=sys.stderr)
            except Exception as ex: print('Colors backdrop decode failed', A.name, ex, file=sys.stderr)
        else:
            A._bgn = getattr(A, '_bgn', 0) + 1; A._bgtried = A._bgn > 120          # retry while the stage fades in (palette not loaded yet), then give up
    def assets(self, name):
        if self.stage is None or self.stage.name != name: self.stage = StageAssets(self.rom, name)
        return self.stage
    def dref(self, rec, eng, kind):
        """Like dense() but the shared memoised array (read only; Addendum 61)."""
        self.dense(rec, eng, kind); return rec['_dense'][(eng, kind)]
    def same(self, recA, recB, eng, kind):
        """Memoised per frame: non-zero pixels identical in two passes (Addendum 61)."""
        c = recA.setdefault('_same', {}); k = (id(recB), eng, kind)
        if k not in c: a_ = self.dref(recA, eng, kind); c[k] = (a_ != 0) & (a_ == self.dref(recB, eng, kind))
        return c[k]
    def sp(self, rec, eng, kind):
        """Addendum 115: the sparse list (index, value) of a layer as contiguous (idx int64, val uint32, y, x), memoised per frame record."""
        c = rec.setdefault('_sp', {}); k = (eng, kind)
        if k not in c:
            a = rec[k]; idx = a[:, 0].astype(np.int64); c[k] = (idx, a[:, 1].astype(np.uint32), idx >> 8, idx & 255)
        return c[k]
    def dense(self, rec, eng, kind):
        c = rec.setdefault('_dense', {}); k = (eng, kind)          # memoised per frame record (several callers need the same layer)
        if k not in c:
            a = rec[k]; img = np.zeros((192, 256), np.uint32)
            if len(a): img.reshape(-1)[a[:, 0]] = a[:, 1]
            c[k] = img
        return c[k].copy()
    def place(self, passes, kind):
        """Merge the three passes into canvas-sized arrays. Returns value array (u32, 0 = empty)."""
        W, H, ox = self.W, self.H, self.ox
        out = np.zeros((H, W), np.uint32)
        for D, rec in passes.items():
            powc = rec['hdr'][5]; etop = 0 if powc & 0x8000 or getattr(self, '_etop0', False) else 1   # Addendum 83: SRA boss: the 3D engine (A) is the arena screen
            for scr, r0 in ((0, 0), (1, 192 if rec['hdr'][19] else 272)):   # hdr[19] = view camera on: the bottom engine draws view rows 192-383 (no gap)
                rows = min(192, H - r0)
                if rows <= 0: continue
                eng = etop if scr == 0 else 1 - etop
                img = self.dense(rec, eng, kind)[:rows]
                if kind in ('obj', 'd3') and D != 0 and 0 in passes and not NOFIX:   # screen-fixed 3D too: the stage-intro silhouette is the 3D model (Addendum 39)       # screen-fixed sprites (HUD, banners) are drawn identically in every pass: keep only the centre copy
                    c0 = self.dense(passes[0], (0 if passes[0]['hdr'][5] & 0x8000 else 1) if scr == 0 else (1 if passes[0]['hdr'][5] & 0x8000 else 0), 'obj')[:rows]
                    img = np.where((img != 0) & (img == c0), 0, img).astype(np.uint32)
                c0 = ox + D                                  # canvas column of screen x = 0
                ds = sorted(passes); k = ds.index(D)                                  # pass i owns canvas [ox+D_(i-1)+253, ox+D_i+253): interior columns only, passes S px apart
                lo = 0 if k == 0 else ox + ds[k - 1] + 253; hi = W if k == len(ds) - 1 else ox + D + 253
                lo = max(lo, 0); hi = min(hi, W)
                xs0, xs1 = lo - c0, hi - c0
                if xs1 > xs0 and xs0 < 256 and xs1 > 0:
                    xs0c, xs1c = max(xs0, 0), min(xs1, 256)
                    out[r0:r0 + rows, c0 + xs0c:c0 + xs1c] = img[:, xs0c:xs1c]
        return out
    def hud_split(self, passes):
        """Screen-fixed sprites are identical in every pass: HUD mask on the top screen (screen coordinates)."""
        r0 = passes[0]; etop = 0 if r0['hdr'][5] & 0x8000 or getattr(self, '_etop0', False) else 1
        o0 = self.dense(r0, etop, 'obj'); hud = np.zeros((192, 256), bool)
        for D in (-S, S):
            if D in passes:
                oD = self.dense(passes[D], etop, 'obj'); hud |= (o0 != 0) & (o0 == oD)
        if len(passes) == 1 and not os.environ.get('SR_SPLIT_NOMARK'): hud |= (o0 & 0x40000000) != 0   # m148: one emulator: the HUD palette mark (no pass to compare)
        region = np.zeros((192, 256), bool); region[:26, :] = True; region[:, :34] = True; region[150:, :64] = True   # left-anchored HUD zones
        return hud & region, o0     # other screen-fixed sprites (e.g. the 'Go!' banner) stay centred
    @staticmethod
    def long_runs(img, n=24, rows=None):
        """Addendum 60: laser-beam pixels: inside a horizontal run of >= n identical non-zero values, in a band of >= 3 stacked rows of such
        runs with different values (beam shading), not a flat area (cloud bank). World objects that look the same in every pass, so the
        screen-fixed tests must not use them. Only candidate rows (and their neighbours) are processed (Addendum 61)."""
        if _SRF is not None: return _SRF.long_runs(img, n, rows)             # Addendum 127: native (same pixels)
        full = np.zeros(img.shape, bool); H_ = img.shape[0]
        if rows is not None:                                                  # Addendum 124: count only the candidate rows
            c_ = np.flatnonzero(rows)
            if not len(c_): return full
            c_ = c_[np.count_nonzero(img[c_], axis=1) >= n]
        else: c_ = np.flatnonzero(np.count_nonzero(img, axis=1) >= n)
        if not len(c_): return full
        sub0 = img[c_]; e_ = (sub0[:, 1:] == sub0[:, :-1]) & (sub0[:, 1:] != 0)
        c_ = c_[e_.sum(1) >= n - 1]
        if len(c_) >= 3:                                                      # band: 3 consecutive candidate rows, each differing from the row above
            cs_ = set(c_.tolist()); c_ = np.array([y for y in c_ if (y - 1 in cs_ and y + 1 in cs_) or (y + 1 in cs_ and y + 2 in cs_) or (y - 1 in cs_ and y - 2 in cs_)], np.int64)
            if len(c_): c_ = c_[((img[c_] != img[np.maximum(c_ - 1, 0)]) & (img[c_] != 0)).sum(1) >= n]
        else: c_ = c_[:0]
        if not len(c_): return full
        km_ = np.zeros(H_ + 2, bool); km_[c_] = True; km_[c_ + 1] = True; km_[c_ + 2] = True; idx = np.flatnonzero(km_[1:H_ + 1]); sub = img[idx]; h_, w_ = sub.shape
        fl_ = sub.ravel(); ch_ = np.ones(fl_.size, bool); ch_[1:] = fl_[1:] != fl_[:-1]; ch_[::w_] = True   # run starts (rows break runs)
        st_ = np.flatnonzero(ch_); ln_ = np.diff(np.append(st_, fl_.size))      # Addendum 64: run lengths in one flat pass
        run = np.repeat((ln_ >= n) & (fl_[st_] != 0), ln_).reshape(h_, w_)
        adj = np.zeros(h_, bool); adj[1:] = np.diff(idx) == 1                    # row i-1 of sub is the image row just above
        flat = np.zeros((h_, w_), bool); up_ = (sub[1:] == sub[:-1]) & adj[1:, None]; flat[1:] |= up_; flat[:-1] |= up_
        r = run & ~flat
        band = r.copy(); band[1:] &= r[:-1] & adj[1:, None]; band[:-1] &= r[1:] & adj[1:, None]; band[0] = False; band[-1] = False
        out = band.copy(); out[1:] |= band[:-1] & adj[1:, None]; out[:-1] |= band[1:] & adj[1:, None]
        full[idx] = out; return full
    def place_view(self, passes, kind, engines=(0, 1), fixed_ref=None, box=None, need=None, skip=()):
        if not SPARSE_PLACE: return self.place_view_dense(passes, kind, engines, fixed_ref)
        return self.place_view_sparse(passes, kind, engines, fixed_ref, box, need, skip)
    def place_view_sparse(self, passes, kind, engines=(0, 1), fixed_ref=None, box=None, need=None, skip=()):
        """Addendum 64: place_view_dense on the workers' sparse pixel lists (index, value): cost scales with the drawn pixels, not the screen.
        Same rules, same result (checked frame by frame against the dense version)."""
        W, H, ox = self.W, self.H, self.ox; out = np.zeros((H, W), np.uint32); ds = sorted(passes); fixed3 = tot3 = 0
        for D, rec in passes.items():
            if D in skip: continue
            ah = (rec['hdr'][19] >> 1) & 1; k = ds.index(D)
            lo = 0 if k == 0 else ox + ds[k - 1] + 253; hi = W if k == len(ds) - 1 else ox + D + 253
            c0 = ox + D; xs0, xs1 = max(lo, 0) - c0, min(hi, W) - c0
            if xs1 <= xs0 or xs0 >= 256 or xs1 <= 0: continue
            xs0c, xs1c = max(xs0, 0), min(xs1, 256)
            for e in engines:
                r0 = 192 * ah if e == 0 else 192 * (1 - ah)
                if kind == 'd3' and e == 0: r0 += rec['hdr'][27]
                if r0 >= H: continue
                if not len(rec[(e, kind)]): continue
                if _SRF is not None:                                           # Addendum 127: native per-record placement (same rules; SR_NO_NATIVE=1: numpy)
                    idx, val, y, x = self.sp(rec, e, kind); fx = D != 0 and 0 in passes and not NOFIX
                    fl_ = (1 if fx else 0) | (2 if (kind == 'obj' and fx and fixed_ref is None and not getattr(self, '_nolr', False)) else 0) | (4 if kind == 'd3' else 0)
                    bx_ = None; nd_ = None
                    if box is not None and fixed_ref is not None: fl_ |= 8; bx_ = np.ascontiguousarray(box, dtype=np.int32)
                    if need is not None and fixed_ref is not None: fl_ |= 16; nd_ = np.ascontiguousarray(need, dtype=np.uint8)
                    st_ = np.zeros(2, np.int64)
                    _SRF.place(idx, val, self.dref(rec, e, kind), self.dref(passes[0], e, kind) if fx else None,
                               self.dref(passes[-D], e, kind) if (kind == 'obj' and D != 0 and -D in passes and not NOFIX) else None,
                               self.dref(fixed_ref[D], e, kind) if (fixed_ref is not None and D in fixed_ref) else None, nd_, bx_, fl_, r0, c0, xs0c, xs1c, min(192, H - r0), H, W, out, st_)
                    fixed3 += int(st_[0]); tot3 += int(st_[1]); continue
                idx, val, y, x = self.sp(rec, e, kind)                          # Addendum 115: split once per frame record (memoised)
                if box is not None and fixed_ref is not None:                  # Addendum 114: only the pixels inside a view box (HUD hole fill); with fixed_ref there is
                    vy_ = r0 + y; vx_ = c0 + x                                  # no row long-run test, so the subset gives the same pixels
                    kk_ = (vy_ >= box[0]) & (vy_ < box[1]) & (vx_ >= box[2]) & (vx_ < box[3])
                    idx, val, y, x = idx[kk_], val[kk_], y[kk_], x[kk_]
                    if not len(idx): continue
                if need is not None and fixed_ref is not None:                 # Addendum 115: only entries landing on view pixels the caller needs (no long-run test
                    vy_ = r0 + y; vx_ = c0 + x                                  # with fixed_ref, so the kept pixels are unchanged)
                    ok_ = (vy_ < H) & (vx_ >= 0) & (vx_ < W) & (x >= xs0c) & (x < xs1c); kk_ = np.zeros(len(idx), bool); kk_[ok_] = need[vy_[ok_], vx_[ok_]]
                    idx, val, y, x = idx[kk_], val[kk_], y[kk_], x[kk_]
                    if not len(idx): continue
                nzv = val != 0
                fx = D != 0 and 0 in passes and not NOFIX
                if fx: s0 = nzv & (self.dref(passes[0], e, kind).ravel()[idx] == val)
                if kind == 'd3' and fx: fixed3 += int(s0.sum()); tot3 += int(nzv.sum())
                if kind == 'd3' and os.environ.get('SR_D3LOG'): print('D3', rec['hdr'][1], D, e, ah, r0, int(nzv.sum()), int(s0.sum()) if fx else -1, file=sys.stderr)
                drop = np.zeros(len(val), bool); lr_ = None
                if kind == 'obj' and fx and fixed_ref is None and not getattr(self, '_nolr', False):   # (Addendum 117: not in Colors tutorials: the dialog box's flat fill is no beam)
                    rows_ = np.bincount(y[s0], minlength=192)[:192] >= 24
                    if rows_.any(): rows_[1:] |= rows_[:-1].copy(); rows_[:-1] |= rows_[1:].copy(); lr_ = self.long_runs(self.dref(rec, e, kind), rows=rows_).ravel()[idx]
                if kind in ('obj', 'd3') and fx: drop |= s0 if lr_ is None else (s0 & ~lr_)
                if kind == 'obj' and D != 0 and -D in passes and not NOFIX:
                    so_ = nzv & (self.dref(passes[-D], e, kind).ravel()[idx] == val); drop |= so_ if lr_ is None else (so_ & ~lr_)
                if fixed_ref is not None and D in fixed_ref:
                    drop |= nzv & (self.dref(fixed_ref[D], e, kind).ravel()[idx] == val)
                nr = min(192, H - r0)
                kp = nzv & ~drop & (x >= xs0c) & (x < xs1c) & (y < nr)
                out[r0 + y[kp], c0 + x[kp]] = val[kp]
        if kind == 'd3' and tot3 and fixed3 > tot3 // 2 and 0 in passes:
            out[:, :ox + 3] = out[:, ox + 3:ox + 4]; out[:, ox + 253:] = out[:, ox + 252:ox + 253]
        if kind == 'obj' and SEAMLOG is not None and fixed_ref is None and len(ds) > 1:
            # Addendum 89: sprite-integrity audit. Neighbouring passes overlap by 6 view columns (pass D draws view columns ox+D..ox+D+255);
            # both draw the same world there. A sprite pixel in one and not the other = an object one worker has and the other lacks
            # (spawn / visibility / despawn difference): it shows as a sprite cut at the seam.
            for k in range(len(ds) - 1):
                D1, D2 = ds[k], ds[k + 1]; r1, r2 = passes[D1], passes[D2]
                if ((r1['hdr'][19] >> 1) & 1) != ((r2['hdr'][19] >> 1) & 1): continue
                c0, c1 = ox + D2, ox + D1 + 256
                if c1 <= c0: continue
                for e in engines:
                    a1 = self.dref(r1, e, 'obj')[:, c0 - ox - D1:c1 - ox - D1]; a2 = self.dref(r2, e, 'obj')[:, c0 - ox - D2:c1 - ox - D2]
                    p1 = (a1 >> 31) == 1; p2 = (a2 >> 31) == 1; hud1 = (a1 & 0x40000000) != 0; hud2 = (a2 & 0x40000000) != 0
                    only = (p1 ^ p2) & ~hud1 & ~hud2
                    SEAMLOG.append((getattr(self, 'cur_f', -1), D1, D2, e, int((p1 | p2).sum()), int(only.sum())))
        return out
    def place_view_dense(self, passes, kind, engines=(0, 1), fixed_ref=None):
        """View mode: each worker reports (hdr[19] bit 1) whether engine A drew the top (0) or bottom (1) half of the view; engine B drew the other half."""
        W, H, ox = self.W, self.H, self.ox; out = np.zeros((H, W), np.uint32); ds = sorted(passes); fixed3 = tot3 = 0
        for D, rec in passes.items():
            ah = (rec['hdr'][19] >> 1) & 1; k = ds.index(D)
            lo = 0 if k == 0 else ox + ds[k - 1] + 253; hi = W if k == len(ds) - 1 else ox + D + 253
            c0 = ox + D; xs0, xs1 = max(lo, 0) - c0, min(hi, W) - c0
            if xs1 <= xs0 or xs0 >= 256 or xs1 <= 0: continue
            xs0c, xs1c = max(xs0, 0), min(xs1, 256)
            for e in engines:
                r0 = 192 * ah if e == 0 else 192 * (1 - ah)
                if kind == 'd3' and e == 0: r0 += rec['hdr'][27]                  # 3D band moved off the player (Addendum 39)
                if r0 >= H: continue
                img = self.dref(rec, e, kind)
                if kind == 'd3' and os.environ.get('SR_D3LOG'): print('D3', rec['hdr'][1], D, e, int((img != 0).sum()), int(self.same(rec, passes[0], e, kind).sum()) if 0 in passes and D else -1, file=sys.stderr)
                if kind == 'd3' and D != 0 and 0 in passes and not NOFIX:
                    nz = img != 0; same_ = self.same(rec, passes[0], e, kind); fixed3 += int(same_.sum()); tot3 += int(nz.sum())
                lr_ = False
                if kind == 'obj' and D != 0 and 0 in passes and not NOFIX and fixed_ref is None and not getattr(self, '_nolr', False):   # Addendum 60: laser beams look identical in every pass;
                    fx_ = self.same(rec, passes[0], e, kind).sum(1) >= 24   # only rows with a long pass-identical stretch
                    if fx_.any(): fx_[1:] |= fx_[:-1].copy(); fx_[:-1] |= fx_[1:].copy(); lr_ = self.long_runs(img, rows=fx_)
                if kind in ('obj', 'd3') and D != 0 and 0 in passes and not NOFIX:   # screen-fixed 3D too: the stage-intro silhouette is the 3D model (Addendum 39)            # screen-fixed sprites are identical in every pass: keep the centre copy only
                    m_ = self.same(rec, passes[0], e, kind); m_ = m_ & ~lr_ if lr_ is not False else m_
                    if m_.any(): img = np.where(m_, 0, img)
                if kind == 'obj' and D != 0 and -D in passes and not NOFIX:        # Addendum 58: also identical in the two side passes (the centre pass had a sprite on top)
                    m_ = self.same(rec, passes[-D], e, kind); m_ = m_ & ~lr_ if lr_ is not False else m_
                    if m_.any(): img = np.where(m_, 0, img)
                if fixed_ref is not None and D in fixed_ref:                # screen-fixed sprites (HUD, banners) sit at the same screen pixel in both worker sets
                    m_ = self.same(rec, fixed_ref[D], e, kind)
                    if m_.any(): img = np.where(m_, 0, img)
                nr = min(192, H - r0); out[r0:r0 + nr, c0 + xs0c:c0 + xs1c] = img[:nr, xs0c:xs1c]
        if kind == 'd3' and tot3 and fixed3 > tot3 // 2 and 0 in passes:          # screen-fixed 3D scene (stage intro panel): one copy, edge columns
            out[:, :ox + 3] = out[:, ox + 3:ox + 4]; out[:, ox + 253:] = out[:, ox + 252:ox + 253]   # extended sideways to fill the width (Addendum 39)
        return out
    def hud_both(self, passes):
        """Screen-fixed sprites (HUD) on either engine: pixels identical in every pass inside the HUD zones. The game draws the HUD on whichever
        screen Sonic is on; the single-screen view always shows it top-left. Returns {engine: (mask, values)}."""
        out = {}; self._wmkf = {}                                              # m166: per engine, the world (non-bank) sprites' pixels of this frame
        for e in (0, 1):
            o0 = self.dref(passes[0], e, 'obj'); hud = (o0 & 0x40000000) != 0      # Addendum 63: HUD palette mark from the centre worker (side workers hide the HUD)
            for D in (-S, S):
                if D in passes: hud |= self.same(passes[0], passes[D], e, 'obj')
            if -S in passes and S in passes:                                  # Addendum 58: 2-of-3 vote, so a sprite over the HUD/cloud bank in the centre pass only
                oL_, oR_ = self.dref(passes[-S], e, 'obj'), self.dref(passes[S], e, 'obj')   # (Blaze's Rush Dash flame) no longer breaks the bank into pieces
                lr_ = self.same(passes[-S], passes[S], e, 'obj') & ~hud
                if lr_.any(): o0 = np.where(lr_, oL_, o0); hud |= lr_
            if SOLO and GAME == 'ASC' and len(passes) == 1 and not os.environ.get('SR_SOLO_NOINTROHUD'):   # m148: act start: the HUD fades in with priority 3 -> 2 -> 0;
                if int(np.count_nonzero(hud & HUD_ZONES)) < int(os.environ.get('SR_INTROHUD_MAX', '150')):   # m200 (user: stray platform fans in Altitude Limit's HUD): only while the HUD is still fading in
                    hud |= (o0 != 0) & (((o0 >> 26) & 7) == 1) & HUD_ZONES               #  palette 1 (the HUD's) inside the HUD zones is the HUD whatever its priority
            if SOLO and GAME == 'ASC' and len(passes) == 1 and not os.environ.get('SR_SOLO_NOBANK'):   # m141: one emulator, no other pass to compare with: the
                nz_ = o0 != 0                                                   #  screen-wide decoration is found by its shape: full-width rows (Water Palace
                wb_ = (passes.get(0) or {}).get('w2d'); wmk_ = None; wms_ = None
                bshape_ = bool(nz_[:, :2].any() and nz_[:, -2:].any() and nz_[188:192].any(0).mean() > 0.8)   # m165: the world-sprite masks below are only used when a bank is possible
                if wb_ is not None and len(wb_['ents']) and not os.environ.get('SR_R1_DECOR_OLD') and (bshape_ or os.environ.get('SR_R1_ROWSMALL') or os.environ.get('SR_R1_DECORLOG') or os.environ.get('SR_R1_ROWLOG')):   # m162: the cloud bank is built from world sprites too; tell its
                    import native2d as _n2                                      #  sprites from beams / jets / platforms one entry at a time: the bank's palette is
                    en_ = wb_['ents']; sel_ = ((en_['eng'] & 0x100) == 0) & ((en_['eng'] & 1) == e)   #  the one with many entries along the screen's bottom rows
                    es_ = en_[sel_]; wm_ = None
                    if len(es_):
                        sz_ = _n2.sizes_of(es_['a0'], es_['a1'])   # m165: table lookup (was a Python loop over the entries)
                        dx_ = es_['x'].astype(np.int32) - self.ox; dy_ = es_['y'].astype(np.int32) - 192 * e; pl_ = (es_['a2'].astype(np.int32) >> 12) & 15
                        low_ = (dy_ + sz_[:, 1] >= int(os.environ.get('SR_R1_BANKROW', '150'))) & (dx_ + sz_[:, 0] > 0) & (dx_ < 256) & ((dy_ < 192) | bool(os.environ.get('SR_R1_BANKLOW_OLD')))   # m236: on the DS screen (the laser beam's row wholly below it was taken for the bank: beam cut at the DS edges)   # lower part of the screen (the bank's
                        bankp_ = set()                                          #  top edge sprites are a separate palette above its bottom rows)
                        for pv_ in np.unique(pl_[low_]):
                            m_ = low_ & (pl_ == pv_)
                            if m_.sum() >= 4 and (dx_[m_].max() + sz_[m_, 0].max() - dx_[m_].min()) >= 160: bankp_.add(int(pv_))   # many, spread across the width
                        if bankp_ and not os.environ.get('SR_R1_BANKPAL_M166'):           # m167: and laid out as the bank is: a row of equal tiles edge to edge over the whole
                            rp_ = {int(pl_[r_[0]]) for r_ in _strip_rows(es_, self.ox)}     #  DS screen (the Altitude Limit laser beam's pieces, a low wide row, are not)
                            bankp_ = bankp_ & rp_
                        if not os.environ.get('SR_R1_BANKHYST_OLD'):                # m236: a palette joining an established bank palette counts after 60
                            hc_ = self.__dict__.setdefault('_bankhc', {}); old_ = self.__dict__.setdefault('_bankest', {}).get(e, set())   #  frames in a row (laser beam rows passing
                            for pv_ in [k_ for k_ in hc_ if k_[0] == e and k_[1] not in bankp_]: del hc_[pv_]   #  low through the DS screen were taken for the bank: beam
                            for pv_ in bankp_: hc_[(e, pv_)] = hc_.get((e, pv_), 0) + 1   #  rows dropped and their tiles cut at the DS edges for the rest of the act)
                            if bankp_ & old_: bankp_ = {pv_ for pv_ in bankp_ if pv_ in old_ or hc_[(e, pv_)] >= 60}
                            if bankp_: self._bankest[e] = set(bankp_)
                        nb2_ = ~np.isin(pl_, list(bankp_)) if bankp_ else np.ones(len(es_), bool)
                        q3_ = getattr(self, '_w2dq', None); pe_ = q3_[-1]['ents'] if q3_ else es_   # m236: the displayed list (one frame older) for _wrapdup
                        pe_ = pe_[((pe_['eng'] & 0x100) == 0) & ((pe_['eng'] & 1) == e)]; ppl_ = (pe_['a2'].astype(np.int32) >> 12) & 15
                        _wsrc = lambda sm_: pe_[~np.isin(ppl_, list(bankp_) + (list(spread_) if sm_ else []))]   # (same palettes as the drawn selection)
                        if bankp_:
                            self._wmkf[('pal', e)] = sorted(bankp_)                  # m166: the bank's palettes (the decoration keeps only these)
                            q2_ = getattr(self, '_w2dq', None); wbl_ = q2_[-1] if q2_ else wb_   #  and its entries from the list the capture shows (one frame older)
                            enl_ = wbl_['ents']; sl_ = ((enl_['eng'] & 0x100) == 0) & ((enl_['eng'] & 1) == e) & np.isin((enl_['a2'].astype(np.int32) >> 12) & 15, list(bankp_))
                            if sl_.any(): self._wmkf[('bank', e)] = (wbl_, enl_[sl_])
                        ins_ = (dx_ + sz_[:, 0] > 0) & (dx_ < 256) & (dy_ + sz_[:, 1] > 0) & (dy_ < 192); spread_ = set()   # palettes spread across the width (rows
                        for pv_ in np.unique(pl_[ins_]):                                                                    #  of the bank's edge): stay strips
                            m_ = ins_ & (pl_ == pv_)
                            if m_.sum() >= 4 and (dx_[m_].max() + sz_[m_, 0].max() - dx_[m_].min()) >= 160: spread_.add(int(pv_))
                        sm2_ = nb2_ & ~np.isin(pl_, list(spread_)) if spread_ else nb2_.copy()
                        if sm2_.any():
                            wsc_, _ = _n2.draw(dict(wb_, ents=_wrapdup(es_[sm2_], self.ox, e, _wsrc(True))), self.W, self.H, skip_hud=False, crop=(self.ox, 192 * e, 256, 192)); h2_, w2_ = wsc_.shape   # m165: only the DS screen's part
                            wms_ = np.zeros((192, 256), bool); wms_[:h2_, :w2_] = (wsc_ != 0) & ((wsc_ & 0xFFFFFF) == (o0[:h2_, :w2_] & 0xFFFFFF))
                        if nb2_.any():
                            wc_, _ = _n2.draw(dict(wb_, ents=_wrapdup(es_[nb2_], self.ox, e, _wsrc(False))), self.W, self.H, skip_hud=False, crop=(self.ox, 192 * e, 256, 192)); hh_, ww_ = wc_.shape   # m165
                            wm_ = np.zeros((192, 256), bool); wm_[:hh_, :ww_] = (wc_ != 0) & ((wc_ & 0xFFFFFF) == (o0[:hh_, :ww_] & 0xFFFFFF))
                    if wm_ is not None:
                        self._wmkf[e] = wm_
                        wmk_ = wm_                                                  # (applied after the bank is found: the bank's own shape needs every pixel)
                fr_ = nz_.mean(1) > 0.9                                         #  surface strips) and a band touching both screen edges along the bottom
                zn_ = (getattr(self.stage, 'name', '') or '')[:2] if self.stage is not None else ''
                if fr_.any() and (zn_ == 'z2' or not os.environ.get('SR_R1_STRIPZ2')):
                    if wms_ is not None and os.environ.get('SR_R1_ROWSMALL'):     # m163 (test, off: a line across the view): small isolated world sprites (sparkles, jets) in the band are not decoration;
                        t0_ = int(np.argmax(fr_)); wms_ = wms_.copy(); wms_[:t0_ + 3] = False   #  the band's own top edge rows (a palette-1 rim) stay with it
                    hud |= nz_ & fr_[:, None] & (~wms_ if (wms_ is not None and os.environ.get('SR_R1_ROWSMALL')) else True)
                if fr_.any() and os.environ.get('SR_R1_ROWLOG'):
                    rr_ = np.nonzero(fr_)[0]; pr_ = (o0 >> 26) & 7
                    print('ROWS', getattr(self, 'cur_f', -1), e, rr_.tolist(), {int(r): np.unique(pr_[r][nz_[r]], return_counts=True)[0].tolist() for r in rr_[:6]}, 'small-world px', int((nz_ & fr_[:, None] & wms_).sum()) if wms_ is not None else -1, file=sys.stderr)
                if fr_.any() and wmk_ is not None and os.environ.get('SR_R1_DECORLOG'): print('DECORROW', getattr(self, 'cur_f', -1), e, int((nz_ & fr_[:, None] & wmk_).sum()), file=sys.stderr)   # m161: full-width rows are the water surface (Water Palace) only:
                if bshape_:                                                     #  elsewhere they are beams / wide objects (Altitude Limit: copied across the view)
                    lb_, nb_ = nd.label(nz_)
                    if nb_:
                        l_, r_ = np.unique(lb_[:, :2]), np.unique(lb_[:, -2:]); w_ = np.intersect1d(l_[l_ > 0], r_[r_ > 0])
                        w_ = [k for k in w_ if (lb_[188:192] == k).any(0).mean() > 0.8]
                        if w_:
                            bk_ = np.isin(lb_, w_)
                            if wmk_ is not None:
                                if os.environ.get('SR_R1_DECORLOG'): print('DECOR', getattr(self, 'cur_f', -1), e, int((bk_ & wmk_).sum()), int(bk_.sum()), file=sys.stderr)
                                bk_ &= ~wmk_   # m162: world objects touching the bank stay world objects
                            if os.environ.get('SR_R1_BANKPAL'):            # m161 (test, off: cut the bank short): the bank's own palette(s) only (those of its bottom rows): objects touching the
                                pb_ = (o0 >> 26) & 7; bp_ = np.unique(pb_[188:192][bk_[188:192]])   #  clouds (jets, platforms) stay world objects (were repeated across the view)
                                bk_ &= np.isin(pb_, bp_)
                            hud |= bk_
            # A screen-fixed sprite counts as HUD only if it lies entirely inside the HUD zones; banners such as 'Go!' or PAUSE that reach outside
            # them stay with the centre pass, which places them centred.
            ck_ = (hud.tobytes(), o0[hud].tobytes(), getattr(self, '_nolr', False)); hc_ = getattr(self, '_hudc', {})   # Addendum 65: the rest depends only on (hud, o0[hud]);
            hk_ = hash(ck_); he_ = hc_.get(e)                                     # Addendum 124: the last 16 results per engine (the Altitude Limit cloud bank cycles
            if isinstance(he_, dict) and hk_ in he_ and he_[hk_][0] == ck_:       # through a few frames: a 1-entry cache missed every other frame, ~4 ms each)
                r_ = he_.pop(hk_); he_[hk_] = r_; out[e] = (r_[1][0], o0, r_[1][1], r_[1][2]); continue
            if os.environ.get('SR_HUD_LRALL'): lrr_ = hud.sum(1) >= 24           # Addendum 118: only rows where a beam reaches outside the HUD zones (the HUD's own
            else: lrr_ = (hud & ~HUD_ZONES).sum(1) >= 24                            # digit rows always had >= 24 pixels and paid for long_runs every frame)
            if lrr_.any() and not getattr(self, '_nolr', False):
                lrr_ = lrr_.copy(); lrr_[1:] |= lrr_[:-1].copy(); lrr_[:-1] |= lrr_[1:].copy(); lrr_[2:] |= lrr_[:-2].copy(); lrr_[:-2] |= lrr_[2:].copy()
                hud &= ~self.long_runs(np.where(hud, o0, 0), rows=None if os.environ.get('SR_HUD_LRALL') else lrr_)   # Addendum 60: beams are world objects, not HUD/bank (Addendum 64: only if a row can hold one)
            decor = np.zeros((192, 256), bool)
            cov_ = hud.mean(1) > 0.9; strip = np.zeros((192, 256), bool)        # Addendum 59: thin full-width screen-fixed strips (Water Palace water surface)
            if cov_[:180].any() and (GAME != 'BXS' or not os.environ.get('SR_COL_NOSTRIP')) and not getattr(self, '_nolr', False) and not (GAME == 'ASC' and str(getattr(self, '_hb_zone', ''))[:2] != 'z2' and not os.environ.get('SR_R1_STRIPS_ALL')):   # m170: Rush 1 strips = Water Palace's surface only (Altitude Limit's zip-line rail was cut out of the DS screen and repeated across the view)   # Addendum 117: not in Colors tutorials (Tails' dialog box was tiled across the view); Addendum 121: Colors stages yes (Aquarium Park water surface)
                sl_, ns_ = nd.label(cov_)
                for k_ in range(1, ns_ + 1):
                    rr_ = np.nonzero(sl_ == k_)[0]
                    if len(rr_) <= 12 and rr_[-1] < 180 and max(len(np.unique(o0[r][hud[r]])) for r in rr_) > 2: strip[rr_] = hud[rr_]   # textured (water), not one colour per row (laser core)
                hud = hud & ~strip
                if os.environ.get('SR_BCDBG'): print('STRIP', e, np.nonzero(strip.any(1))[0], file=sys.stderr)
            if GAME != 'BXS' and not getattr(self, '_nolr', False) and hud.any() and hud[:, :2].any() and hud[:, -2:].any() and hud[188:192].any(0).mean() > 0.8:   # Addendum 64: label only when a bank is possible (Addendum 117: not Colors)
                lab, n = nd.label(hud)                                        # screen-wide foreground decoration (Altitude Limit cloud bank): touches both screen edges
                if n:
                    left = np.unique(lab[:, :2]); right = np.unique(lab[:, -2:])
                    wide_ = np.intersect1d(left[left > 0], right[right > 0])
                    # decoration = a band along the screen's bottom (Altitude Limit cloud bank): reaches the bottom rows and stays in the lower half.
                    # Big screen-fixed sprites such as the stage-start Sonic silhouette also touch both edges and must NOT be repeated.
                    wide_ = np.array([k for k in wide_ if (lab[188:192] == k).any(0).mean() > 0.8], int)   # fills (almost) the whole bottom edge
                    if len(wide_):
                        lt_ = np.zeros(n + 1, bool); lt_[wide_] = True; cand = lt_[lab]
                        mk_ = (o0 & 0x40000000) != 0; nb_ = cand & ~HUD_ZONES                   # Addendum 134: the bank's sprites carry no HUD palette mark; the boost gauge, lives and score popups
                        if not os.environ.get('SR_NO_BANKMARK') and nb_.any() and int((nb_ & mk_).sum()) * 2 < int(nb_.sum()): cand = cand & ~mk_   # (marked) that touch it are not bank
                        outz = cand & ~HUD_ZONES                                 # cloud colours from the part outside the HUD corners
                        cols_ = np.unique(o0[outz] & 0x00FFFFFF)
                        cz_ = cand & HUD_ZONES; decor = outz.copy()                   # Addendum 65: colour test only where it matters (HUD corners)
                        if cz_.any():
                            ok_ = np.isin(o0[cz_] & 0x00FFFFFF, cols_)
                            if outz.any() and not os.environ.get('SR_NO_BANKTOP'):          # Addendum 134: in the HUD corners the bank can only be at the rows where the bank is outside them
                                t_ = max(0, int(np.argmax(outz.any(1))) - 6); ok_ &= np.broadcast_to((np.arange(192) >= t_)[:, None], cz_.shape)[cz_]   # (not the boost gauge above it)
                            decor[cz_] = ok_
                        if os.environ.get('SR_DECOR_PROPAGATE'): decor = nd.binary_propagation(outz, mask=decor)   # only cloud pixels joined to the bank outside the corner
                        else:
                            mz_ = decor & cz_                                          # zone pixels in bank colours: keep those joined to the bank outside the zone. A path from them
                            if mz_.any():                                              # to outz leaves the zone through outz itself, so labelling their box + 1 px is enough
                                ry_ = np.flatnonzero(mz_.any(1)); rx_ = np.flatnonzero(mz_.any(0)); wy0_, wy1_, wx0_, wx1_ = max(0, ry_[0] - 1), ry_[-1] + 2, max(0, rx_[0] - 1), rx_[-1] + 2
                                dw_ = decor[wy0_:wy1_, wx0_:wx1_]; lbd_, nd_ = nd.label(dw_); lt_ = np.zeros(nd_ + 1, bool); lt_[lbd_[outz[wy0_:wy1_, wx0_:wx1_]]] = True; lt_[0] = False
                                decor[wy0_:wy1_, wx0_:wx1_] = lt_[lbd_]   # Addendum 124: same set by one labelling pass (propagation iterated: 3.4 ms/frame in Altitude Limit)
                        hud = hud & ~decor
            HZ_ = HUD_ZONES if not (GAME == 'ASC' and getattr(self, '_hb_zone', '')[:3] in ('z81', 'z82') and not os.environ.get('SR_R1_Z8LAPOLD')) else _z8_zones()   # m226: Zone 8 race lap list (x < 112)
            # Addendum 117: Colors tutorials: Tails' dialog box (rows of >= 150 screen-fixed pixels,
            if getattr(self, '_nolr', False):                                  # wherever the game puts it on the screen) is moved to the view top, centred
                wr_ = np.flatnonzero(hud.sum(1) >= 150); ty0_ = getattr(self, '_tuty0', {})
                if len(wr_): tz_ = np.zeros((192, 256), bool); y0_ = max(0, int(wr_[0]) - 8); tz_[y0_:min(192, int(wr_[-1]) + 9)] = True; HZ_ = HUD_ZONES | tz_; ty0_[e] = y0_
                else: ty0_[e] = None
                self._tuty0 = ty0_
            if (hud & ~HZ_).any():                                       # Addendum 64: only when something reaches outside the HUD zones
                if not os.environ.get('SR_HUD_PROPAGATE'):
                    lab, n = nd.label(hud, structure=np.ones((3, 3)))              # each sprite on its own: a banner touching the HUD must not drag the gauge along
                    outside = np.unique(lab[hud & ~HZ_]); outside = outside[outside > 0]
                    if os.environ.get('SR_HUD_NOTHIN'): hud = hud & ~np.isin(lab, outside)
                    else:                                                      # Addendum 132: a thin line (<= 4 rows: a laser beam whose dashes escaped long_runs) touching the gauge
                        objs_ = nd.find_objects(lab); drop_ = np.zeros_like(hud)   # took the whole gauge with it, and the gauge was drawn mid-screen for a few frames.
                        for k_ in outside:                                     # Thin outside part: drop only that part (plus the line's continuation inside the zone, if long).
                            sl_ = objs_[k_ - 1]; sub_ = lab[sl_] == k_; so_ = sub_ & ~HZ_[sl_]; ry_ = np.flatnonzero(so_.any(1))
                            if len(ry_) and ry_[-1] - ry_[0] < 4:
                                d_ = so_.copy()
                                for y_ in ry_:
                                    rl_, nr_ = nd.label(sub_[y_])
                                    for j_ in range(1, nr_ + 1):
                                        rn_ = rl_ == j_
                                        if (rn_ & so_[y_]).any() and (rn_ & HZ_[sl_][y_]).sum() >= 20: d_[y_] |= rn_
                                drop_[sl_] |= d_
                            else: drop_[sl_] |= sub_
                        mkz_ = hud & drop_ & HZ_ & ((o0 & 0x40000000) != 0) if not os.environ.get('SR_HUD_NOMARKKEEP') else None   # m147: HUD-palette pixels inside the zones stay
                        hud = hud & ~drop_                                     #  HUD even when an unmarked look-alike touching them reaches outside (Terminal Velocity:
                        if mkz_ is not None: hud |= mkz_                       #  a periodic beam row equal in all passes took the lives icon mid-view)
                else:                                                          # Addendum 115: same set (8-connected components reaching outside the zones), by propagation
                    hud = hud & ~nd.binary_propagation(hud & ~HZ_, structure=_S3, mask=hud)
            if GAME == 'ASC' and decor.any():                                  # m171 (cloud blobs across the middle of the view for a frame): the bank lies along
                dr_ = np.flatnonzero(decor.any(1))                              #  the bottom of its DS screen; decoration rows found higher up (a frame where the
                if os.environ.get('SR_DECORROWLOG'): print('DECORROWS', getattr(self, 'cur_f', -1), e, int(dr_.min()), int(dr_.max()), file=sys.stderr)   #  screen's top rows looked full-width) were
                if os.environ.get('SR_R1_DECORLOW'): decor = decor.copy(); decor[:96] = False   #  (test only: the blobs were the bank's sprite row, see the bank drop rule)
            if GAME == 'BXS' and hud.any() and not os.environ.get('SR_COL_HUDSPLIT'):   # m208 (user: the Colors multi-kill bonus drawn split in half): a sprite
                p1_ = (o0 != 0) & (((o0 >> 26) & 7) == ((o0[hud] >> 26) & 7).max())  #  in the HUD's palette that crosses the top bar's edge was cut at the zone line
                rch_ = nd.binary_propagation(p1_ & ~HZ_, structure=_S3, mask=p1_)    #  (the part inside became HUD, the rest stayed in the stage view); the whole
                if (rch_ & hud).any(): hud = hud & ~rch_                            #  piece now stays where the game put it
            out[e] = (hud & HZ_, o0, decor, strip); self._hudc = hc_
            he_ = hc_.get(e) if isinstance(hc_.get(e), dict) else {}; he_[hk_] = (ck_, (out[e][0], decor, strip))
            while len(he_) > 16: he_.pop(next(iter(he_)))
            hc_[e] = he_
        for e in list(out):                                                    # Addendum 132: the bank's colours are remembered; a sprite that touches the bank (the item-monitor
            m_, o_, d_, st_ = out[e]; d_ = self._bank_filter(e, o_, d_)        # icon) is not part of it and must not be repeated across the width
            wk_ = self._wmkf.get(e)                                            # m166 (user: effects copied along the bottom, Altitude Limit): the decoration repeated across the
            bp_ = self._wmkf.get(('pal', e))                                   #  view is the bank's own sprites only: pixels of world sprites (other palettes:
            if d_ is not None and d_.any() and not os.environ.get('SR_R1_DECOR_M165'):   #  bursts, sparkles, jets, platforms) that the full-width-row rule took into it stay
                if bp_: d_ = d_ & np.isin((o_ >> 26) & 7, [q_ & 7 for q_ in bp_])   #  where they are. The capture's palette bits decide (the entry list can be a frame
                elif wk_ is not None: d_ = d_ & ~wk_                           #  apart from the capture, so a moving burst missed the drawn-entry mask)
                bk_ = self._wmkf.get(('bank', e))                              # m166: where a world sprite covered the bank in the capture, the bank had a hole
                if bk_ is not None and d_.any() and not os.environ.get('SR_R1_BANKHOLES'):   #  (repeated across the view): the bank's own entries drawn alone fill it
                    import native2d as _n2
                    bi_, _ = _n2.draw(dict(bk_[0], ents=bk_[1]), self.W, self.H, skip_hud=False, crop=(self.ox, 192 * e, 256, 192))
                    if bi_.shape == d_.shape and not os.environ.get('SR_R1_BANKFRONT_OLD') and ((getattr(self.stage, 'name', '') or '')[:2] == 'z6' if self.stage is not None else False):   # (Altitude Limit only: Water Palace's tinted water rows differ from the untinted entries)   # m233 (Altitude Limit 2: the parachute pack on the rail copied 3x along the bank): a sprite
                        bc_ = np.unique(bi_[bi_ != 0] & 0xFFFFFF)               #  missing from the world list (same 3 palette bits, colours learned with the bank) sitting in
                        fr_ = d_ & ~np.isin(o_ & 0xFFFFFF, bc_)                 #  front of it was taken into the decoration. Pixels in colours the bank's own entries never
                        if fr_.any():                                           #  draw (+ 2 px of neighbours that differ from the bank there: the sprite's light edge) are
                            fr_ = fr_ | (nd.binary_dilation(fr_, iterations=2) & d_ & ((o_ & 0xFFFFFF) != (bi_ & 0xFFFFFF)))   #  in front: they stay sprites at their place, and the
                            if os.environ.get('SR_R1_BANKFRONTLOG'): print('BANKFRONT', getattr(self, 'cur_f', -1), e, int(fr_.sum()), int(d_.sum()), file=sys.stderr)
                            o_ = o_.copy(); fb_ = fr_ & (bi_ != 0); o_[fb_] = bi_[fb_] | (o_[fb_] & 0xFF000000)   #  decoration takes the bank's own pixel there (no hole in the copies);
                            d_ = d_ & ~(fr_ & (bi_ == 0))                       #  where the bank has none, the pixel leaves the decoration. SR_R1_BANKFRONT_OLD=1: old
                    rr_ = np.flatnonzero(d_.any(1)); rows_ = np.zeros(192, bool)
                    if rr_.size: rows_[rr_[0]:rr_[-1] + 1] = True   # m243 (user crash, Altitude Limit 2): the m233 rule above can empty d_ (every decoration pixel in front of the bank, none of the bank's own there): no rows = nothing to fill
                    fl_ = (bi_ != 0) & ~d_ & rows_[:, None] & ~HUD_ZONES & ~m_ & (((o_ >> 30) & 1) == 0)   # (never under / over the HUD: its own rule fills there)
                    if fl_.any(): o_ = o_.copy(); o_[fl_] = bi_[fl_]; d_ = d_ | fl_
            out[e] = (m_, o_, d_, st_)
        if SOLO and not getattr(self, '_nolr', False) and not os.environ.get('SR_HUD_NOLAYOUT'):   # m226: the HUD mask is kept to the game's HUD layout
            lay_ = _hud_layout(GAME, getattr(self, '_hb_zone', ''))                              #  (see _hud_layout)
            if lay_ is not None:
                lc_ = self.__dict__.setdefault('_laycache', {}); self._hb_pre = {e: out[e][0] for e in out}
                for e in list(out):
                    m_ = out[e][0]; k_ = (id(m_), id(lay_)); r_ = lc_.get(k_)
                    if r_ is None or r_[0] is not m_:
                        if len(lc_) > 64: lc_.clear()
                        ly9_ = _col_layout(lay_) if GAME == 'BXS' else lay_; nm_ = m_ & ly9_
                        if os.environ.get('SR_LAYLOG') and (m_ & ~ly9_).any(): print('LAYDROP', getattr(self, 'cur_f', -1), e, int((m_ & ~ly9_).sum()), file=sys.stderr)
                        r_ = lc_[k_] = (m_, nm_ if (m_ & ~ly9_).any() else m_)
                    out[e] = (r_[1],) + tuple(out[e][1:])
                if GAME == 'ASC' and not os.environ.get('SR_R1_FXOLD'):         # m228: the gauge's own effects (object 0x2B40, palette 1, priority 0, beside the
                    wb_ = (passes.get(0) or {}).get('w2d')                       #  gauge: act-start sweep, boost arrow) reach past the measured layout: their
                    if wb_ is not None and len(wb_['ents']):                    #  boxes count as HUD layout this frame
                        en_ = wb_['ents']; fx_ = ((en_['eng'] >> 16) == 0x2B40) & ((en_['a2'] & 0xF000) == 0x1000) & ((en_['x'].astype(np.int32) - self.ox) < 64)
                        if fx_.any():
                            import native2d as _n2; ef_ = en_[fx_]; sz_ = _n2.sizes_of(ef_['a0'], ef_['a1']); db_ = ((ef_['a0'] & 0x300) == 0x300).astype(np.int32) + 1
                            for e in list(out):
                                sel_ = (ef_['eng'] & 1) == e
                                if not sel_.any(): continue
                                bx_ = np.zeros((192, 256), bool)
                                for x_, y_, w_, h_, d_ in zip(ef_['x'][sel_].astype(np.int32) - self.ox, ef_['y'][sel_].astype(np.int32) - 192 * e, sz_[sel_, 0], sz_[sel_, 1], db_[sel_]):
                                    y0_, x0_ = max(0, y_ - 1), max(0, x_ - 1); bx_[y0_:max(y0_, min(192, y_ + h_ * d_ + 1)), x0_:max(x0_, min(256, x_ + w_ * d_ + 1))] = True
                                full_ = out[e][0] if e not in getattr(self, '_hb_pre', {}) else self._hb_pre[e]
                                out[e] = (out[e][0] | (full_ & bx_),) + tuple(out[e][1:])
                core_ = _hud_layout(GAME, '', core=True) if not (GAME == 'BXS' and XK == 1.0) else None                          # the HUD is on one screen at a time: when one engine's mask holds the
                if core_ is not None and 0 in out and 1 in out and getattr(self, '_hb_zone', '')[:3] not in ('z81', 'z82'):   #  HUD's core (ring / clock icons, gauge, lives: >= 80%), the other (not Rush 1 Zone 8 races: their lap list is on the other screen)
                    n_ = max(1, int(core_.sum())); cv_ = {e: int((out[e][0] & core_).sum()) / n_ for e in (0, 1)}   #  engine's HUD-rule pixels (< 30%)
                    for e in (0, 1):                                              #  are world sprites
                        if cv_[e] < 0.3 and cv_[1 - e] >= 0.8 and out[e][0].any():
                            z_ = self.__dict__.get('_hz0')
                            if z_ is None: z_ = self._hz0 = np.zeros((192, 256), bool)
                            if os.environ.get('SR_LAYLOG'): print('LAYENG', getattr(self, 'cur_f', -1), e, int(out[e][0].sum()), file=sys.stderr)
                            out[e] = (z_,) + tuple(out[e][1:])
        return out
    def _bank_filter(self, e, o0, decor):
        bp_ = getattr(self, '_bankpal', None)
        if bp_ is None: bp_ = self._bankpal = {}; self._bankgap = {}
        if os.environ.get('SR_NO_BANKPAL'): return decor
        if not decor.any():
            self._bankgap[e] = self._bankgap.get(e, 0) + 1
            if self._bankgap[e] > 120: bp_.pop(e, None)
            return decor
        self._bankgap[e] = 0
        vals = (o0[decor] & 0x00FFFFFF).astype(np.uint32); cu, cc = np.unique(vals, return_counts=True)
        pal = bp_.get(e)
        if pal is None: bp_[e] = cu; return decor
        inp = np.isin(vals, pal)
        if inp.mean() < 0.7: bp_[e] = cu; return decor                         # a different bank: start again
        bp_[e] = np.union1d(pal, cu[cc >= max(40, int(0.03 * vals.size))])    # only plentiful colours join the palette (an icon's colours never do)
        if inp.all(): return decor
        keep = decor.copy(); keep[decor] = inp; return keep
    def fade(self, canvas, h, etop):
        if getattr(self, '_mbe', None) is not None and getattr(self, '_fade_vy', None) is not None and canvas.shape[0] == self.H:   # Addendum 120: per engine by view row
            er_ = row_engine(h, self._fade_vy, canvas.shape[0]); c = canvas.astype(np.int32)
            for e_ in (0, 1):
                m_, f_ = self._mbe[e_]; r_ = er_ == e_
                if f_ == 0 or m_ not in (1, 2) or not r_.any(): continue
                cc_ = c[r_]; c[r_] = cc_ + ((255 - cc_) * f_) // 16 if m_ == 1 else cc_ - (cc_ * f_) // 16
            return c.astype(np.uint8)
        bt = h[24] if etop == 0 else h[25]; mode = (bt >> 14) & 3; fac = min(bt & 31, 16)
        mb_ = getattr(self, '_mb', None)
        if mb_ is not None and (mode == 0 or fac == 0): mode, fac = mb_                       # Addendum 111: Rush: per-line MASTER_BRIGHT, strongest engine, over the whole canvas
        if mode == 0 or fac == 0: return canvas
        c = canvas.astype(np.int32)
        c = c + ((255 - c) * fac) // 16 if mode == 1 else c - (c * fac) // 16
        return c.astype(np.uint8)
    def classify(self, h, display=True):
        name = bytes(struct.pack('<2i', h[16], h[17])).split(b'.')[0].rstrip(b'\x00').decode('ascii', 'ignore'); raw_name = name
        boss = ((h[6] & 7) == 0 or GAME in SRA_LIKE) and (h[6] & 0x108) == 0x108 and (h[6] & 0x1000) != 0 and (((h[18] >> 8) & 255) == 2 and GAME not in SRA_LIKE or raw_name[:1] == 'z' and raw_name[-1:] == '3' and GAME not in SRA_LIKE or GAME in SRA_LIKE and 'boss' in (raw_name or ''))   # (SRA z33 is a normal stage)   # Addendum 83: SRA boss arenas (tag zNboss)          # mode 0, BG0 = 3D, OBJ on (boss arenas)
        if boss and display and GAME == 'A3Y' and not _sra_boss_ok(h): boss = False   # m224: stale boss tag in the menus: the DS screens (display only: m226, the 2x clock keeps the m223 rule)
        if re.fullmatch(STAGE_RE, name or '') is None and ((h[6] & 7) == 5 and (h[2] | h[3]) != 0 or boss) and GAME not in SRA_LIKE:
            za = h[18]; idx = (za & 255) * 3 + ((za >> 8) & 255); name = 'z%d%d' % (idx // 3 + 1, idx % 3 + 1)       # tag moves on boss stages: use selected zone/act
        in_stage = ((h[6] & 7) == 5 and (GAME != 'ASC' or (h[7] & 7) == 5 or os.environ.get('SR_OLD_MAPTEST')) or boss) and re.fullmatch(STAGE_RE, name or '') is not None   # Addendum 118: Rush 1 stages have both engines in mode 5; the world map (engine B text mode) is not a stage
        _RESNOW[0] = bool(in_stage and not boss and _results_scene(h))
        if in_stage or boss: _COLSTG[0] = time.monotonic()
        if _RESNOW[0]: in_stage = False   # m194: act-clear results: the two DS screens as they are
        return name, boss, in_stage
    def prepare(self, passes):
        """Plan the next frame's view from the newest worker header (called before sending the next frame, so compose can overlap emulation)."""
        h = passes[0]['hdr']; name, boss, in_stage = self.classify(h)
        if os.environ.get('SR_CLSLOG'): k_ = tuple(int(x) for x in h[6:16]); (print('CLS', getattr(self, 'cur_f', -1), [hex(x) for x in k_], name, in_stage, file=sys.stderr) if k_ != getattr(self, '_clsk', None) else None); self._clsk = k_
        if in_stage and not boss: self.plan_view(h, self.assets(name)); self._pv_ok = (name, self.next_view, 0)
        else:
            pk_ = getattr(self, '_pv_ok', None)                               # Addendum 124: a stage frame classified as 'not stage' for 1-3 frames (user video: single frames from
            if pk_ is not None and pk_[1] is not None and pk_[2] < 3 and not boss and not os.environ.get('SR_VIEW_NOHOLD') and name == pk_[0]:   # another place / the DS layout)
                self.next_view = pk_[1]; self._pv_ok = (pk_[0], pk_[1], pk_[2] + 1)   # keeps the last view; a real scene change persists and drops it after 3 frames
                if os.environ.get('SR_CAMSPIKELOG'): print('VIEWHOLD', getattr(self, 'cur_f', -1), name, in_stage, boss, file=sys.stderr)
            else: self.next_view = None
    def _drop_box_sprites(self, native2d, b_):
        """m278 (user video / state: small black boxes for a frame or two at the same spots of Plant Kingdom): a vine object puts a 32 x 32
        sprite (a bead on a solid dark square: colour 1, no transparent pixel) into the OAM in 3-frame bursts, always off its DS screen
        (below the top screen or past its right edge) - the DS never shows it, the wide view did (vine tips, tree tops). A sprite entirely
        off its engine's screen whose cell has no transparent pixel and one colour on >= 85 % of it is left out (a real object drawn into
        the extended view has a transparent outline). Any game. SR_BOXSPR_OFF=1: off; SR_BOXSPRLOG: log."""
        e_ = b_.get('ents')
        if os.environ.get('SR_ENTCOUNT') and e_ is not None: print('ENTN', getattr(self, 'cur_f', -1), len(e_), int(((e_['eng'] & 1) == 0).sum()), file=sys.stderr)   # m279 debug
        if os.environ.get('SR_BOXSPR_OFF'): return b_
        if e_ is None or not len(e_): return b_
        xl_ = int(getattr(self, 'ox', 213)); vr_ = b_['vram']; dc_ = b_['dc']; cache_ = self.__dict__.setdefault('_boxspr', {})
        if len(cache_) > 4096: cache_.clear()
        keep_ = np.ones(len(e_), bool)
        for i_ in range(len(e_)):
            a0_, a1_, a2_ = int(e_['a0'][i_]), int(e_['a1'][i_]), int(e_['a2'][i_]); eng_ = int(e_['eng'][i_]) & 1
            if (a0_ & 0x300) or (a0_ & 0x2000) or ((a0_ >> 10) & 3) == 2: continue          # affine / 256-colour / window: not checked
            w_, h_ = native2d.SIZES[(a0_ >> 14) & 3][a1_ >> 14]
            x_, y_ = int(e_['x'][i_]) - xl_, int(e_['y'][i_]) - (192 if eng_ else 0)
            vis_ = max(0, min(256, x_ + w_) - max(0, x_)) * max(0, min(192, y_ + h_) - max(0, y_))
            onscr_ = vis_ * 2 > w_ * h_ or (vis_ and os.environ.get('SR_BOXSPR_EDGEOLD'))
            any_ = GAME == 'A3Y' and w_ == 32 and h_ == 32 and not os.environ.get('SR_BOXSPR_OFFONLY')   # m286: Rush Adventure's 32 x 32 vine box shows in the DS
            if onscr_ and not any_ and not os.environ.get('SR_BOXSPR_ONLOG'): continue                  #  part of the view too (user state 3e0bf1d4 + moving): any position   # m285: mostly on its DS screen: the DS draws it (was: any part on it - a box poking
                                                                                                 #  over the DS edge for a frame was drawn whole in the view)
            dc0_ = int(dc_[eng_]); tile_ = (a2_ & 0x3FF) | (0 if eng_ else ((int(e_['eng'][i_]) >> 10) & 3) << 10)
            if not (dc0_ & 0x10): continue                                                       # (2D tile mapping: not checked)
            vb_, vl_ = (0, 0x40000) if eng_ == 0 else (0x40000, 0x20000); base_ = tile_ * (32 << ((dc0_ >> 20) & 3)); n_ = w_ * h_ // 2
            seg_ = vr_[vb_ + (base_ % vl_): vb_ + (base_ % vl_) + n_]
            if len(seg_) < n_: continue
            k_ = (eng_, tile_, w_, h_, hash(seg_.tobytes()))
            box_ = cache_.get(k_)
            if os.environ.get('SR_BOXSPRALL'):   # m285 debug: every off-screen sprite that is mostly opaque
                px2_ = np.stack([seg_ & 15, seg_ >> 4], 1).ravel(); op_ = float((px2_ != 0).mean()); dom_ = float(np.bincount(px2_, minlength=16)[1:].max() / len(px2_))
                if op_ >= 0.6: print('BOXALL', getattr(self, 'cur_f', -1), 'eng', eng_, 'x', x_, 'y', y_, '%dx%d' % (w_, h_), 'tile', tile_, 'pal', a2_ >> 12, 'opaque %.2f dom %.2f' % (op_, dom_), file=sys.stderr)
            if box_ is None:
                px_ = np.stack([seg_ & 15, seg_ >> 4], 1).ravel()
                box_ = bool((px_ != 0).all()) and (np.bincount(px_, minlength=16).max() >= 0.85 * len(px_)); cache_[k_] = box_
            if onscr_ and not any_:
                if box_: print('BOXON', getattr(self, 'cur_f', -1), 'eng', eng_, 'x', x_, 'y', y_, '%dx%d' % (w_, h_), 'tile', tile_, 'pal', a2_ >> 12, 'pri', (a2_ >> 10) & 3, file=sys.stderr)
                continue
            if box_:                                                                             # a piece of a bigger object (Coral Cave's air bubble: a solid middle
                X_, Y_ = int(e_['x'][i_]), int(e_['y'][i_]); pal_ = a2_ >> 12                    #  piece) has pieces of its palette touching it: kept
                ex_, ey_ = e_['x'].astype(np.int64), e_['y'].astype(np.int64); oth_ = np.ones(len(e_), bool); oth_[i_] = False
                sh_ = (e_['a0'].astype(np.int64) >> 14) & 3; sz_ = e_['a1'].astype(np.int64) >> 14
                ow_ = np.array([native2d.SIZES.get(int(a), [(8, 8)] * 4)[int(b)][0] if int(a) < 3 else 8 for a, b in zip(sh_, sz_)]); oh_ = np.array([native2d.SIZES.get(int(a), [(8, 8)] * 4)[int(b)][1] if int(a) < 3 else 8 for a, b in zip(sh_, sz_)])
                near_ = oth_ & ((e_['eng'].astype(np.int64) & 1) == eng_) & ((e_['a2'].astype(np.int64) >> 12) == pal_) & (ex_ <= X_ + w_ + 1) & (ex_ + ow_ >= X_ - 1) & (ey_ <= Y_ + h_ + 1) & (ey_ + oh_ >= Y_ - 1)
                if near_.any() and not os.environ.get('SR_BOXSPR_ANY'):   # m286: only a piece surrounded on >= 3 sides (the bubble's middle); the vine box touches 1-2
                    nx_, ny_, nw_, nh_ = ex_[near_], ey_[near_], ow_[near_], oh_[near_]
                    sides_ = int(((nx_ + nw_ <= X_ + 1) & (ey_[near_] < Y_ + h_) & (ny_ + nh_ > Y_)).any()) + int(((nx_ >= X_ + w_ - 1) & (ny_ < Y_ + h_) & (ny_ + nh_ > Y_)).any()) \
                        + int(((ny_ + nh_ <= Y_ + 1) & (nx_ < X_ + w_) & (nx_ + nw_ > X_)).any()) + int(((ny_ >= Y_ + h_ - 1) & (nx_ < X_ + w_) & (nx_ + nw_ > X_)).any())
                    if sides_ < 3 and not os.environ.get('SR_BOXSPR_NEAROLD'): near_ = near_ & False
                if near_.any() and not os.environ.get('SR_BOXSPR_ANY'):
                    if os.environ.get('SR_BOXSPRLOG'): print('BOXKEEP', getattr(self, 'cur_f', -1), 'eng', eng_, 'x', x_, 'y', y_, '%dx%d' % (w_, h_), 'tile', tile_, 'pal', a2_ >> 12, 'near', int(near_.sum()), file=sys.stderr)
                    continue
                keep_[i_] = False
                if os.environ.get('SR_BOXSPRLOG'): print('BOXSPR', getattr(self, 'cur_f', -1), 'eng', eng_, 'x', x_, 'y', y_, '%dx%d' % (w_, h_), 'tile', tile_, 'pal', a2_ >> 12, file=sys.stderr)
        if keep_.all(): return b_
        return dict(b_, ents=e_[keep_])

    def _objpal2(self, native2d, b_, objv, W, H, h, vy):
        """m275 (user: random sprites / objects discoloured in Plant Kingdom): the game changes the sprite palettes in the middle of the
        frame at the water line (HBlank: the underwater set below it), and the capture sent one palette per engine (taken at the frame's
        end, after the game put the top set back) - every sprite in the view drew with the above-water colours, also under the water
        where the terrain is tinted. The worker now sends each engine's sprite palette at its last line and the first line where it differs
        from line 0. The layer is drawn again with those palettes (virtual slots: the median per-channel change of the real ones) and
        the rows under the change line (that engine's camera two frames earlier + line + 1 - the view's camera, as m198's water row) are
        taken from it. SR_OBJPAL2_OFF=1: off."""
        p2_ = b_.get('pal2')
        ch_ = self.__dict__.setdefault('_op2cam', []); ch_.append((h[3] / 256.0, h[4] / 256.0)); del ch_[:-3]   # the engines' cameras two frames earlier (m200's display lag)
        if p2_ is None or os.environ.get('SR_OBJPAL2_OFF') or not len(b_.get('ents', ())): return objv
        (qa_, qb_), (la_, lb_) = p2_
        if la_ < 0 and lb_ < 0: return objv
        pa_, pb_, pv_ = b_['pal']
        if GAME not in SRA_LIKE: return objv
        e_ = 0 if 0 <= la_ < 192 else 1; ln_ = la_ if e_ == 0 else lb_         # the change line -> world row (camera + line + 1, as m198) -> view row
        wrow = int(round(ch_[0][e_] + ln_ + 1 - vy))
        if os.environ.get('SR_OBJPAL2LOG'): print('OBJPAL2IN', getattr(self, 'cur_f', -1), la_, lb_, wrow, (getattr(self, '_wsframe', None) or (None,))[0], file=sys.stderr)
        rows_ = np.zeros(H, bool); rows_[max(0, min(H, wrow)):] = True
        if not rows_.any(): return objv
        pv2_ = pv_
        if la_ >= 0 and pv_ is not None and len(pv_) > 16:                    # virtual palettes: the real slots' typical change
            a_ = pa_.astype(np.int32)[48:256]; q_ = qa_.astype(np.int32)[48:256]; ch_ = (a_ & 0x7FFF) != (q_ & 0x7FFF)
            if ch_.sum() >= 8:
                d_ = [int(np.median(((q_[ch_] >> sh) & 31) - ((a_[ch_] >> sh) & 31))) for sh in (0, 5, 10)]
                v_ = pv_.astype(np.int32); pv2_ = np.zeros_like(pv_)
                for sh, dd in zip((0, 5, 10), d_): pv2_ |= (np.clip(((v_ >> sh) & 31) + dd, 0, 31) << sh).astype(pv_.dtype)
                pv2_ |= (pv_ & 0x8000)
        lo_ = (qa_ if la_ >= 0 else pa_, qb_ if lb_ >= 0 else pb_, pv2_)
        ov2_, _ = native2d.draw(dict(b_, pal=lo_), W, H, skip_hud=False, hud={'A3Y': (0, 2, False), 'BXS': (0, 3, False)}.get(GAME, (1, 1, True)), mark_hud=True)
        if os.environ.get('SR_OBJPAL2LOG'): print('OBJPAL2', getattr(self, 'cur_f', -1), la_, lb_, int(rows_.sum()), int((ov2_[rows_] != objv[rows_]).sum()), file=sys.stderr)
        objv = objv.copy(); objv[rows_] = ov2_[rows_]
        self._op2 = (getattr(self, 'cur_f', -1), rows_, lo_)                  # m292: the same rows / palettes for the art-resolution sprites
        return objv

    def _art_frame(self, prio, bg, ry, x0row, tintrow, rc, sc, vx, vy, mirror_, uw_, A, d3v, b_, huds, W, H):
        """m292 (user: Colors must show its art 1:1, single-screen 16:9, pixel-perfect up to 4K): the stage view drawn at the art's own
        resolution. The DS squeezes a 340-column world slice into 256 columns (BG2 / BG3 affine pa = 340/256, every sprite affine with
        pa = 340, the HUD too; only the BG1 backdrop is a plain text layer), so the DS-shaped canvas has lost one art column in four and the
        old Unsqueezed view stretched it back unevenly (backdrop 33 % too wide, HUD 25 % too narrow). Here a 640 x 360 view (exactly 3x at
        1080p, 6x at 4K) is mixed from art-resolution layers on a second GPU painter, with the same DS priority / blend rules as the canvas:
        terrain from the cell atlas one art column per pixel, the backdrop picture 1:1 around the view centre, the sprite list drawn with
        the squeeze taken out of each matrix (native2d.draw_art). The HUD's own entries are drawn the same way into an overlay at the view
        corners. The 3D comes from the native renderer (art geometry); here the 1x 3D layer is mapped column-wise for the 1x mix."""
        AW, AH = ART_W, ART_H; xk_ = int(round(XK * 256)); _tt = [time.perf_counter()]
        ax0 = int(round(W * XK / 2.0)) - AW // 2; ry0 = (H - AH) // 2        # art column of the view's left edge (canvas column 0 = art 0), first canvas row
        gp0 = gpu_painter(W, H)
        if gp0 is None or not hasattr(gp0, 'paint_view3'): return None
        gpa = _GP.get(('art', AW, AH))
        if gpa is None:
            import gpucomp; gpa = _GP[('art', AW, AH)] = gpucomp.GPUPaint(AW, AH, ctx=gp0.ctx)
        gpa.set_terrain(A, A.cell_rgb, A.cell_mask, A.layers[7], A.layers[8], getattr(A, 'cell_idx', None))
        en_ = b_['ents']; ox = int(getattr(self, 'ox', 213)); hudsel = np.zeros(len(en_), bool)
        if len(en_):
            import native2d as _n2
            a0_ = en_['a0'].astype(np.int32); a2_ = en_['a2'].astype(np.int32); okz_ = (a0_ >> 14) != 3
            rule_ = okz_ & (((a2_ >> 10) & 3) == 0) & ((a2_ >> 12) <= 3) & (((a0_ >> 10) & 3) != 1)
            if rule_.any():
                sz_ = np.zeros((len(en_), 2), np.int32); sz_[okz_] = _n2.sizes_of(en_['a0'][okz_], en_['a1'][okz_]); dbl_ = ((a0_ & 0x300) == 0x300).astype(np.int32) + 1
                jj_ = np.flatnonzero(rule_); X0_ = en_['x'][jj_].astype(np.int64) - ox; Y0_ = en_['y'][jj_].astype(np.int64)
                BW_ = (sz_[jj_, 0] * dbl_[jj_]).astype(np.int64); BH_ = (sz_[jj_, 1] * dbl_[jj_]).astype(np.int64)
                for e_, r0_ in ((0, 0), (1, 192)):                             # HUD-mask share of each entry's box (summed-area table, all entries at once)
                    hm_ = huds[e_][0]
                    if not hm_.any(): continue
                    sa_ = np.zeros((193, 257), np.int32); sa_[1:, 1:] = hm_.astype(np.int32).cumsum(0).cumsum(1)
                    xa_ = np.clip(X0_, 0, 256); xb_ = np.clip(X0_ + BW_, 0, 256); ya_ = np.clip(Y0_ - r0_, 0, 192); yb_ = np.clip(Y0_ - r0_ + BH_, 0, 192)
                    ar_ = (xb_ - xa_) * (yb_ - ya_); sm_ = sa_[yb_, xb_] - sa_[ya_, xb_] - sa_[yb_, xa_] + sa_[ya_, xa_]
                    hudsel[jj_[(ar_ > 0) & (sm_ >= 0.12 * np.maximum(ar_, 1))]] = True
        we_ = en_[~hudsel]; artx_ = None
        if len(we_) >= 6 and not os.environ.get('SR_ART_NOSTRIP'):            # strip rows (the water line: 32x8 pieces every 32 screen px, drawn 1:1 on the DS
            import native2d as _n2                                            #  screen) are laid again edge to edge at the art step, so the line stays whole
            okz_ = (we_['a0'] >> 14) != 3; sz_ = np.zeros((len(we_), 2), np.int32); sz_[okz_] = _n2.sizes_of(we_['a0'][okz_], we_['a1'][okz_])
            key_ = (we_['y'].astype(np.int64) << 32) | (sz_[:, 0].astype(np.int64) << 16) | sz_[:, 1].astype(np.int64)
            we_ = we_.copy(); adds_ = []
            for k_ in np.unique(key_[okz_]):
                ix_ = np.flatnonzero((key_ == k_) & okz_)
                if len(ix_) < 6: continue
                ix_ = ix_[np.argsort(we_['x'][ix_], kind='stable')]; xs_ = we_['x'][ix_].astype(np.int64); d_ = np.diff(xs_)
                w_ = int(sz_[ix_[0], 0]) * (2 if (int(we_['a0'][ix_[0]]) & 0x300) == 0x300 else 1)
                if not len(d_) or not np.all(d_ == d_[0]) or not (0.6 * w_ <= d_[0] <= 1.5 * w_): continue
                if xs_[0] > 0 or xs_[-1] + w_ < W: continue                       # only rows across the whole view (the water line); UI rows: below
                st_ = w_ if not (int(we_['a0'][ix_[0]]) & 0x100) else int(round(d_[0] * XK))   # 1:1 pieces edge to edge; affine pieces keep their (squeezed) step in art px
                xa0_ = int(round(xs_[0] * XK)); n_ = len(ix_); per_ = [we_[j_].copy() for j_ in ix_]
                m_ = 0; xa_ = xa0_
                while xa_ > ax0 - st_: xa_ -= st_; m_ -= 1
                cnt_ = 0
                while xa_ < ax0 + AW + st_ and cnt_ < 400:
                    q_ = per_[m_ % n_].copy(); q_['x'] = xa_; adds_.append(q_); xa_ += st_; m_ += 1; cnt_ += 1
                we_['y'][ix_] = -10000
            if adds_: k0_ = we_[we_['y'] > -10000]; we_ = np.concatenate([k0_, np.array(adds_, dtype=we_.dtype)]); artx_ = np.concatenate([np.zeros(len(k0_), np.uint8), np.ones(len(adds_), np.uint8)])
        if len(we_) and not os.environ.get('SR_ART_NOGROUP'):                 # plain (non-affine) pieces are drawn 1:1 on the DS screen (the pause menu, some
            na_ = np.flatnonzero(((we_['a0'] & 0x100) == 0) & ((we_['a0'] >> 14) != 3) & ((artx_ if artx_ is not None else np.zeros(len(we_), np.uint8)) == 0))   #  UI): a
            if len(na_):                                                      #  group of touching pieces keeps its 1:1 layout around its centre's art place
                import native2d as _n2; szn_ = _n2.sizes_of(we_['a0'][na_], we_['a1'][na_]); x1_ = we_['x'][na_].astype(np.int64); y1_ = we_['y'][na_].astype(np.int64)
                x2_ = x1_ + szn_[:, 0]; y2_ = y1_ + szn_[:, 1]; par_ = list(range(len(na_)))
                def _f(i): 
                    while par_[i] != i: par_[i] = par_[par_[i]]; i = par_[i]
                    return i
                if len(na_) <= 400:
                    tou_ = (x1_[:, None] <= x2_[None, :] + 2) & (x1_[None, :] <= x2_[:, None] + 2) & (y1_[:, None] <= y2_[None, :] + 2) & (y1_[None, :] <= y2_[:, None] + 2)
                    for i_, j_ in zip(*np.nonzero(np.triu(tou_, 1))): a__, b__ = _f(int(i_)), _f(int(j_)); par_[a__] = b__
                rt_ = np.array([_f(i) for i in range(len(na_))]); we_ = we_.copy()
                if artx_ is None: artx_ = np.zeros(len(we_), np.uint8)
                for r_ in np.unique(rt_):
                    g_ = rt_ == r_; cx_ = (x1_[g_].min() + x2_[g_].max()) / 2.0
                    we_['x'][na_[g_]] = np.round(cx_ * XK + (x1_[g_] - cx_)).astype(np.int64); artx_[na_[g_]] = 1
        wb_ = dict(b_, ents=we_, artx=artx_)
        _tt.append(time.perf_counter())
        oa_ = native2d_art(wb_, AW, H, xk_, ax0)
        op2_ = getattr(self, '_op2', None)
        if oa_ is not None and op2_ is not None and op2_[0] == getattr(self, 'cur_f', -1) and op2_[1].any():
            ob2_ = native2d_art(dict(wb_, pal=op2_[2]), AW, H, xk_, ax0); oa_[op2_[1]] = ob2_[op2_[1]]
        if oa_ is None: return None
        oa_ = np.ascontiguousarray(oa_[ry0:ry0 + AH]) & np.uint32(0xBFFFFFFF)
        _tt.append(time.perf_counter())
        cols_ = np.clip(np.floor((np.arange(AW) + ax0) / XK).astype(np.int64), 0, W - 1)
        d3a_ = np.ascontiguousarray(d3v[ry0:ry0 + AH][:, cols_])              # the worker's 1x 3D, columns mapped (layer order / coverage; the picture's 3D is the full-resolution one)
        qm_ = W / 2.0; am_ = qm_ * XK
        x0a_ = (np.asarray(x0row)[ry0:ry0 + AH].astype(np.float64) * 1.0 + np.floor((qm_ - rc) / sc) + (ax0 - am_)).astype(np.int32)   # backdrop 1:1 art columns around the view centre
        hi_ = getattr(self, '_art_n3', None) is not None and not getattr(self, '_art_fading', False)   # the 3D comes at full resolution: one pass (the mix
                                                                                                          #  without 3D) is the whole 2D frame; while the frame fades
                                                                                                          #  the 3D stays in the 1x mix (fades with it)
        if hi_:
            und_ = gpa.paint_view3(prio, bg, np.ascontiguousarray(np.asarray(ry)[ry0:ry0 + AH]), x0a_, np.ascontiguousarray(np.asarray(tintrow)[ry0:ry0 + AH]), 0, 1.0, vx + ax0, vy + ry0, d3a_, oa_,
                                   mirror=mirror_, xk=256, alt_rows=(_uw_rows(uw_)[ry0:ry0 + AH] if uw_ else None), alt_pal=(_uw_pals(uw_) if uw_ else None), under_only=True)
            fin_ = und_[..., :3]; vis_ = None
        else:
            fin_ = gpa.paint_view3(prio, bg, np.ascontiguousarray(np.asarray(ry)[ry0:ry0 + AH]), x0a_, np.ascontiguousarray(np.asarray(tintrow)[ry0:ry0 + AH]), 0, 1.0, vx + ax0, vy + ry0, d3a_, oa_,
                                   mirror=mirror_, xk=256, alt_rows=(_uw_rows(uw_)[ry0:ry0 + AH] if uw_ else None), alt_pal=(_uw_pals(uw_) if uw_ else None))
            fin_ = np.array(fin_, copy=True); und_, vis_ = None, None
        _tt.append(time.perf_counter())
        hov_ = None
        if hudsel.any():                                                       # the HUD: each of its entries moved to its view corner (the canvas rule by the entry's
            import native2d as _n2                                             #  centre on its DS screen; the left column - gauge, lives - by its own row) and drawn
            he_ = en_[hudsel].copy(); hz_ = _n2.sizes_of(he_['a0'], he_['a1']); db_ = ((he_['a0'].astype(np.int32) & 0x300) == 0x300).astype(np.int32) + 1   #  once at art resolution
            bw_ = hz_[:, 0] * db_; bh_ = hz_[:, 1] * db_; dw_ = int(np.ceil(256 * XK))
            ys_ = he_['y'].astype(np.int64); sy_ = np.where(huds[1][0].any() & (ys_ >= 192), ys_ - 192, ys_)   # row on its DS screen
            cxs_ = he_['x'].astype(np.float64) - ox + bw_ / 2.0; cys_ = sy_ + bh_ / 2.0                       # centre, DS screen px
            lft_ = (he_['x'].astype(np.int64) - ox) < 34
            yk_ = np.where(lft_, sy_ + bh_ / 2.0, cys_)
            bot_ = (yk_ >= 96) & ~((yk_ < 169) & (cxs_ < 26)); rgt_ = (cys_ < 96) & (cxs_ >= 128)
            ca_ = np.round(cxs_ * XK)                                                                         # art centre on the DS screen (art width 340)
            ca_ = np.where(rgt_, ca_ + (AW - dw_), ca_)
            he_['y'] = np.where(bot_, sy_ + (AH - 192), sy_)
            he_['x'] = (ca_ - bw_ / 2.0).astype(np.int64)                                                     # art x of the box (artx: placed, centre = x + bw/2)
            ha_ = native2d_art(dict(b_, ents=he_, artx=np.ones(len(he_), np.uint8)), AW, AH, xk_, 0)
            if ha_ is not None:
                m_ = (ha_ >> 31) == 1; hov_ = np.zeros((AH, AW, 4), np.uint8)
                hov_[..., 0] = ha_ & 255; hov_[..., 1] = (ha_ >> 8) & 255; hov_[..., 2] = (ha_ >> 16) & 255; hov_[..., 3] = np.where(m_, 255, 0)
        _tt.append(time.perf_counter())
        if os.environ.get('SR_ARTTIME'): print('ARTT2', [round((_tt[i + 1] - _tt[i]) * 1000, 1) for i in range(len(_tt) - 1)], file=sys.stderr)
        return {'fin': fin_, 'und': und_, 'vis': vis_, 'hov': hov_, 'ax0': ax0, 'ry0': ry0, 'cols': cols_, 'f': getattr(self, 'cur_f', -1)}

    def _fade_art(self, img, h, etop, vy, H, ry0):
        """m293: self.fade for the art frame (rows ry0.. of the view): the per-row brightness factors first; untouched rows are not converted."""
        R_ = ART_H
        if getattr(self, '_mbe', None) is not None:
            er_ = row_engine(h, vy, H)[ry0:ry0 + R_]; mo_ = np.zeros(R_, np.int32); fa_ = np.zeros(R_, np.int32)
            for e_ in (0, 1):
                m_, f_ = self._mbe[e_]
                if f_ and m_ in (1, 2): sel_ = er_ == e_; mo_[sel_] = m_; fa_[sel_] = f_
        else:
            bt = h[24] if etop == 0 else h[25]; mode = (bt >> 14) & 3; fac = min(bt & 31, 16); mb_ = getattr(self, '_mb', None)
            if mb_ is not None and (mode == 0 or fac == 0): mode, fac = mb_
            if mode == 0 or fac == 0: return img
            mo_ = np.full(R_, mode, np.int32); fa_ = np.full(R_, fac, np.int32)
        rows_ = np.flatnonzero((fa_ > 0) & ((mo_ == 1) | (mo_ == 2)))
        if not len(rows_): return img
        if img is None: return rows_                                          # (query: something fades)
        out_ = np.array(img, copy=True); c_ = out_[rows_].astype(np.int32); f_ = fa_[rows_][:, None, None]; up_ = (mo_[rows_] == 1)[:, None, None]
        out_[rows_] = np.where(up_, c_ + ((255 - c_) * f_) // 16, c_ - (c_ * f_) // 16).astype(np.uint8)
        return out_

    def _art_finish(self, passes, h, etop, vy, n3st_, H, W, cx, vx, XK):
        """m293: the art frame is this frame (Colors stages): fades as the canvas did, full resolution from the art-geometry 3D (already drawn
        at the top of compose), HUD overlay pieces; the DS-shaped canvas mix, its HUD steps and its full-resolution frame are not made."""
        af_ = self._artfr; ry0_ = af_['ry0']; _tf = [time.perf_counter()]
        fa_ = self._fade_art(af_['fin'][..., :3], h, etop, vy, H, ry0_)        # (no copy when nothing fades)
        hov_a_ = af_['hov']
        if hov_a_ is not None: hov_a_[..., :3] = self._fade_art(hov_a_[..., :3], h, etop, vy, H, ry0_)
        hia_ = None; _tf.append(time.perf_counter())
        if self._art_n3 is not None and _SRF is not None and af_['und'] is not None:   # (m302: a fading frame has no under-picture: its 3D stays in the 1x mix, as intended - no error line)
            try:
                cl_ = af_['cols']; rec_on_ = n3st_.get('rec') is not None and n3st_.get('fn') is not None
                rec_a_ = np.ascontiguousarray(n3st_['rec'][ry0_:ry0_ + ART_H][:, cl_]) if rec_on_ else None
                dr_a_ = np.ascontiguousarray(n3st_['drop'][ry0_:ry0_ + ART_H][:, cl_]) if n3st_.get('drop') is not None else None
                if rec_on_: N3MOD_.set_lut(n3st_['fn'].__name__, n3st_['fn'])
                if af_['und'] is None: raise RuntimeError('no under picture')
                if rec_a_ is None and dr_a_ is None and not getattr(self, '_art_fading', False):   # bit 0 = the 3D shows here (nothing in front): the pass's own flag
                    ma_ = np.ascontiguousarray(af_['und'][..., 3] >> 7)
                else: ma_ = _SRF.hires_mask(np.ascontiguousarray(fa_), np.ascontiguousarray(af_['fin'][..., :3]), np.ascontiguousarray(af_['und']), rec_a_, dr_a_)
                _tf.append(time.perf_counter())
                gpu_ = DGL['on'] and N3MOD_.shared()
                hia_ = N3MOD_.hires_art(fa_, af_['und'], ma_, rec_on_, ART_W, ART_H, NATIVE_SCALE, gpu_only=gpu_)
                hia_ = 'gpu' if gpu_ else (np.ascontiguousarray(hia_[..., [2, 1, 0]]) if hia_ is not None else None)
            except Exception as ex_: print('hires_art', repr(ex_), file=sys.stderr); hia_ = None
        _tf.append(time.perf_counter())
        if os.environ.get('SR_ARTTIME'): print('ARTT3', [round((_tf[i + 1] - _tf[i]) * 1000, 2) for i in range(len(_tf) - 1)], file=sys.stderr)
        r_ = fa_
        self._artout = (r_, fa_, hia_, _hud_pieces(hov_a_) if hov_a_ is not None else [])
        self.hires = None; self._hires_src = None; self._hudov = None; self._unsq_src = (r_, 0); self.unsq_c0 = 0
        if os.environ.get('SR_ARTLOG'): print('ARTOUT', getattr(self, 'cur_f', -1), round(float(fa_.mean()), 1), type(hia_).__name__, self._d3a is not None, file=sys.stderr)
        if os.environ.get('SR_ARTSHOT') and getattr(self, 'cur_f', 0) % int(os.environ.get('SR_ARTSHOT_EVERY', '10')) == 0:
            from PIL import Image as _I; im_ = fa_.copy()
            if hov_a_ is not None: hm_ = hov_a_[..., 3] > 0; im_[hm_] = hov_a_[..., :3][hm_]
            _I.fromarray(im_).save(os.path.join(os.environ['SR_ARTSHOT'], 'a%05d.png' % getattr(self, 'cur_f', 0)))
        if os.environ.get('SR_ARTOUT') and getattr(self, 'cur_f', 0) % int(os.environ.get('SR_ARTSHOT_EVERY', '10')) == 0:   # debug: the presented frame (1080 rows)
            from PIL import Image as _I; src_ = hia_ if isinstance(hia_, np.ndarray) else fa_; n_ = 3
            im_ = _I.fromarray(np.ascontiguousarray(src_[..., :3])).resize((ART_W * n_, ART_H * n_), _I.NEAREST)
            for pc_, x_, y_, k_ in _hud_place(self._artout[3], 0, 0, ART_W * n_, ART_H * n_, ART_W, ART_H): u_ = _hud_up(pc_, k_); im_.paste(_I.fromarray(u_), (x_, y_), _I.fromarray(u_[..., 3]))
            im_.save(os.path.join(os.environ['SR_ARTOUT'], 'o%05d.png' % getattr(self, 'cur_f', 0)))
        return r_

    def _super_model_gate(self, passes):
        """m274 (user: with the Super models in, the old colour masks are no longer needed in levels; make it so in all three games): once the
        Super / Burning Blaze model has been drawn in a stage with a character (header bit 31.0 seen for that stage name + character) - or
        for the first 120 frames without it while a model file is loaded for that character (bit 31.1: the swap lands ~40 frames after
        activation) - a Super frame without the model in place (the swap a few frames late after activation or a respawn, a strip for a save, a failed swap) gets
        none of the old mask paths - no body / whole-layer / blob recolour, no per-polygon Super table, no 2D aura or trail colours: those
        were where the gold leaked onto other objects. The frame shows the game's own colours (at worst the stock player for a frame or
        two). Stages / characters / games where the model is never drawn (no model file, arenas or scenes it does not reach) keep the masks.
        The frame is composed from copies of the records with the Super flag cleared (the main loop still sees it). SR_SUPER_MASKFALLBACK=1: old."""
        if 0 not in passes or 'hdr' not in passes[0] or os.environ.get('SR_SUPER_MASKFALLBACK'): return passes
        h = passes[0]['hdr']
        if len(h) <= 31 or not h[26]: return passes
        seen_ = getattr(self, '_smodel_seen', None)
        if seen_ is None: seen_ = self._smodel_seen = set()
        key_ = ((getattr(self, 'last', None) or ('',))[0], int(h[28]))
        if h[31] & 1:
            if os.environ.get('SR_SMGATELOG') and key_ not in seen_: print('SMGATE model seen', getattr(self, 'cur_f', -1), key_, file=sys.stderr)
            seen_.add(key_); return passes
        f_ = getattr(self, 'cur_f', -1); son_ = getattr(self, '_smodel_on', None)
        if son_ is None or son_[1] != f_ - 1: son_ = (f_, f_)                 # Super frames without the model: from when (a gap restarts the count)
        self._smodel_on = (son_[0], f_)
        early_ = bool(h[31] & 2) and f_ - son_[0] < 120                     # a model file is loaded for him / her: the swap usually lands within ~40 frames
        if os.environ.get('SR_SMGATELOG'): print('SMGATE nomodel', f_, key_, key_ in seen_, early_, file=sys.stderr)
        if key_ not in seen_ and not early_: return passes
        if os.environ.get('SR_SMGATELOG'): print('SMGATE', getattr(self, 'cur_f', -1), key_, file=sys.stderr)
        out_ = {}
        for k_, r_ in passes.items():
            if isinstance(r_, dict) and 'hdr' in r_ and len(r_['hdr']) > 26:
                h2_ = np.array(r_['hdr'], copy=True); h2_[26] = 0; out_[k_] = dict(r_, hdr=h2_)
                for c_ in ('_w3t', '_w3tc', '_spoly'): out_[k_].pop(c_, None)
            else: out_[k_] = r_
        return out_
    def compose(self, passes):
        """Addendum 138: every picture that is the two DS screens as they are (menus, cutscenes, title, results, special stages, loading, ...)
        gets its 3D at full resolution too (screen_hires per screen), when native 3D is on and no full-resolution frame was made already."""
        if os.environ.get('SR_PASSKEYS') and 0 in passes and getattr(self, 'cur_f', 0) % 200 == 0: print('KEYS', getattr(self, 'cur_f', -1), {k_: (getattr(v_, 'shape', None) or (len(v_) if hasattr(v_, '__len__') else v_)) for k_, v_ in passes[0].items() if k_ != 'hdr'}, file=sys.stderr)
        if os.environ.get('SR_ARTSCR_DUMP') and 0 in passes and passes[0].get('art') is not None and getattr(self, 'cur_f', 0) % int(os.environ.get('SR_ARTSHOT_EVERY', '25')) == 0:   # m294 debug
            from PIL import Image as _I
            for e9_, a9_ in enumerate(passes[0]['art']):
                if a9_ is not None: _I.fromarray(np.ascontiguousarray(a9_[0])).save(os.path.join(os.environ['SR_ARTSCR_DUMP'], 'art%05d_%d.png' % (getattr(self, 'cur_f', 0), e9_)))
        if os.environ.get('SR_SQLOG') and 0 in passes: print('SQ', getattr(self, 'cur_f', -1), (int(passes[0]['hdr'][29]) >> 28) & 3, int(passes[0]['hdr'][5]) & 0x8000, hex(int(passes[0]['hdr'][6]) & 0xFFFFFFFF), hex(int(passes[0]['hdr'][7]) & 0xFFFFFFFF), file=sys.stderr)
        if os.environ.get('SR_AFFLOG') and 0 in passes and (passes[0].get('w2d') or {}).get('ents') is not None:   # m292 debug: sprite matrices per engine
            from collections import Counter as _C; en9_ = passes[0]['w2d']['ents']
            print('AFF', getattr(self, 'cur_f', -1), [dict(_C([tuple(x) if (a & 0x100) else 'n' for x, a in zip(en9_['aff'][(en9_['eng'] & 1) == e9_].tolist(), en9_['a0'][(en9_['eng'] & 1) == e9_].tolist())]).most_common(3)) for e9_ in (0, 1)], hex(int(passes[0]['hdr'][6])), hex(int(passes[0]['hdr'][7])), file=sys.stderr)
        if getattr(self, 'cur_f', 0) - getattr(self, '_bart_f', -999) > 8: self._bheld = [None, None]; self._bart = None   # m296: the arena's held screens last 8 frames past the last arena frame
        if os.environ.get('SR_ARTPRES') and 0 in passes: a9_ = passes[0].get('art'); print('ARTPRES', getattr(self, 'cur_f', -1), None if a9_ is None else [x_ is not None for x_ in a9_], getattr(self, '_sq2', None), file=sys.stderr)
        self._art2 = passes[0].get('art') if (GAME == 'BXS' and 0 in passes and not os.environ.get('SR_COL_ARTSCR_OFF')) else None   # m294: the worker's art-width screens
        if GAME == 'BXS' and 0 in passes and not os.environ.get('SR_COL_DUALSQ_OFF') and os.environ.get('SR_COL_MENU_ART'):   # m302: menus are the DS's own screens (no 340-wide stretch)   # m292 (user: Colors' two-screen scenes had the wrong aspect too): which DS
            h9_ = passes[0]['hdr']; q9_ = (int(h9_[29]) >> 28) & 7; atop_ = bool(int(h9_[5]) & 0x8000)   #  screens show the squeezed 340-column world (worker hdr[29] bits
            sh_ = self.__dict__.setdefault('_sqh', []); sh_.append(q9_ & 3); del sh_[:-4]                 #  28 / 29: engine A / B BG2-3 or sprites at pa = 340; bit 30: the 3D
            scn_ = any(sh_)                                                                                 #  projection's x / y = 192 / 340). The boss arenas alternate the 3D
            evA_ = bool(q9_ & 1) or (bool(q9_ & 4) and scn_); evB_ = bool(q9_ & 2)                         #  between the screens each frame: a screen counts as squeezed if it was
            ev_ = (evA_, evB_) if atop_ else (evB_, evA_)                                                  #  in either of the last two frames (top, bottom). Menus and the title
            ph_ = self.__dict__.setdefault('_sqp', []); ph_.append(ev_); del ph_[:-2]                       #  (plain BG text, no squeezed sprites) stay as they are
            self._sq2 = (any(e_[0] for e_ in ph_), any(e_[1] for e_ in ph_))
        else: self._sq2 = (False, False)
        self._ncomp = getattr(self, '_ncomp', 0) + 1                          # m133: compose calls (serial of the one-frame-late readback)
        _DBGF[0] = getattr(self, 'cur_f', 0); self.unsq_c0 = 0                                                      # m149: set by the stage view's HUD step when the Colors view is unsqueezed
        if os.environ.get('SR_DSDUMP') and getattr(self, 'cur_f', -1) in {int(x_) for x_ in os.environ['SR_DSDUMP'].split(',')} and 'rgb' in passes[0]:   # m232/m233 debug: both DS screens + header (any scene)
            from PIL import Image; Image.fromarray(np.concatenate([np.asarray(passes[0]['rgb'][0], np.uint8), np.asarray(passes[0]['rgb'][1], np.uint8)], 0)).save('/tmp/ds_%d.png' % self.cur_f); print('DSDUMP', self.cur_f, 'hdr', [hex(int(x_)) for x_ in passes[0]['hdr']], file=sys.stderr)
        if os.environ.get('SR_R0DUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_R0DUMP']) and 0 in passes:   # debug (m311): the centre record
            import pickle as _pk; _pk.dump({k9_: v9_ for k9_, v9_ in passes[0].items() if isinstance(k9_, str) and not k9_.startswith('_')}, open('/tmp/r0_%d.pkl' % self.cur_f, 'wb'))
        passes = self._super_model_gate(passes)
        r_ = self._compose(passes)
        img_ = r_[0] if isinstance(r_, tuple) else r_
        self._dsframe = False
        if os.environ.get('SR_IMGDUMP') and isinstance(img_, np.ndarray) and getattr(self, 'cur_f', -1) in {int(x_) for x_ in os.environ['SR_IMGDUMP'].split(',')}: from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(img_)).save('/tmp/img_%d.png' % self.cur_f)   # debug (m303): the composed DS pair
        if (GAME == 'BXS' and 0 in passes and (int(passes[0]['hdr'][30]) & 0x40000) and not getattr(self, '_twoscr', False) and isinstance(img_, np.ndarray)
                and img_.shape == (384, 256, 3) and not os.environ.get('SR_COL_ARTSCR_OFF')): self._m310fit = self._m310_fits(passes[0]) if os.environ.get('SR_COL_MENU_UNSQ') else [True, True]; self._held_art(passes[0], img_, 'menu')   # m296: the opening / title (3D on both screens by capture)
        elif (GAME == 'BXS' and 0 in passes and passes[0].get('art') and not (int(passes[0]['hdr'][30]) & 0x40000) and isinstance(img_, np.ndarray) and img_.shape == (384, 256, 3)
                and getattr(self, '_bart_f', -9) != getattr(self, 'cur_f', 0) and getattr(self, 'last', ('', ''))[1] != 'boss'   # (not an arena / wide pause frame)
                and ((os.environ.get('SR_COL_MENU_UNSQ') and any(a9_ is not None for a9_ in passes[0]['art']))   # m310 test switch (default: the DS screens, m309)
                     or (os.environ.get('SR_COL_MENU_ART') and any(a9_ is not None and int((a9_[2] == 1).sum()) > 16 for a9_ in passes[0]['art'])))
                and not os.environ.get('SR_COL_ARTSCR_OFF')):   # m310: every squeezed Colors screen outside the stages / arenas (menus, map, results, cut-scenes) unsqueezed at the DS size   # m298 (user: results-screen 3D
            ft_ = self._m310_fits(passes[0]) if not os.environ.get('SR_COL_MENU_ART') else [True, True]; self._m310fit = ft_
            a3_ = [a9_ is not None and len(a9_) > 3 and a9_[3] is not None for a9_ in passes[0]['art']]
            if not any(f9_ is False and a3_[k9_] for k9_, f9_ in enumerate(ft_)) and any(ft_):   # a 3D screen that does not fit: the m309 way (DS shape, hi-res) this frame
                self._bheld = [None, None]; self._held_art(passes[0], img_, 'menu', delay=False)   #  blocky): a squeezed screen with 3D (results, menus) drawn as the arenas, this frame's pictures
        if (NATIVE_USE and NATIVE_SCALE > 1 and getattr(self, '_hires_src', None) is not img_ and isinstance(img_, np.ndarray) and img_.shape == (384, 256, 3)
                and getattr(self, '_bart_f', -9) != getattr(self, 'cur_f', 0)   # m297: held-art frames (arenas / opening) need no matching
                and getattr(self, '_w3h', None) and self._w3h[0].get('n', 0) > 0 and not os.environ.get('SR_NATIVE_NOSCREEN')):
            lay_ = passes[0].get('lay') if (0 in passes and not os.environ.get('SR_LAY_OFF')) else None   # m249: exact layers from the worker where it has them
            if os.environ.get('SR_LAYDBG') and getattr(self, 'cur_f', 0) % 20 == 0: print('LAYDBG', getattr(self, 'cur_f', 0), hex(int(passes[0]['hdr'][30]) & 0xFFFFFFFF) if 0 in passes else None, None if lay_ is None else [None if x_ is None else int(x_[1].sum()) for x_ in lay_], file=sys.stderr)
            hs_ = [None, None]
            for e_ in (0, 1):
                if lay_ is not None:                                                  # the worker says where live 3D shows: a screen without it stays 1x
                    if lay_[e_] is not None:
                        try: hs_[e_] = screen_hires_lay(img_[192 * e_:192 * (e_ + 1)], lay_[e_], self._w3h, NATIVE_SCALE, 'ds%d' % e_)
                        except Exception as ex_: print('screen_hires_lay', repr(ex_), file=sys.stderr); hs_[e_] = None
                    if hs_[e_] is not None or os.environ.get('SR_LAY_NOFALLBACK'): continue   # a screen without live 3D (display-captured 3D in cut-scenes) or no list match keeps the old matching
                hs_[e_] = screen_hires(img_[192 * e_:192 * (e_ + 1)], self._w3h, 256, 192, 0, NATIVE_SCALE, 'ds%d' % e_)
            if GAME == 'ASC' and not os.environ.get('SR_SCREEN_BOTH_OLD') and hs_[0] is not None and hs_[1] is not None:   # m245 (user: ghost of the 3D on the skip panel): the 3D is on one screen; the other matched only through the black backdrop (none of the 3D's coloured pixels on it)
                for w_ in (0, 1):
                    iw_, io_ = _SCRS.get('ds%d' % w_), _SCRS.get('ds%d' % (1 - w_))
                    if iw_ and io_ and io_[0] >= 0.9 and iw_[0] < io_[0] and iw_[1] is not None and iw_[1] < 0.15:
                        hs_[w_] = None; _SCRD['ds%d' % w_] = _SCRD.get('ds%d' % w_, 0) + 1; _SCRD['ds%d' % (1 - w_)] = 0   # (the fly-away alternates the 3D between the screens every frame: only the same screen dropped again and again counts)
                        if _SCRD['ds%d' % w_] >= 3: _SCRB.setdefault('ds%d' % w_, [0, 0])[0] = 3   # dropped for 3 frames in a row: not matched for the next 3
                        break
                else: _SCRD['ds0'] = _SCRD['ds1'] = 0
            if getattr(self, 'cur_f', 0) % 120 == 0: _d3log('f%d ds-pair %s hires %s scores %s %s lay %s cands %d' % (getattr(self, 'cur_f', -1), self.last, [type(h_).__name__ for h_ in hs_], _SCRS.get('ds0'), _SCRS.get('ds1'), None if lay_ is None else [None if l9_ is None else int(np.asarray(l9_[1]).sum()) for l9_ in lay_], len(self._w3h)))
            self._dsframe = True                                             # m187: hub / menu / cut-scene screens with 3D (see DGL['scr_novs'])
            if any(h_ is not None for h_ in hs_):
                self.hires = _join_screens(hs_, [img_[192 * e_:192 * (e_ + 1)] for e_ in (0, 1)], NATIVE_SCALE)
                if os.environ.get('SR_HIRES_SAVE') and isinstance(self.hires, np.ndarray) and getattr(self, 'cur_f', -1) % int(os.environ.get('SR_HIRES_EVERY', '10')) == 0: from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(N3MOD_.to_rgb(self.hires) if self.hires.shape[-1] == 4 else self.hires[..., :3])).save(os.path.join(os.environ['SR_HIRES_SAVE'], 'u%05d.png' % getattr(self, 'cur_f', -1)))   # debug (m194)
                self._hires_src = img_
        self._solo = self._skip_panel(img_) if (GAME in ('ASC', 'A3Y') and isinstance(img_, np.ndarray) and img_.shape == (384, 256, 3) and not os.environ.get('SR_R1_SOLO_OFF')) else None
        if not os.environ.get('SR_FLICKER_OLD'):                              # m251 (user video: the Rush 1 fly-up before the boss acts flickers): those cut-scenes draw
            r_ = self._persist(r_)                                             #  their glow / characters only every other frame (the DS's slow LCD blends that into one
        return r_                                                              #  steady half-transparent picture); see _persist
    def _held_art(self, r0, img, lay, delay=True):
        """m294 / m296 (user: boss HUD sprites not 1:1, 3D not at full resolution, flicker; the opening menu's 3D Sonic flickers and changes
        aspect): Colors scenes with 3D on both screens by display capture (boss arenas, the opening / title): each frame engine A draws one
        screen's scene (captured, shown on that screen from the next frames). The worker sends it at art width (340 x 192: 2D 1:1, mask of
        where the 3D shows); its 3D is drawn from this frame's own list in art geometry at full resolution and mixed with the 2D (hires_art,
        read back); the screen keeps that picture until engine A draws it again: no matching, no alternating widths. lay: 'boss' (stacked
        arena) or 'menu' (the menus layout)."""
        if getattr(self, '_bart_lay', lay) != lay: self._bheld = [None, None]   # m299: a new kind of scene (arena -> results) starts with no held pictures
        self._bart_lay = lay; self._bart_f = getattr(self, 'cur_f', 0)
        hb_ = self.__dict__.setdefault('_bheld', [None, None])
        if delay: self._bart = (img, list(hb_), lay)                         # shown: the pictures made before this frame (they match the captures shown now)
        for e_, a9_ in enumerate(r0.get('art') or (None, None)):
            if a9_ is None: continue
            if os.environ.get('SR_W3D_DUMP') and 'w3d' in r0 and getattr(self, 'cur_f', -1) >= int(os.environ.get('SR_W3D_FROM', '0')):   # debug (m308): the arena screen's list + art pictures per frame
                import pickle as _pk; _pk.dump({'f': getattr(self, 'cur_f', -1), 'e': e_, 'w3d': r0['w3d'], 'art': a9_, 'hdr': np.array(r0['hdr']), 'rgb': np.array(r0['rgb'])}, open(os.path.join(os.environ['SR_W3D_DUMP'], 'w%05d.pkl' % getattr(self, 'cur_f', -1)), 'wb'))
            rgb_ = np.ascontiguousarray(a9_[0]); ent_ = {'rgb': rgb_, 'hi': None, 'k': -1, 'n': self.__dict__.get('_bhn', 0), 'w': int(rgb_.shape[1])}
            AW_ = int(rgb_.shape[1]); WW_ = _WW(); AX0_ = -((AW_ - WW_) // 2); S_ = NATIVE_SCALE
            if AW_ > WW_ and not os.environ.get('SR_WIDEBOSS_FULLSCALE'): S_ = max(1, min(NATIVE_SCALE, max(2, -(-int((DGL.get('wsize') or (1920, 1080))[0]) // AW_))))   # m308: wide screens at the scale the window shows (1920: 3x; same pixel count as the 340-wide screens at 4x)   # m308: art width (340, or the 'Widescreen bosses' width): the world centred, 3D drawn across all of it
            m310_ = lay == 'menu' and bool(os.environ.get('SR_COL_MENU_UNSQ')) and not os.environ.get('SR_COL_MENU_ART')   # m310: menus / results / cut-scenes - the DS screen at 1:1 (centre 256 art columns)
            if m310_ and (len(a9_) < 4 or a9_[3] is None) and not (int(r0['hdr'][30]) & 0x40000): pass   # (no live 3D on this screen: its 2D only - another screen's list must not be drawn here)
            elif NATIVE_USE and (NATIVE_SCALE > 1 or AW_ > WW_) and 'w3d' in r0 and N3MOD_.has_artgeo() and not os.environ.get('SR_COL_BOSSHI_OFF'):   # m309: wide screens always (3D resolution Off too: their sides are only the renderer's)
                try:
                    N3MOD_.init(256, 192, NATIVE_SCALE)
                    N3MOD_.render_art(r0['w3d'], 0, 0, XK, AX0_, AW_, 192, S_, flags=2)
                    if os.environ.get('SR_N3FULL_SAVE') and getattr(self, 'cur_f', 0) % 50 in (0, 1):   # debug (m298): the list rendered alone at full resolution, the mask, the under-picture
                        from PIL import Image as _I; fl_ = N3MOD_.render(r0['w3d'], 256, 192, NATIVE_SCALE, 0, 0, flags=16)
                        _I.fromarray(np.ascontiguousarray(np.stack([fl_ & 255, (fl_ >> 8) & 255, (fl_ >> 16) & 255], -1).astype(np.uint8))).save(os.path.join(os.environ['SR_N3FULL_SAVE'], 'full%05d_%d.png' % (self.cur_f, e_)))
                        _I.fromarray((a9_[2] * 120).astype(np.uint8)).save(os.path.join(os.environ['SR_N3FULL_SAVE'], 'mask%05d_%d.png' % (self.cur_f, e_)))
                        if len(a9_) > 3 and a9_[3] is not None: _I.fromarray(np.ascontiguousarray(a9_[3])).save(os.path.join(os.environ['SR_N3FULL_SAVE'], 'und%05d_%d.png' % (self.cur_f, e_)))
                        N3MOD_.render_art(r0['w3d'], 0, 0, XK, AX0_, AW_, 192, S_, flags=2)
                    m3_ = a9_[2] == 1; und_ = a9_[3] if (len(a9_) > 3 and not os.environ.get('SR_ARTUND_OFF')) else None
                    if und_ is not None:                                        # m298/m301 (user: Sonic / Wisps still blocky): the hi-res 3D goes over the picture
                        m3_ = a9_[2] != 0; und_ = np.ascontiguousarray(und_)    #  under it (the line drawn again with the 3D layer empty) everywhere no sprite or
                    else: und_ = rgb_                                           #  BG in front of the 3D covers it: its own edges, never the 1x outline
                    if AW_ > WW_ and und_ is not rgb_ and not os.environ.get('SR_ARENA_BGFILL_OFF'): und_ = np.ascontiguousarray(self._arena_bg(und_, a9_[2], e_))   # m308: the arena BG past the DS columns from the ROM picture
                    mk_ = np.ascontiguousarray(m3_.astype(np.uint8))
                    gpu_ = DGL['on'] and N3MOD_.shared() and N3MOD_.has_hia_k() and bool(os.environ.get('SR_COL_BOSSHI_GPU')) and not m310_   # m296: read back by default (the texture path showed the 1x picture on the user's GPU)
                    hi_ = N3MOD_.hires_art(rgb_, und_, mk_, False, AW_, 192, S_, gpu_only=gpu_)
                    if gpu_: ent_['k'] = N3MOD_.art_latest(); self._bhn = self.__dict__.get('_bhn', 0) + 1; ent_['n'] = self._bhn
                    elif hi_ is not None: ent_['hi'] = hi_
                except Exception as ex_:
                    if not getattr(self, '_bhierr', False): self._bhierr = True; print('held art hires_art', repr(ex_), file=sys.stderr)
                    import traceback as _tb; _d3log('f%d held-art FAIL %s | %s' % (getattr(self, 'cur_f', -1), repr(ex_), _tb.format_exc().replace('\n', ' / ')[-600:]))
                    if AW_ > WW_:                                                   # m309: a wide screen without its 3D: the sides black (never the edge columns
                        self.__dict__['_wbf_n'] = self.__dict__.get('_wbf_n', 0) + 1; rgb_ = np.array(rgb_); EX9_ = (AW_ - WW_) // 2; rgb_[:, :EX9_] = 0; rgb_[:, EX9_ + WW_:] = 0; ent_['rgb'] = rgb_
                        if self._wbf_n >= 30: self._wbfail = True                  #  stretched); after 30 failures the worker goes back to 340
            elif getattr(self, 'cur_f', 0) % 120 == 0: _d3log('f%d held-art skipped: use %s scale %d w3d %s artgeo %s off %s' % (getattr(self, 'cur_f', -1), NATIVE_USE, NATIVE_SCALE, 'w3d' in r0, N3MOD_.has_artgeo(), bool(os.environ.get('SR_COL_BOSSHI_OFF'))))
            fit9_ = (getattr(self, '_m310fit', None) or [True, True])[e_]
            if m310_ and AW_ == 340 and fit9_ is False and not (int(r0['hdr'][30]) & 0x40000): hb_[e_] = None; continue   # (does not fit: the DS's own screen)
            if m310_ and AW_ == 340 and fit9_ is not False:                    # m310: crop to the DS screen: UI at its DS place (core), squeezed content 1:1
                if ent_['hi'] is not None: s9_ = ent_['hi'].shape[1] // 340; ent_['hi'] = np.ascontiguousarray(ent_['hi'][:, 42 * s9_:298 * s9_])
                ent_['rgb'] = np.ascontiguousarray(rgb_[:, 42:298]); ent_['w'] = 256
            if getattr(self, 'cur_f', 0) % 120 < 2: _d3log('f%d held-art %s screen %d hi %s k %d' % (getattr(self, 'cur_f', -1), lay, e_, None if ent_['hi'] is None else ent_['hi'].shape, ent_['k']))
            hb_[e_] = ent_
        if not delay: self._bart = (img, list(hb_), lay)
        if os.environ.get('SR_BOSSHI_SAVE') and getattr(self, 'cur_f', 0) % 50 == 0:
            from PIL import Image as _I
            for e_, en_ in enumerate(hb_):
                if en_ is not None and en_['hi'] is not None: _I.fromarray(np.ascontiguousarray(en_['hi'][..., [2, 1, 0]])).save(os.path.join(os.environ['SR_BOSSHI_SAVE'], 'bh%05d_%d.png' % (self.cur_f, e_)))
    def _wide_pause(self, r0, img):
        """m308: the arena paused (Start): the game stops capturing and both screens hold a still - no arena pictures come, and after 8 frames
        the view fell back to the DS screens (16:9 -> 4:3). While the stills are the last arena frame's scene (mean change < 10 outside the
        panel), the wide held pictures stay up with the game's pause panel (the pixels that changed in the screen's middle, DS x 34-221,
        y 20-171) laid over them, unsqueezed (340/256) at its art place. Results / other scenes differ everywhere: not touched."""
        bt_ = getattr(self, '_bart', None); ds0_ = getattr(self, '_arena_ds', None); hb_ = getattr(self, '_bheld', None)
        if os.environ.get('SR_WPLOG'): print('WP f%d bart %s ds0 %s hb %s' % (getattr(self, 'cur_f', -1), bt_ is not None, ds0_ is not None, [None if x_ is None else x_.get('w') for x_ in (hb_ or [])]), file=sys.stderr)
        if bt_ is None or ds0_ is None or not hb_ or not any(x_ is not None and x_.get('w', _WW()) > _WW() for x_ in hb_): return
        if getattr(self, 'cur_f', 0) - getattr(self, '_bart_f', -999) > 900: return
        _cv = _NPCV   # m309: no OpenCV in the bundled Python
        now_ = np.asarray(r0['rgb']); new_ = []
        k9_ = (id(hb_[0]), id(hb_[1]), hash(now_[:, ::2, ::2].tobytes()))   # m310 (user: 30 fps while paused): the stills only change when the panel does -
        wc_ = getattr(self, '_wpc', None)                                     #  the patched pictures are reused (m309 copied ~9 MB of hi-res pictures per frame)
        if wc_ is not None and wc_[0] == k9_: self._bart = (img, wc_[1], 'boss'); self._bart_f = getattr(self, 'cur_f', 0); return
        et_ = 0 if r0['hdr'][5] & 0x8000 else 1
        sm_ = lambda a9_: _cv.resize(a9_, (16, 12), interpolation=_cv.INTER_AREA).astype(np.int16)   # shift-tolerant scene check
        for e_ in (0, 1):
            en_ = hb_[e_]
            if en_ is None: new_.append(None); continue
            cand_ = [p9_[k9_] for p9_ in (getattr(self, '_arena_sm', None) or []) for k9_ in (0, 1)]   # (the arena frames swap which screen holds which capture: the closest one;
            sn_ = sm_(now_[e_]); dd_ = min([float(np.abs(sn_ - c9_).mean()) for c9_ in cand_] or [999.0])   #  thumbnails made when stored)
            if os.environ.get('SR_WPLOG'): print('WP f%d e%d scene diff %.1f' % (getattr(self, 'cur_f', -1), e_, dd_), file=sys.stderr)
            if dd_ > 30: return                                               # another scene (results): the normal way (pause: HUD gone + panel ~16)
            mid_ = np.zeros((192, 256), bool); mid_[20:172, 34:222] = True
            try: ob_ = self.dense(r0, et_ if e_ == 0 else 1 - et_, 'obj') != 0
            except Exception: ob_ = np.zeros((192, 256), bool)
            d_ = ob_
            pm_ = d_ & mid_
            if not pm_.any() or en_.get('k', -1) >= 0: new_.append(en_); continue
            ys_, xs_ = np.nonzero(pm_); y0_, y1_ = max(0, ys_.min() - 2), min(192, ys_.max() + 3); x0_, x1_ = max(0, xs_.min() - 2), min(256, xs_.max() + 3)
            WW_ = _WW(); AW_ = en_.get('w', WW_); EX_ = (AW_ - WW_) // 2
            ax0_ = EX_ + int(round(x0_ * WW_ / 256.0)); aw_ = max(1, int(round((x1_ - x0_) * WW_ / 256.0)))
            e2_ = dict(en_)
            for key_ in ('hi', 'rgb'):
                im_ = en_.get(key_)
                if im_ is None: continue
                sc_ = im_.shape[0] // 192
                pt_ = _cv.resize(np.ascontiguousarray(now_[e_][y0_:y1_, x0_:x1_]), (aw_ * sc_, (y1_ - y0_) * sc_), interpolation=_cv.INTER_NEAREST)
                if key_ == 'hi': pt_ = pt_[..., ::-1]                                      # (the hi-res pictures are BGR(A))
                pk_ = _cv.resize(np.ascontiguousarray(pm_[y0_:y1_, x0_:x1_].astype(np.uint8)), (aw_ * sc_, (y1_ - y0_) * sc_), interpolation=_cv.INTER_NEAREST) != 0   # the panel's own pixels
                bk_ = self.__dict__.setdefault('_wpbuf', {}); kb_ = (e_, key_)        # m310: one working copy per pause (the held picture is not touched): the last
                o_, pr_ = bk_.get(kb_, (None, None))                                  #  panel's rectangle is put back from the held picture, then the new one pasted
                if o_ is None or o_.shape != im_.shape or bk_.get((e_, key_, 'src')) is not im_: o_ = np.array(im_); pr_ = None; bk_[(e_, key_, 'src')] = im_
                elif pr_ is not None: o_[pr_[0]:pr_[1], pr_[2]:pr_[3]] = im_[pr_[0]:pr_[1], pr_[2]:pr_[3]]
                hh_ = min(pt_.shape[0], o_.shape[0] - y0_ * sc_); ww_ = min(pt_.shape[1], o_.shape[1] - ax0_ * sc_); bk_[kb_] = (o_, (y0_ * sc_, y0_ * sc_ + hh_, ax0_ * sc_, ax0_ * sc_ + ww_))
                np.copyto(o_[y0_ * sc_:y0_ * sc_ + hh_, ax0_ * sc_:ax0_ * sc_ + ww_, :3], pt_[:hh_, :ww_, :3], where=pk_[:hh_, :ww_, None])
                e2_[key_] = o_
            new_.append(e2_)
        if not any(x_ is not None and x_ is not hb_[k_] for k_, x_ in enumerate(new_)): return   # no panel on either screen (fades, results): the normal way
        self._bart = (img, new_, 'boss'); self._bart_f = getattr(self, 'cur_f', 0); self._wpc = (k9_, new_)
        if os.environ.get('SR_BOSSHI_SAVE') and getattr(self, 'cur_f', 0) % 25 == 0:   # debug
            from PIL import Image as _I
            for e_, en_ in enumerate(new_):
                if en_ is not None and en_.get('hi') is not None: _I.fromarray(np.ascontiguousarray(en_['hi'][..., [2, 1, 0]])).save(os.path.join(os.environ['SR_BOSSHI_SAVE'], 'bp%05d_%d.png' % (self.cur_f, e_)))
    def _m310_fits(self, r0):
        """m310: per screen, does its squeezed content fit the DS's 256 columns once unsqueezed? (core: affine BG / affine sprite pixels past
        the columns, art tuple [4]; 3D: the list's polygons in art geometry, full-screen backdrop quads and hidden ones left out). A screen that
        does not fit stays the DS's own for 30 frames (no flicker between the two looks). -> [fit0, fit1] (None: no art for that screen)."""
        art_ = r0.get('art') or (None, None); out_ = [None, None]; fc_ = getattr(self, 'cur_f', 0); bad_ = self.__dict__.setdefault('_m310bad', [-999, -999])
        for e_, a9_ in enumerate(art_):
            if a9_ is None: continue
            ok_ = (len(a9_) < 5 or int(a9_[4]) <= 24)
            if ok_ and len(a9_) > 3 and a9_[3] is not None and 'w3d' in r0 and r0['w3d'].get('n', 0) > 0:
                try:
                    P_ = np.frombuffer(r0['w3d']['polys'], _P3DT); P_ = P_[(P_['fl'] & (2 | 64)) == 0]
                    if len(P_):
                        v_ = P_['v']['p'].astype(np.float64); w_ = v_[..., 3]; nv_ = P_['nv'][:, None] > np.arange(4)[None, :]; gd_ = nv_ & (w_ > 0)
                        X_ = (P_['vp'][:, 0:1] + (v_[..., 0] / np.where(w_ > 0, w_, 1) + 1.0) * P_['vp'][:, 2:3] * 0.5) * XK
                        if gd_.any() and (float(X_[gd_].min()) < 40 or float(X_[gd_].max()) > 300): ok_ = False
                except Exception: pass
            if not ok_: bad_[e_] = fc_
            out_[e_] = fc_ - bad_[e_] > 30
        return out_
    def _arena_bg(self, und, mk, e):
        """m308 (user: the boss backgrounds tile at their map width - 1024 x 256, 512 x 512 sheets): the arena BG maps stream into VRAM (the DS
        holds only the slice it shows; past it the map is empty or old columns), so the art screen's sides are filled from the game's own full
        picture in the ROM (bg/<tag>.bbg, decoded once). Each frame the DS columns of the picture under the 3D (art MG..MG+255, BG 1:1) are
        located in it (tracked +-16 px / +-6 rows, else a quarter-scale template search), a per-channel gain / offset fitted on the DS columns
        (fades, flashes) and every non-sprite side pixel taken from it. A poor match leaves the screen as it was. SR_ARENA_BGFILL_OFF=1: off."""
        _cv = _NPCV   # m309: no OpenCV in the bundled Python
        AW_ = und.shape[1]; MG_ = (AW_ - 256) // 2
        if MG_ <= 0 or os.environ.get('SR_ARENA_BGFILL_OFF'): return und
        tag_ = str(getattr(self, 'last', ('', ''))[0] or '').split('.')[0]
        cache_ = self.__dict__.setdefault('_abg', {})
        if tag_ not in cache_:
            pic_ = None
            try:
                fn_ = 'bg/%s.bbg' % tag_
                if fn_ in self.rom.files:
                    b_ = self.rom.read(fn_); b_ = v.lz10(b_) if b_[:1] == b'\x10' else b_
                    pic_ = np.ascontiguousarray(np.asarray(v.decode_bbg(b_, True)[0])[..., :3]).astype(np.uint8)
            except Exception as ex_: print('arena bg decode', tag_, repr(ex_), file=sys.stderr); pic_ = None
            cache_[tag_] = {'pic': pic_, 'off': [None, None]}
        ent_ = cache_[tag_]; P_ = ent_['pic']
        if P_ is None: return und
        H_, W_ = P_.shape[:2]
        T_ = ent_.get('tile')
        if T_ is None:
            T_ = ent_['tile'] = np.ascontiguousarray(np.tile(P_, (2, 2, 1)))   # wraps both ways
            ent_['tile4'] = _cv.resize(T_, (T_.shape[1] // 4, T_.shape[0] // 4), interpolation=_cv.INTER_AREA)
        if 'gray' not in ent_: ent_['gray'] = _cv.cvtColor(T_, _cv.COLOR_RGB2GRAY); ent_['gray4'] = _cv.cvtColor(ent_['tile4'], _cv.COLOR_RGB2GRAY)
        G_ = ent_['gray']; dsu_ = np.ascontiguousarray(und[:, MG_:MG_ + 256]); ok_ = (mk[:, MG_:MG_ + 256] != 0)
        if ok_.mean() < 0.3: return und
        dg_ = _cv.cvtColor(dsu_, _cv.COLOR_RGB2GRAY)
        if not ok_.all() and not os.environ.get('SR_ARENA_MATCHSPR'):          # m316 (Starlight Carnival boss after a retry: green bars): the 3-2-1 digits spoiled the match - sprite
            n0_ = np.maximum(ok_.sum(1), 1); fm_ = ((dg_ * ok_).sum(1) / n0_).astype(np.uint8)   #  pixels count as their row's mean
            dg_ = np.ascontiguousarray(np.where(ok_, dg_, fm_[:, None]))
        if float(dg_[::4, ::4].std()) < 3: return und                       # a flat screen (white / black fade): nothing to place by
        def local_(cx_, cy_, rx_, ry_):                                      # template match of the DS columns in a window around (cx, cy)
            x0_ = (cx_ - rx_) % W_; y0_ = (cy_ - ry_) % H_
            win_ = G_[y0_:y0_ + 192 + 2 * ry_, x0_:x0_ + 256 + 2 * rx_]
            r9_ = _cv.matchTemplate(win_, dg_, _cv.TM_CCOEFF_NORMED); _, mx9_, _, at9_ = _cv.minMaxLoc(r9_)
            return mx9_, (x0_ + at9_[0]) % W_, (y0_ + at9_[1]) % H_
        off_ = ent_['off'][e]; best_ = None
        if off_ is not None:
            vx_, vy_ = ent_.setdefault('vel', [(0, 0), (0, 0)])[e]
            best_ = local_(off_[0] + vx_, off_[1] + vy_, 20, 8)
        if best_ is None or best_[0] < 0.85:
            q_ = _cv.resize(dg_, (64, 48), interpolation=_cv.INTER_AREA)
            r_ = _cv.matchTemplate(ent_['gray4'][:H_ // 4 + 48, :W_ // 4 + 64], q_, _cv.TM_CCOEFF_NORMED)
            _, _, _, mn_ = _cv.minMaxLoc(r_)
            best_ = local_(mn_[0] * 4 % W_, mn_[1] * 4 % H_, 6, 6)
        if os.environ.get('SR_ABGLOG') and getattr(self, 'cur_f', 0) % 30 < 2: print('ABG f%d %s e%d off %d,%d score %.3f' % (getattr(self, 'cur_f', -1), tag_, e, best_[1], best_[2], best_[0]), file=sys.stderr)
        fc9_ = getattr(self, 'cur_f', 0); lk_ = ent_.setdefault('lastok', [-999, -999])
        if best_[0] < 0.85:
            if off_ is not None and fc9_ - lk_[e] <= 20 and best_[0] >= 0.5:   # a frame or two the match misses (a big sprite, a flash edge): the
                vx_, vy_ = ent_['vel'][e]; best_ = (best_[0], (off_[0] + vx_) % W_, (off_[1] + vy_) % H_)   #  predicted place
            else: ent_['off'][e] = None; return und                          # not this picture (or a scene change): as it was
        else: lk_[e] = fc9_
        if off_ is not None:
            d9_ = (((best_[1] - off_[0] + W_ // 2) % W_) - W_ // 2, ((best_[2] - off_[1] + H_ // 2) % H_) - H_ // 2)
            ent_['vel'][e] = d9_ if abs(d9_[0]) <= 32 and abs(d9_[1]) <= 16 else (0, 0)
        ent_['off'][e] = (best_[1], best_[2]); dx_, dy_ = best_[1], best_[2]
        ds_ = dsu_
        rows_ = (np.arange(192) + dy_) % H_
        TR_ = T_[dy_:dy_ + 192]                                                 # (the tile repeats the picture twice both ways: plain slices)
        Pd_ = TR_[:, dx_:dx_ + 256:4].astype(np.float32); Dd_ = ds_[:, ::4].astype(np.float32); Md_ = ok_[:, ::4].astype(np.float32)   # the DS columns, row by row:
        n_ = Md_.sum(1, keepdims=True); nn_ = np.maximum(n_, 1.0)                                                                              # per-row gain / offset (the game's
        mp_ = (Pd_ * Md_[..., None]).sum(1) / nn_; md_ = (Dd_ * Md_[..., None]).sum(1) / nn_                                                   #  fog / horizon fades are rows)
        vp_ = ((Pd_ - mp_[:, None]) ** 2 * Md_[..., None]).sum(1) / nn_; cv9_ = ((Pd_ - mp_[:, None]) * (Dd_ - md_[:, None]) * Md_[..., None]).sum(1) / nn_
        gain_ = np.where(vp_ > 16, np.clip(cv9_ / np.maximum(vp_, 1e-3), 0.0, 2.0), 1.0)
        bias_ = md_ - gain_ * mp_
        few_ = n_[:, 0] < 8                                                                                                                  # rows hidden by sprites: neighbours
        if few_.any() and (~few_).any():
            okr_ = np.flatnonzero(~few_); nr_ = okr_[np.abs(okr_[None, :] - np.flatnonzero(few_)[:, None]).argmin(1)]; gain_[few_] = gain_[nr_]; bias_[few_] = bias_[nr_]
        k9_ = np.ones(7, np.float32) / 7.0                                                                                                     # smooth over 7 rows
        gain_ = np.stack([np.convolve(np.pad(gain_[:, c], 3, mode='edge'), k9_, 'valid') for c in range(3)], 1); bias_ = np.stack([np.convolve(np.pad(bias_[:, c], 3, mode='edge'), k9_, 'valid') for c in range(3)], 1)
        ed_ = np.flatnonzero(rows_ == 0)                                      # m316 (Sweet Mountain boss: a thin line in the sides): where the picture wraps, the smoothing mixed
        if len(ed_) and not few_.all():                                        #  the rows of its two ends: those rows keep their own mean
            r9_ = np.arange(max(0, int(ed_[0]) - 4), min(192, int(ed_[0]) + 4)); r9_ = r9_[~few_[r9_]]; bias_[r9_] += md_[r9_] - (gain_[r9_] * mp_[r9_] + bias_[r9_])
        ident_ = bool(np.abs(gain_ - 1).max() < 0.02 and np.abs(bias_).max() < 1.5)
        out_ = np.array(und)
        for a0_, a1_ in ((0, MG_), (MG_ + 256, AW_)):
            c0_ = (a0_ - MG_ + dx_) % W_
            src_ = TR_[:, c0_:c0_ + (a1_ - a0_)]
            if not ident_:
                f9_ = src_.astype(np.float32); f9_ *= gain_[:, None, :]; f9_ += bias_[:, None, :]; src_ = _cv.convertScaleAbs(f9_)
            np.copyto(out_[:, a0_:a1_], src_, where=(mk[:, a0_:a1_] != 0)[..., None])
        return out_
    def _skip_panel(self, img):
        """m296 (user: Rush 1 cut-scenes whose other screen says 'PRESS START TO SKIP' - show only the cut-scene's screen): the panel is the
        game's fixed picture (Sonic Rush plate, yellow 'PRESS START TO SKIP.' bar at rows 124-138, columns 67-188, black elsewhere); the
        text blinks, the bar stays; it fades with the scene. -> index of the cut-scene's screen (0 top, 1 bottom) or None. Held 20 frames
        past the last sighting (fades, scene cuts); SR_R1_SOLO_OFF=1: both screens as before."""
        hit_ = None
        for s_ in (0, 1):                                                      # m303: the other idle panels (user): Rush 1's grey Sonic / Blaze plate (spinning
            sc_ = img[192 * s_:192 * (s_ + 1):2, ::2].astype(np.int16)         #  icons, black elsewhere) and Rush Adventure's brown bird-emblem screen
            if GAME == 'ASC' and not os.environ.get('SR_SOLO_PLATE_OFF'):
                o_ = np.concatenate([sc_[:23].reshape(-1, 3), sc_[63:].reshape(-1, 3)])
                bd_ = sc_[25:60, 20:108]; mx_ = bd_.max(2); mn_ = bd_.min(2)
                if (o_.max(1) <= 24).mean() >= 0.97 and int(((mx_ - mn_ < 20) & (mx_ >= 50)).sum()) >= 300 and int((mx_ - mn_ > 48).sum()) < 12:
                    hit_ = 1 - s_; break
            if GAME == 'A3Y' and not os.environ.get('SR_SOLO_BIRD_OFF'):
                r9_, g9_, b9_ = sc_[..., 0], sc_[..., 1], sc_[..., 2]          # (uniform dark brown ~ 82,41,33 with slightly lighter rings; also while fading)
                br_ = (r9_ > g9_ + 12) & (g9_ >= b9_ - 2) & (r9_ - b9_ < 2 * (r9_ - g9_) + 30) & (r9_ <= 140)
                if br_.mean() >= 0.97 and int(r9_.std()) <= 14 and int(r9_.max()) >= 24: hit_ = 1 - s_; break
            b_ = img[192 * s_ + 120:192 * s_ + 142, 60:196].astype(np.int16)
            yb_ = ((b_[..., 0] >= 24) & (b_[..., 0] > b_[..., 2] * 2 + 12) & (b_[..., 1] * 3 > b_[..., 0])).sum()
            if yb_ < 600: continue
            o_ = np.concatenate([img[192 * s_:192 * s_ + 48:2, ::2].reshape(-1, 3), img[192 * s_ + 150:192 * s_ + 192:2, ::2].reshape(-1, 3)])
            if (o_.max(1) <= 16).mean() < 0.97: continue
            hit_ = 1 - s_; break
        if hit_ is not None: self._solo_h = (hit_, 20)
        else:
            sh_ = getattr(self, '_solo_h', None)
            if sh_ is not None and sh_[1] > 0 and self.last[1] == 'other': self._solo_h = (sh_[0], sh_[1] - 1); hit_ = sh_[0]
            else: self._solo_h = None
        return hit_
    def _persist(self, r_):
        """m251: LCD persistence for the two-screen pictures (menus / cut-scenes, 1x DS pair). When the picture alternates between a dim and a
        bright frame for 4+ frames in a row (frame t like t-2, unlike t-1), the dim frame is replaced by the last bright one (1x and the
        full-resolution frame together), as the DS's screens show it. Stage views are never touched."""
        img_ = r_[0] if isinstance(r_, tuple) else r_
        if not (isinstance(img_, np.ndarray) and img_.shape == (384, 256, 3)): self._pst = None; return r_
        b_ = float(img_[::4, ::4].mean()); ps_ = getattr(self, '_pst', None)
        if ps_ is None: ps_ = self._pst = {'b': [], 'z': [], 'bright': None}
        ps_['b'].append(b_); del ps_['b'][:-3]
        z_ = False                                                             # a zig-zag: the brightness turned direction this frame, by a real step
        if len(ps_['b']) == 3:
            b0_, b1_, b2_ = ps_['b']; hi_ = max(b0_, b1_, b2_)
            z_ = hi_ > 0.5 and (b2_ - b1_) * (b1_ - b0_) < 0 and abs(b2_ - b1_) > 0.15 * hi_ and abs(b1_ - b0_) > 0.15 * hi_
        ps_['z'].append(z_); del ps_['z'][:-6]
        act_ = sum(ps_['z']) >= 2                                              # 2+ turns in the last 6 frames: the picture alternates
        held_ = False; pv_ = ps_['bright']
        if act_ and pv_ is not None and b_ < 0.9 * pv_[3]:                      # the dim one of the pair: show the last bright frame again (one frame only)
            r_, self.hires, self._hires_src, _ = pv_; held_ = True; ps_['bright'] = None
        else: ps_['bright'] = (r_, getattr(self, 'hires', None), getattr(self, '_hires_src', None), b_)
        if os.environ.get('SR_PERSIST_SAVE') and isinstance(getattr(self, 'hires', None), np.ndarray) and getattr(self, '_hires_src', None) is (r_[0] if isinstance(r_, tuple) else r_):   # debug (m251): the full-resolution frame as presented
            from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(N3MOD_.to_rgb(self.hires) if self.hires.shape[-1] == 4 else self.hires[..., :3])).save(os.path.join(os.environ['SR_PERSIST_SAVE'], 'p%05d.png' % getattr(self, 'cur_f', -1)))
        if os.environ.get('SR_FLICKERLOG'): print('PERSIST', getattr(self, 'cur_f', -1), round(b_, 2), sum(ps_['z']), held_, file=sys.stderr)
        return r_
    def _compose(self, passes):
        if NATIVE3D and 0 in passes and 'w3d' in passes[0]:                 # Addendum 137: recent lists (display capture shows older ones)
            self._w3h = ([passes[0]['w3d']] + getattr(self, '_w3h', []))[:2]
        if os.environ.get('SR_LINEDBG') and 0 in passes and passes[0].get('lines') is not None:
            L_ = passes[0]['lines']; print('LINES', passes[0]['hdr'][1], ' '.join('e%d y%d bc%x ev%x y%x mb%x dc%x' % (e_, y_, L_[e_, y_, 8], L_[e_, y_, 9], L_[e_, y_, 10], L_[e_, y_, 11], L_[e_, y_, 13]) for e_ in (0, 1) for y_ in (8, 60, 96, 140, 184)), file=sys.stderr)
        if os.environ.get('SR_INTROLOG') and 0 in passes and 'rgb' in passes[0]:
            r_ = passes[0]; L_ = r_.get('lines'); hh_ = r_['hdr']
            wf_ = [float(((r_['rgb'][e_] >= 248).all(2)).mean()) for e_ in (0, 1)]
            print('INTRO', hh_[1], 'white', [round(x, 2) for x in wf_], 'dc', hex(hh_[6] & 0xffffffff), hex(hh_[7] & 0xffffffff), 'pow15', (hh_[5] >> 15) & 1, 'bri', hh_[24] & 0xffff, hh_[25] & 0xffff,
                  'bld', [[int(L_[e_, y_, 8]), int(L_[e_, y_, 9]), int(L_[e_, y_, 10]), int(L_[e_, y_, 11])] for e_ in (0, 1) for y_ in (96,)] if L_ is not None else None, file=sys.stderr)
        self.layout = 'tall'; W, H, ox = self.W, self.H, self.ox; r0 = passes[0]; h = r0['hdr']; self._twoscr = False
        if 'rgb' in r0:                                                       # Addendum 117: in stage views the full worker skips its BG picture (hdr[30] bit 1);
            if int(h[30]) & 2: r0['rgb'] = self._rgb_ok if getattr(self, '_rgb_ok', None) is not None else np.zeros_like(r0['rgb'])   # a frame that still needs it
            else: self._rgb_ok = r0['rgb']                                    # (scene change) shows the last real DS picture
        self._mb = None
        self._mbe = None; self._fade_vy = None
        if GAME in ('ASC', 'A3Y', 'BXS') and r0.get('lines') is not None and not os.environ.get('SR_NO_MBFADE'):   # Addendum 111: act-intro white fades are MASTER_BRIGHT per engine (hdr[24]/[25] stay 0):
            v_ = [int(r0['lines'][e_, 96, 11]) for e_ in (0, 1)]                                      # the wide canvas takes the strongest engine's fade, so the white covers the whole 16:9 frame
            md_ = [((x_ >> 14) & 3, min(x_ & 31, 16)) for x_ in v_]
            br_ = [f_ for m_, f_ in md_ if m_ == 1 and f_ > 0]; dk_ = [f_ for m_, f_ in md_ if m_ == 2 and f_ > 0]
            self._mb = (1, max(br_)) if br_ else ((2, max(dk_)) if dk_ else None)
            if GAME != 'ASC' and self._mb is not None and md_[0] != md_[1]: self._mbe = md_   # Addendum 120: Rush Adventure / Colors: the screens can differ (one screen dimmed): per view row in stages
        if GAME == 'ASC' and not os.environ.get('SR_R1_OLDINTRO'):          # Addendum 121 (user): the act-intro card fades from white into the stage by itself (its white
            self._r1post = max(0, getattr(self, '_r1post', 0) - 1)           # quad's opacity); the MASTER_BRIGHT fade-to-white during / after the card is not drawn
            if (self._r1post or getattr(self, '_r1intro', 0)) and self._mb is not None and self._mb[0] == 1: self._mb = None   # (the card's fade-to-white + hold + fade-out: the card's own white quad carries the fade)
        self.fill = (255 * self._mb[1] // 16,) * 3 if self._mb is not None and self._mb[0] == 1 else (0, 0, 0)   # window margins follow a white fade too
        if self.rom.d[12:15] not in (b'ASC', b'A3Y', b'BXS'):                       # Addendum 66/67: games not ported yet: plain DS screens
            self.last = ('', 'other')
            if 'rgb' in r0: return np.ascontiguousarray(np.concatenate([r0['rgb'][0], r0['rgb'][1]], 0)), False
            return np.zeros((384, 256, 3), np.uint8), False
        name = bytes(struct.pack('<2i', h[16], h[17])).split(b'.')[0].rstrip(b'\x00').decode('ascii', 'ignore'); raw_name = name
        if GAME == 'A3Y' and 'boss' in raw_name and (getattr(self, 'cheats', 0) & 128 or os.environ.get('SR_SRA_BOSSWIDE')): _sky_prefetch(self.rom, raw_name.split('.')[0])   # m225
        etop_ = 0 if h[5] & 0x8000 else 1                                   # which engine is on the physical top screen (the game swaps them mid-stage)
        self.cams.append((h[2] / 256.0, (h[3] if etop_ == 0 else h[4]) / 256.0))   # record 1 belongs to engine A, record 2 to engine B: top-screen camera = the one on top
        boss = ((h[6] & 7) == 0 or GAME in SRA_LIKE) and (h[6] & 0x108) == 0x108 and (h[6] & 0x1000) != 0 and (((h[18] >> 8) & 255) == 2 and GAME not in SRA_LIKE or raw_name[:1] == 'z' and raw_name[-1:] == '3' and GAME not in SRA_LIKE or GAME in SRA_LIKE and 'boss' in (raw_name or ''))   # (SRA z33 is a normal stage)   # Addendum 83: SRA boss arenas (tag zNboss)          # mode 0, BG0 = 3D, OBJ on (boss arenas)
        if boss and GAME == 'A3Y' and not _sra_boss_ok(h): boss = False
        if boss and GAME == 'ASC' and not os.environ.get('SR_R1_BOSSTAG_OLD') and ((int(h[18]) & 0xFFFF) != 0x208 or os.environ.get('SR_R1_FINALPL')):   # m244 (user: the Extra Zone final boss drawn as two DS screens): the final boss (tag 0x208) never sets the camera target, so it is exempt (SR_R1_FINALPL=1: the m242 rule for it too)
            # m242 (route scan: the character select before a story act tested as
            n_ = 0 if (int(h[30]) & 128) else getattr(self, '_r1_nopl', 0) + 1   #  a boss arena - stale zone / act tag, 3D on: only the 3D model and
            if int(h[1]) != getattr(self, '_r1_nopl_f', -1): self._r1_nopl = n_; self._r1_nopl_f = int(h[1])   #  the banner on black): a boss needs a player
            if self._r1_nopl >= 30: boss = False                                #  (camera target) within the last 30 frames   # m224: stale boss tag in the menus (no player for 45 frames): the DS screens
        if re.fullmatch(STAGE_RE, name or '') is None and ((h[6] & 7) == 5 and (h[2] | h[3]) != 0 or boss) and GAME not in SRA_LIKE:
            za = h[18]; idx = (za & 255) * 3 + ((za >> 8) & 255); name = 'z%d%d' % (idx // 3 + 1, idx % 3 + 1)       # tag moves on boss stages: use selected zone/act
        in_stage = ((h[6] & 7) == 5 and (GAME != 'ASC' or (h[7] & 7) == 5 or os.environ.get('SR_OLD_MAPTEST')) or boss) and re.fullmatch(STAGE_RE, name or '') is not None   # Addendum 118: Rush 1 stages have both engines in mode 5; the world map (engine B text mode) is not a stage
        _RESNOW[0] = bool(in_stage and not boss and _results_scene(h))
        if in_stage or boss: _COLSTG[0] = time.monotonic()
        if _RESNOW[0]: in_stage = False   # m194: act-clear results: the two DS screens as they are
        if not os.environ.get('SR_VIEW_NOHOLD'):                              # Addendum 124: 1-3 frames of a stage that do not test as 'stage' (display mode bits) while the workers
            ch_ = getattr(self, '_cs_hold', (None, 0))                         # still run the view: keep compositing the stage (prepare() keeps the view the same way)
            if in_stage and not boss: self._cs_hold = (name, 0)
            elif not boss and h[19] and ch_[0] == name and ch_[1] < 3: in_stage = True; self._cs_hold = (name, ch_[1] + 1)
            else: self._cs_hold = (None, 0)
        if os.environ.get('SR_SCENELOG') and getattr(self, '_sl', None) != (raw_name, h[6] & 0x1F0F, h[7] & 0x1F0F):
            self._sl = (raw_name, h[6] & 0x1F0F, h[7] & 0x1F0F); print('scene', repr(raw_name), 'dispA %x dispB %x' % (h[6], h[7]), 'za %x' % h[18], flush=True)
        # special stage (Addendum 39): 3D display entered straight from a stage (not via a menu); stays on while the 3D display lasts
        d3disp = (h[6] & 7) == 0 and (h[6] & 0x108) == 0x108 and not boss
        prev_ = getattr(self, 'special', False)
        self.special = (prev_ or getattr(self, '_was_stage', False)) and d3disp and not in_stage
        if (h[6] & 0x108) != 0x108 and (h[6] | h[7]) != 0: self.special = False     # 3D off (results, menus): leave special mode
        self._was_stage = in_stage or (self._was_stage if getattr(self, '_was_stage', False) and not d3disp and (h[6] & 7) != 0 else False) if False else (in_stage or (getattr(self, '_was_stage', False) and (h[6] | h[7]) == 0))
        self.last = (name, 'boss' if boss else ('stage' if in_stage else 'other'))
        if os.environ.get('SR_CLSLOG') and getattr(self, '_cl', 0) % 200 == 0: print('CLS', repr(name), hex(h[6] & 0xffffffff), in_stage, boss, 'rgb' in r0, len(self.cams), file=sys.stderr)
        self._cl = getattr(self, '_cl', 0) + 1
        if os.environ.get('SR_BOSSDBG'): print('BOSSDBG', boss, in_stage, 'rgb' in r0, self.W, self.H, file=sys.stderr)
        if boss and GAME == 'BXS' and 'rgb' in r0 and os.environ.get('SR_COL_BOSSWIDE'):   # m308: the old multi-worker 16:9 arenas only as a test switch now (F2 'Widescreen bosses' widens the art screens instead)   # Addendum 108: Colors boss arenas in 16:9: each worker's DS screens
            W_, ox_ = self.W, self.ox; cv_ = np.zeros((384, W_, 3), np.uint8)                   # (BG / OBJ / 3D all shifted by D in the worker) side by side at ox + D,
            if os.environ.get('SR_SYNCLOG') and len(passes) > 1:                                # Addendum 112: desync check in the arenas too
                pp_ = {(int(r['hdr'][20]), int(r['hdr'][21])) for r in passes.values()}; self._sync = getattr(self, '_sync', [0, 0]); self._sync[0] += 1; self._sync[1] += len(pp_) > 1
            et_ = 0 if r0['hdr'][5] & 0x8000 else 1; so_ = [et_, 1 - et_]                       # screens in physical order (the game swaps the engines)
            pt_ = getattr(self, '_cbtop', None); pt_ = pt_[1] if pt_ is not None and getattr(self, '_cl', 0) - pt_[0] <= 3 else None
            if pt_ is not None and not os.environ.get('SR_CB_POWORDER'):                        # Addendum 112: the arenas alternate the 3D screen every frame and the POWCNT
                sm_ = [passes[0]['rgb'][k_][::4, ::4].astype(np.int16) for k_ in (0, 1)]        # read does not always follow it (the final boss flipped the halves at 30 Hz):
                dd_ = [int(np.abs(sm_[k_] - pt_).sum()) for k_ in (0, 1)]                       # keep the screen that continues the previous top screen on top
                et_ = 0 if dd_[0] <= dd_[1] else 1; so_ = [et_, 1 - et_]
            self._cbtop = (getattr(self, '_cl', 0), passes[0]['rgb'][et_][::4, ::4].astype(np.int16))
            c_ = passes[0]['rgb'][so_]; fc_ = getattr(self, 'cur_f', 0)
            if os.environ.get('SR_CBPH') and self._cl % 50 == 0: print('CBPH', self._cl, [(D, int(passes[D]['hdr'][1]), int(passes[D]['hdr'][5]) >> 15 & 1, hex(int(passes[D]['hdr'][6]) & 0xffffffff)) for D in sorted(passes)], file=sys.stderr)
            hfl_ = [nd.binary_dilation((self.dense(passes[0], so_[e_], 'obj') & 0x40000000) != 0, iterations=2) for e_ in (0, 1)]   # HUD-flagged sprite pixels per screen
            hsc_ = [True, True] if not os.environ.get('SR_CB_HUDONE') else [bool(hfl_[e_].any()) for e_ in (0, 1)]   # HUD bands on both screens (the arenas swap them)
            if fc_ % 4 == 0 or getattr(self, '_cbg', None) is None:                           # backdrop source: median of the last 15 centre screens (every 4th frame:
                smp_ = c_.astype(np.float32).copy()                                             # the boss / enemies move out of it), HUD areas of the bottom screen
                for e_ in (0, 1):
                    if hsc_[e_]: smp_[e_][:24] = np.nan; smp_[e_][168:] = np.nan; smp_[e_][:, :40] = np.nan   # (top bar, gauge, lives / boss bar) left out
                self._cbs = (getattr(self, '_cbs', []) + [smp_])[-15:]
                if fc_ % 20 == 0 or getattr(self, '_cbg', None) is None:
                    with np.errstate(all='ignore'): m_ = np.nanmedian(np.stack(self._cbs), axis=0)
                    for e_ in (0, 1):                                                           # HUD holes: nearest clean pixel in the row
                        bad_ = np.isnan(m_[e_][..., 0])
                        if bad_.any():
                            idx_ = np.where(~bad_, np.arange(256)[None, :], 0); np.maximum.accumulate(idx_, axis=1, out=idx_)
                            m_[e_] = np.take_along_axis(m_[e_], idx_[..., None], axis=1)
                            bad2_ = np.isnan(m_[e_][..., 0])
                            if bad2_.any():
                                idx2_ = np.where(~bad2_, np.arange(256)[None, :], 255); idx2_ = np.minimum.accumulate(idx2_[:, ::-1], axis=1)[:, ::-1]
                                m_[e_] = np.take_along_axis(m_[e_], idx2_[..., None], axis=1)
                    for e_ in (0, 1):                                                           # rows masked end to end (HUD bar): the nearest clean row
                        rb_ = np.isnan(m_[e_][..., 0]).all(1); ok_ = np.flatnonzero(~rb_)
                        if rb_.any() and len(ok_): m_[e_][rb_] = m_[e_][ok_[np.abs(ok_[None, :] - np.flatnonzero(rb_)[:, None]).argmin(1)]]
                    self._cbg = np.nan_to_num(m_).astype(np.uint8)
            cbg_ = c_.copy(); hm2_ = np.zeros((192, 256), bool); hm2_[:24] = True; hm2_[168:] = True; hm2_[:, :40] = True   # mirror source: the latest centre
            if not os.environ.get('SR_CB_LATEST'):                                              # Addendum 112: pixels where the latest centre screen differs from the
                for e_ in (0, 1):                                                               # 15-frame median are moving things (boss arms, rockets, Eggman, Sonic):
                    dv_ = np.abs(cbg_[e_].astype(np.int16) - self._cbg[e_].astype(np.int16)).sum(2) > 72   # take the median there, so they are not mirrored
                    dv_ = nd.binary_dilation(dv_, iterations=2); cbg_[e_][dv_] = self._cbg[e_][dv_]
            for e_ in (0, 1):                                                                       # screens (sharp scrolling skies); the HUD areas from the median
                if hsc_[e_]: cbg_[e_][hm2_] = self._cbg[e_][hm2_]
                hf_ = hfl_[e_]                                                                      # and every HUD-flagged sprite pixel (some arenas move the HUD)
                if hf_.any(): cbg_[e_][hf_] = self._cbg[e_][hf_]
            if not os.environ.get('SR_CB_LATEST'):
                for e_ in (0, 1):
                    for c0_ in ((40 if e_ == 1 else 0), 192):                                   # objects that stay put (the boss) are in the median too: per row of each
                        bd_ = cbg_[e_][:, c0_:c0_ + 64].astype(np.int16); md_ = np.median(bd_, axis=1)   # mirrored 64-px band, pixels far from the row's median colour
                        dd_ = np.abs(bd_ - md_[:, None, :]).sum(2); th_ = np.maximum(60, 2 * np.percentile(dd_, 50, axis=1))[:, None]   # (outliers, not the row's
                        lu_ = bd_.sum(2); ol_ = (dd_ > th_) | (lu_ < 0.6 * md_.sum(1)[:, None])   # clouds / sky texture) take the row median; so do pixels much darker
                        if ol_.any(): bd_[ol_] = np.broadcast_to(md_[:, None, :], bd_.shape)[ol_]; cbg_[e_][:, c0_:c0_ + 64] = bd_.astype(np.uint8)
            if os.environ.get('SR_CBDUMP') and self._cl % 100 == 0:
                from PIL import Image; Image.fromarray(np.concatenate([cbg_[0], cbg_[1]], 0)).save(os.environ['SR_CBDUMP'] + '_bg_%d.png' % self._cl)
            for D_ in sorted(passes, key=lambda d: -abs(d)):                                   # both screens stacked (192 + 192 rows): the centre worker last (on top)
                rg_ = passes[D_].get('rgb')
                if rg_ is None: continue
                rg_ = rg_[so_]
                if D_ != 0 and not os.environ.get('SR_CB_NOHOLD'):                              # Addendum 112: a side worker shows its captured screen black every other
                    hc_ = self.__dict__.setdefault('_cbhold', {}); rg_ = rg_.copy()               # frame (the arenas alternate the 3D screen): hold its last drawn image
                    for e_ in (0, 1):
                        bk_ = float((rg_[e_][::4, ::4].astype(np.int32).sum(2) < 10).mean())
                        old_ = hc_.get((D_, e_))
                        if bk_ > 0.9 and old_ is not None and getattr(self, '_cl', 0) - old_[0] <= 3: rg_[e_] = old_[1]
                        elif bk_ <= 0.9: hc_[(D_, e_)] = (getattr(self, '_cl', 0), rg_[e_].copy())
                x0_ = ox_ + D_; a_, b_ = max(0, x0_), min(W_, x0_ + 256)
                if b_ <= a_: continue
                for e_ in (0, 1):
                    sc_ = rg_[e_][:, a_ - x0_:b_ - x0_]
                    if D_ != 0 and not os.environ.get('SR_CB_NOFILL'):                         # the 3D backdrops (star field, night sky) are screen-wide quads: past the DS
                        full_ = rg_[e_].reshape(-1, 3).astype(np.int32); pk_ = (full_[:, 0] << 16) | (full_[:, 1] << 8) | full_[:, 2]   # screen the worker shows the clear
                        vals_, cnt_ = np.unique(pk_, return_counts=True); sci_ = sc_.astype(np.int32); emp_ = np.zeros(sc_.shape[:2], bool); spc_ = np.zeros(sc_.shape[:2], bool)   # plane / fog colour(s): up to
                        for k_ in np.argsort(-cnt_)[:5]:                                                                                          # 3 dominant grey / black colours
                            mv_ = int(vals_[k_]); mr_, mg_, mb_ = mv_ >> 16, (mv_ >> 8) & 255, mv_ & 255                                    # (>= 5 % of the screen each)
                            if cnt_[k_] < 0.05 * len(pk_) or (max(mr_, mg_, mb_) - min(mr_, mg_, mb_) >= 12 and cnt_[k_] < 0.20 * len(pk_)): continue   # any colour at >= 20 % (cyan clear plane)
                            m1_ = (np.abs(sci_[..., 0] - mr_) <= 12) & (np.abs(sci_[..., 1] - mg_) <= 12) & (np.abs(sci_[..., 2] - mb_) <= 12) & ((sci_.max(2) - sci_.min(2) < 12) | (max(mr_, mg_, mb_) - min(mr_, mg_, mb_) >= 12))
                            if max(mr_, mg_, mb_) < 24: spc_ = spc_ | m1_          # black = space: a fixed sparse star pattern, never mirrored copies
                            else: emp_ |= m1_
                            if mr_ > 200: emp_ |= (sci_.min(2) > 200) & ((sci_.max(2) - sci_.min(2)) < 12)   # white fog: the fogged horizon / far hills (greys > 200)
                        if spc_.any():                                                                   # black only means space where the centre row is mostly dark
                            cc_ = c_[e_].astype(np.int32); dk_ = cc_.sum(2) < 200; lt_ = dk_.mean(1) < 0.5   # (else a bright sky: mirrored like the other colours)
                            emp_ |= spc_ & lt_[:, None]; spc_ = spc_ & ~lt_[:, None]
                        if spc_.any():
                            yy_, xx_ = np.mgrid[0:192, a_:b_]; hsh_ = (xx_ * 73856093 ^ (yy_ + 192 * e_) * 19349663) & 0xFFFF
                            cc_ = c_[e_].astype(np.int32); dk_ = cc_.sum(2) < 200                                           # base: the centre row's dark-sky colour
                            with np.errstate(all='ignore'): base_ = np.nanmedian(np.where(dk_[..., None], cc_, np.nan), axis=1)  # (navy star fields), black if none
                            base_ = np.nan_to_num(base_).astype(np.uint8); sc_ = sc_.copy(); sc_[spc_] = np.broadcast_to(base_[:, None, :], sc_.shape)[spc_]
                            st_ = spc_ & (hsh_ % 97 == 0); sc_[st_] = np.minimum(255, 120 + (hsh_[st_] >> 9) % 136)[:, None]
                        if True:
                            if emp_.any():                                                       # filled with the centre screen's row colour (median of a 64-px band
                                xs_ = np.arange(a_, b_); dl_ = (ox_ - xs_).clip(1, None) - 1; dr_ = (xs_ - (ox_ + 255)).clip(1, None) - 1   # mirrored back and forth inside the
                                pp_ = lambda k_: np.where(k_ % 128 < 64, k_ % 128, 127 - k_ % 128)                                       # centre screen's outer 64-px band
                                l0_ = 40 if e_ == 1 else 0                                                                                 # (left band past the HUD gauge)
                                col_ = np.where(xs_ < ox_, l0_ + pp_(dl_), 255 - pp_(dr_)).clip(0, 255)
                                fill_ = cbg_[e_][:, col_]
                                sc_ = np.where(emp_[..., None], fill_.astype(np.uint8), sc_)
                    cv_[192 * e_:192 * (e_ + 1), a_:b_] = sc_
            if os.environ.get('SR_CBDUMP') and getattr(self, '_cl', 0) % 100 == 0:
                from PIL import Image; Image.fromarray(np.concatenate([np.concatenate([passes[d]['rgb'][0], passes[d]['rgb'][1]], 0) for d in sorted(passes) if 'rgb' in passes[d]], 1)).save(os.environ['SR_CBDUMP'] + '_%d.png' % self._cl)
            self.hires = None; self._hires_src = None
            if NATIVE_USE and NATIVE_SCALE > 1 and getattr(self, '_w3h', None) and not os.environ.get('SR_NATIVE_NOSCREEN'):   # Addendum 137: Colors 16:9 arenas at full resolution
                hs_ = [screen_hires(cv_[192 * e_:192 * (e_ + 1)], self._w3h, W_, 192, ox_, NATIVE_SCALE, 'cbw%d' % e_) for e_ in (0, 1)]
                if any(h_ is not None for h_ in hs_):
                    self.hires = _join_screens(hs_, [cv_[192 * e_:192 * (e_ + 1)] for e_ in (0, 1)], NATIVE_SCALE); self._hires_src = cv_
                    if os.environ.get('SR_HIRES_SAVE') and isinstance(self.hires, np.ndarray) and getattr(self, 'cur_f', -1) % int(os.environ.get('SR_HIRES_EVERY', '10')) == 0: from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(N3MOD_.to_rgb(self.hires) if self.hires.shape[-1] == 4 else self.hires[..., :3])).save(os.path.join(os.environ['SR_HIRES_SAVE'], 't%05d.png' % getattr(self, 'cur_f', -1)))   # debug (m194)
            self.last = (name, 'boss'); return cv_, True
        xb_ = GAME == 'A3Y' and ((int(r0['hdr'][30]) >> 8) & 0xFF) == 17 and not os.environ.get('SR_SRA_EXWIDE')   # m296 (user: the Rush Adventure final boss flickers between the screens with 'Widescreen bosses (beta)'; it stays two screens): the Extra boss (scene 17) always uses the two DS screens
        if boss and GAME in SRA_LIKE and 'rgb' in r0 and (xb_ or GAME == 'BXS' and not os.environ.get('SR_COL_BOSSWIDE') or GAME != 'BXS' and not (os.environ.get('SR_SRA_BOSSWIDE') or (getattr(self, 'cheats', 0) & 128))):   # Addendum 117: Rush Adventure too (F2 'Widescreen bosses (beta)', off by default)   # Addendum 96: Colors boss arenas (3D on both screens by alternate-frame display
            if os.environ.get('SR_SYNCLOG') and len(passes) > 1:                    # Addendum 117: desync check in the two-screen boss view too
                pp_ = {(int(r['hdr'][20]), int(r['hdr'][21])) for r in passes.values()}; self._sync = getattr(self, '_sync', [0, 0]); self._sync[0] += 1; self._sync[1] += len(pp_) > 1
                if len(pp_) > 1 and self._sync[1] <= 3: print('DESYNC twoscreen', self._sync[0], sorted(pp_), file=sys.stderr)
            self.last = (name, 'other'); self._twoscr = True; out2_ = np.ascontiguousarray(np.concatenate([r0['rgb'][0], r0['rgb'][1]], 0))
            if GAME == 'BXS' and not os.environ.get('SR_COL_ARTSCR_OFF'):   # m294 / m296: see _held_art
                if int(r0['hdr'][30]) & 0x40000: self._held_art(r0, out2_, 'boss'); self._arena_ds = (getattr(self, '_arena_ds', None) or [])[-5:] + [np.array(r0['rgb'])]; self._arena_sm = (getattr(self, '_arena_sm', None) or [])[-5:] + [[_NPCV.resize(r0['rgb'][k9_], (16, 12), interpolation=3).astype(np.int16) for k9_ in (0, 1)]]   # m310: + thumbnails (pause check)   # m308: + the DS screens of the last arena frame (pause check)
                elif not os.environ.get('SR_WIDEBOSS_PAUSE_OFF') and not getattr(self, '_wperr', False):
                    try:
                        t9_ = time.perf_counter()
                        if os.environ.get('SR_WPPROF'):
                            import cProfile as _cP, pstats as _pS; _pr = _cP.Profile(); _pr.enable(); self._wide_pause(r0, out2_); _pr.disable()
                            if (time.perf_counter() - t9_) > 0.01: _pS.Stats(_pr, stream=sys.stderr).sort_stats('cumtime').print_stats(8)
                        else: self._wide_pause(r0, out2_)
                        if os.environ.get('SR_WPTIME'): print('WPTIME f%d %.2f ms' % (getattr(self, 'cur_f', -1), (time.perf_counter() - t9_) * 1000), file=sys.stderr)
                    except Exception as ex_:                                  # m309 (user: m308 crashed on pause): never fatal - the m307 pause view
                        self._wperr = True; import traceback as _tb; print('wide pause off for this session:', repr(ex_), file=sys.stderr); _d3log('wide pause FAIL ' + _tb.format_exc().replace('\n', ' / ')[-600:])   # m299 (user: a white screen on the results after the boss): the held arena
                                                                                #  pictures only while the arena draws its screens by capture; afterwards (results)
                                                                                #  the frames go the menus' way (8 frames later: see _boss_held)
            else: self._bart = None
            self.hires = None; self._hires_src = None
            bon_ = GAME == 'BXS' and getattr(self, '_bart', None) is not None and any(x_ is not None for x_ in self._bheld)   # m294: the art path draws this arena
            if NATIVE_USE and NATIVE_SCALE > 1 and getattr(self, '_w3h', None) and not os.environ.get('SR_NATIVE_NOSCREEN') and not bon_:   # Addendum 137: two-screen arenas at full resolution
                et2_ = 0 if r0['hdr'][5] & 0x8000 else 1; hs_ = [None, None]
                ly2_ = r0.get('lay') if (GAME == 'BXS' and not (int(r0['hdr'][30]) & 0x40000) and not os.environ.get('SR_TWO_LAY_OFF')) else None   # m311 (user state: the boss results' Sonic / Wisps blocky, jagged outline): the results
                for e_ in (0, 1):                                                         #  after a boss (no capture) took only the matching path, whose mismatched pixels
                    if ly2_ is not None and ly2_[e_] is not None:                         #  (brightened, blended 3D) stay 1x; the worker's exact layers (under-picture + 3D
                        try: hs_[e_] = screen_hires_lay(r0['rgb'][e_], ly2_[e_], self._w3h, NATIVE_SCALE, 'two%d' % e_)   #  mask, as the menus / act results) first
                        except Exception as ex_: print('screen_hires_lay (two)', repr(ex_), file=sys.stderr); hs_[e_] = None
                    if hs_[e_] is None: hs_[e_] = screen_hires(r0['rgb'][e_], self._w3h, 256, 192, 0, NATIVE_SCALE, 'two%d' % e_, keep=self.dense(r0, et2_ if e_ == 0 else 1 - et2_, 'obj') != 0)   # m149: the screen's sprites stay 1x (HUD, boss bar)
                if os.environ.get('SR_HIRESLOG'): print('HIRES2', getattr(self, 'cur_f', -1), et2_, [type(h_).__name__ for h_ in hs_], file=sys.stderr)
                if any(h_ is not None for h_ in hs_):
                    self.hires = _join_screens(hs_, [r0['rgb'][e_] for e_ in (0, 1)], NATIVE_SCALE); self._hires_src = out2_
                    if os.environ.get('SR_HIRES_SAVE') and isinstance(self.hires, np.ndarray) and getattr(self, 'cur_f', -1) % int(os.environ.get('SR_HIRES_EVERY', '10')) == 0: from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(N3MOD_.to_rgb(self.hires) if self.hires.shape[-1] == 4 else self.hires[..., :3])).save(os.path.join(os.environ['SR_HIRES_SAVE'], 't%05d.png' % getattr(self, 'cur_f', -1)))   # debug (m194)
            return out2_, False   # capture, engine A in VRAM display): DS screens for now
        if boss and (in_stage or GAME in SRA_LIKE) and 'rgb' in r0: return self.compose_boss(passes), True
        if GAME == 'ASC' and in_stage and self._mb is not None and self._mb[1] >= 16:   # Addendum 111: fully faded (white / black): solid frame, no compositing work
            self.last = (name, 'stage'); return np.full((H, W, 3), 255 if self._mb[0] == 1 else 0, np.uint8), True
        if GAME == 'ASC' and in_stage and 'rgb' in r0 and (len(self.cams) < 3 or self.assets(name).bg is None or not h[19]):
            u_ = r0['rgb'].reshape(-1, 3)                                     # Addendum 111: stage start before the camera history fills: a uniform DS (white / black intro)
            if (u_.max(0).astype(int) - u_.min(0)).max() <= 8:                 # stays in the wide layout instead of flashing the tall DS screens for a frame
                self.last = (name, 'stage'); return np.ascontiguousarray(np.broadcast_to(u_[0], (H, W, 3))), True
        if os.environ.get('SR_CARDDBG') and GAME in ('BXS', 'ASC') and 'bgpal' in r0:
            print('CARD', getattr(self, 'cur_f', -1), name, in_stage, 'bd', [hex(int(v)) for v in r0['bgpal'][:, 0]], 'hdr', [hex(int(v) & 0xFFFFFFFF) for v in r0['hdr'][:12]], 'rgbmean', r0['rgb'].reshape(2, -1, 3).mean(1).astype(int).tolist() if 'rgb' in r0 else None, file=sys.stderr)
        if GAME == 'BXS' and in_stage and 'rgb' in r0 and not os.environ.get('SR_COL_NOCARD'):   # Addendum 121: Colors act title card ('ARE YOU READY' / 'AREA n ACT n',
            bdb_ = False                                                                          # ~60 frames at every act start / restart): the DS shows a flat blue card; the stage
            if 'bgpal' in r0:                                                                     # view stayed on (stale backdrop + the card's big 3D Sonic). Signal: a BG backdrop
                for v_ in r0['bgpal'][:, 0]:                                                      # colour of saturated blue (0x7C00 on the card, 0 in stages) - it is set through the
                    v_ = int(v_); bdb_ |= ((v_ >> 10) & 31) >= 12 and (v_ & 31) <= 3 and ((v_ >> 5) & 31) <= 3   # fade-in too; or the DS picture itself (when drawn)
            if not bdb_ and not (int(h[30]) & 2):
                q_ = r0['rgb'][:, ::4, ::4].astype(np.int16); mx_ = np.maximum(q_[..., 0], q_[..., 1])
                bdb_ = bool((((q_[..., 2] >= 24) & (q_[..., 2] > 3 * mx_ + 16)).mean((1, 2)) > 0.55).any())
            if bdb_:
                self.last = (name, 'other')
                if int(h[30]) & 2:                                                                # the centre worker skipped its picture this frame (stage view until now):
                    v_ = int(max(r0['bgpal'][:, 0], key=lambda x_: (int(x_) >> 10) & 31)) if 'bgpal' in r0 else 0x7C00   # one frame of the card's flat colour (the DS picture follows next frame)
                    c_ = np.array([(v_ & 31) * 255 // 31, ((v_ >> 5) & 31) * 255 // 31, ((v_ >> 10) & 31) * 255 // 31], np.int32)
                    if self._mb is not None and self._mb[0] == 2: c_ = c_ * (16 - self._mb[1]) // 16
                    elif self._mb is not None: c_ = c_ + (255 - c_) * self._mb[1] // 16
                    return np.ascontiguousarray(np.broadcast_to(c_.astype(np.uint8), (384, 256, 3))), False
                return np.ascontiguousarray(np.concatenate([r0['rgb'][0], r0['rgb'][1]], 0)), False
        if not in_stage or 'rgb' not in r0 or len(self.cams) < 3:
            # menus / cutscenes / transitions: both DS screens stacked as one 256 x 384 tall screen (native size, no pillarbox)
            if 'rgb' in r0: return np.ascontiguousarray(np.concatenate([r0['rgb'][0], r0['rgb'][1]], 0)), False
            return np.zeros((384, 256, 3), np.uint8), False
        A = self.assets(name)
        if A.bg is None and GAME == 'BXS' and 'boss' not in name and 'bgpal' in r0 and not getattr(A, '_bgtried', False): self.col_match_bg(A, r0)
        if A.bg is None:                                                       # no backdrop in the ROM (boss arenas, e.g. during the act -> boss hand-over):
            self.last = (name, 'other'); return np.ascontiguousarray(np.concatenate([r0['rgb'][0], r0['rgb'][1]], 0)), False   # show the DS screens (Addendum 42)
        cx, cy = self.cams[0]                  # camera from 2 frames ago (measured display lag)
        self.camA.append((h[2] / 256.0, h[3] / 256.0)); kv = self.vlag + self.vofs
        vl = self.views[-1 - kv] if len(self.views) > kv else None
        self._nolr = (GAME == 'BXS' and name[:2] == 'zt') or (GAME == 'A3Y' and name == 'z1t')   # (Addendum 118: + the Rush Adventure tutorial)                      # Addendum 117: Colors tutorials: screen-wide flat sprite rows (Tails' dialog) are screen-fixed
        if h[19] and vl is not None: return self.compose_view(passes, A, h, vl, cx, cy), True
        x0, y0 = int(cx) - ox, int(cy)
        prio = {'bg0': h[8] & 3, 'bg1': h[9] & 3, 'bg2': h[10] & 3, 'bg3': h[11] & 3}
        etop = 0 if h[5] & 0x8000 else 1
        hwT, hwB = ((h[12], h[13]), (h[14], h[15])) if etop == 0 else ((h[14], h[15]), (h[12], h[13]))   # each engine scrolls its own backdrop (BG1)
        def bscroll(cx_, cy_, hw):
            px_, py_ = int(cx_ / 14.0), int(cy_ * 48.0 / max(1, A.st.px_h - 192))   # z11-verified formula (exact when it agrees with hardware)
            return (px_, py_) if abs(px_ - hw[0]) <= 2 and abs(py_ - hw[1]) <= 2 else hw          # else keep the hardware value (other stages: constants differ)
        bT = bscroll(cx, cy, hwT); J = 232                                                          # join in the middle of the 80 px inter-screen gap
        if abs(hwB[0] - bT[0]) <= 2 and abs(hwB[1] - (bT[1] + 272)) <= 2 or abs(hwB[1] - (bT[1] + 272)) <= 2 and False:
            bd = A.backdrop(bT[0] - ox, bT[1], W, H)                                                # continuous backdrop (z11): one scroll for both screens
        else:
            bB = bscroll(cx, cy + 272, hwB)                                                          # the bottom engine scrolls its backdrop on its own (z21)
            bd = np.concatenate([A.backdrop(bT[0] - ox, bT[1], W, J), A.backdrop(bB[0] - ox, bB[1] + (J - 272), W, H - J)], 0)
        l8, m8 = A.layer(8, x0, y0, W, H); l7, m7 = A.layer(7, x0, y0, W, H)
        hud, o0 = self.hud_split(passes)
        for D, rec in passes.items():                                     # drop HUD pixels from the world sprite pass data
            pass
        objv = self.place(passes, 'obj'); d3v = self.place(passes, 'd3')
        # remove HUD (top screen, centre pass) from world sprites: pixels at canvas (y, ox+x) in the centre zone
        hy, hx = np.nonzero(hud); objv[hy, ox + hx] = 0
        canvas = np.zeros((H, W, 3), np.int32)
        layers = {'bg1': (bd, np.ones((H, W), bool)), 'bg2': (l7, m7), 'bg3': (l8, m8)}
        for p in (3, 2, 1, 0):
            for key in ('bg3', 'bg2', 'bg1'):                              # equal priority: higher BG number is further back
                if prio[key] == p: rgb, m = layers[key]; canvas[m] = rgb[m]
            if prio['bg0'] == p:                                           # 3D layer (BG0) with 5-bit alpha
                a = (d3v >> 24) & 31; m = a > 0; rgb = rgb_of(d3v)
                af = a[..., None].astype(np.int32)
                canvas = np.where(m[..., None], (af * rgb + (31 - af) * canvas) // 31, canvas)
            om = ((objv >> 31) == 1) & (((objv >> 24) & 3) == p)
            if om.any(): canvas[om] = rgb_of(objv)[om]
        canvas = canvas.astype(np.uint8)
        hv = rgb_of(o0); view = canvas[:192, :256]; view[hud] = hv[hud]                        # HUD at its original x, left-anchored, drawn last
        return self.fade(canvas, h, etop), True

    def plan_view(self, h, A):
        """Single-screen camera: centre on Sonic (world pos in hdr[20:22], 24.8), clamped to the level. Used for the NEXT frame the workers run."""
        W, H = self.W, self.H; pw, ph = A.st.px_w, A.st.px_h
        sx, sy = h[20] / 256.0, h[21] / 256.0
        if not (0 <= sx < pw + 64 and 0 <= sy < ph + 64):
            if not (-1024 <= sx < pw + 4096 and -1024 <= sy < ph + 4096): self.next_view = None; return
            sx = min(max(sx, 0), pw - 1); sy = min(max(sy, 0), ph - 1)   # Addendum 44: player run off the level (act end): keep the view at the edge, not the slow full-frame fallback
        Ww_ = int(round(W * XK))                                               # view width in world px (Colors: squeezed, Addendum 90)
        if not os.environ.get('SR_CAM_NOSPIKE'):                              # Addendum 124 (user video, Altitude Limit: single frames showing another place): the followed
            lp_ = getattr(self, '_tgt', None)                                  # position jumped far for one frame (the game's camera target briefly pointing at another object)
            if lp_ is not None and lp_[2] == A.name and max(abs(sx - lp_[0]), abs(sy - lp_[1])) > 96:   # a jump > 96 px is taken only when the next frame confirms it
                pc_ = getattr(self, '_tgtc', None)
                if pc_ is not None and max(abs(sx - pc_[0]), abs(sy - pc_[1])) <= 48: self._tgtc = None   # confirmed: a real move (teleport / respawn)
                else:
                    self._tgtc = (sx, sy)
                    if os.environ.get('SR_CAMSPIKELOG'): print('CAMSPIKE', getattr(self, 'cur_f', -1), round(lp_[0]), round(lp_[1]), '->', round(sx), round(sy), file=sys.stderr)
                    sx, sy = lp_[0], lp_[1]
            else: self._tgtc = None
            self._tgt = (sx, sy, A.name)
        if not os.environ.get('SR_CAM_RIGID'):                                # Addendum 122 (user videos: the view bounced with every jump / zipline bob): vertical dead zone
            cy_ = getattr(self, '_camy', None)                                 # the view follows the player's Y only once he leaves a band around the view centre
            dzu_, dzd_ = int(os.environ.get('SR_CAM_DZU', '40')), int(os.environ.get('SR_CAM_DZD', '24'))   # (up 40 px: jumps; down 24 px: falls are followed sooner)
            if cy_ is None or abs(sy - cy_) > 160 or getattr(self, '_camname', None) != A.name: cy_ = sy   # new stage / teleport / respawn: snap
            elif sy < cy_ - dzu_: cy_ = sy + dzu_
            elif sy > cy_ + dzd_: cy_ = sy - dzd_
            else:                                                              # inside the band: settle back on the player while he is not moving vertically
                py_ = getattr(self, '_campy', sy)
                if abs(sy - py_) < 0.75: cy_ += max(-2.0, min(2.0, sy - cy_))
            self._camy = cy_; self._campy = sy; self._camname = A.name; sy = cy_
        vx = int(round(sx)) - W // 2 if XK == 1.0 else int(round(sx - (W // 2) * XK)); vy = int(round(sy)) - H // 2   # (Rush/SRA: the old rounding, ties included)
        if os.environ.get('SR_CAM_LOCKGAME'):                                 # m212 (test, off: made it worse) (user video, Rush 1 Leaf Storm: rings / wall flowers vibrating 1 px against the
            gc_ = (int(h[2]) >> 8, int(h[3]) >> 8); pv_ = getattr(self, '_gcv', None)   #  level at speed): sprites are placed by the game's camera (integer steps), the
            if pv_ is not None and pv_[2] == A.name:                           #  level by this view; the view's steps (its own rounding of the player's place)
                st_ = []                                                       #  differed from the camera's by 1 every other frame (8 / 10 vs 9 px). The view now
                for k_, (v_, g_, pg_, pvv_) in enumerate(((vx, gc_[0], pv_[0][0], pv_[1][0]), (vy, gc_[1], pv_[0][1], pv_[1][1]))):   #  moves by the camera's step and only
                    f_ = pvv_ + (g_ - pg_); e_ = v_ - f_                         #  corrects towards its own target in whole steps when the camera stands still or the
                    if abs(g_ - pg_) > 64: f_ = v_                               #  error grows past 4 px (SR_CAM_FREE=1: old). (teleport / respawn: snap)
                    elif e_ and (g_ == pg_ or abs(e_) > 4): f_ += (1 if e_ > 0 else -1) * (1 if abs(e_) <= 4 else abs(e_) - 4)
                    st_.append(f_)
                vx, vy = st_
            self._gcv = (gc_, (vx, vy), A.name)
        vx = (pw - Ww_) // 2 if pw <= Ww_ else max(0, min(vx, pw - Ww_)); vy = (ph - H) // 2 if ph <= H else max(0, min(vy, ph - H))
        if os.environ.get('SR_CAM_LOCKGAME') and getattr(self, '_gcv', None) is not None: self._gcv = (self._gcv[0], (vx, vy), self._gcv[2])
        self.next_view = (vx, vy)
    def _bd_row(self, A, bg, r):
        """m258: picture row (of the backdrop in use) shown for row r of the backdrop file (the joined picture drops its filler rows)."""
        gap_ = getattr(A, 'bgj_gap', None); bh = bg.shape[0]
        if gap_ is not None and bg is getattr(A, 'bgj', None):
            g0, g1, K, bho = gap_; r = r % bho
            r = r if r < g0 else (g0 - 1 if r < g1 else ((g0 - K) + (r - g1) if r < g1 + K else r - (g1 - g0) - K))
        return int(min(max(r % bh, 0), bh - 1))
    def _bd_rows(self, A, bg, r):
        """_bd_row for an array of file rows."""
        gap_ = getattr(A, 'bgj_gap', None); bh = bg.shape[0]; r = np.asarray(r, np.int64)
        if gap_ is not None and bg is getattr(A, 'bgj', None):
            g0, g1, K, bho = gap_; r = r % bho
            r = np.where(r < g0, r, np.where(r < g1, g0 - 1, np.where(r < g1 + K, (g0 - K) + (r - g1), r - (g1 - g0) - K)))
        return np.clip(r % bh, 0, bh - 1)
    def bd_track(self, A, bg, vx):
        """m258b (user: parts of the backdrop scroll at different speeds on the DS; the m258 learned per-row speeds broke scenes). On the DS
        (per-line BG1 X, all Rush 1 stages logged) a backdrop has one scroll F per screen, except Dead Line / Altitude Limit, where one
        screen shows bands: the upper picture at X 0 (fixed), a strip at exactly F / 2 and the lower half (rows >= height / 2, repeating
        every 256 rows) at F. So: F is tracked from the lines that show the lower half (jumps absorbed, as m169), every picture row gets
        a class 0 / 1/2 / 1 by majority over the frames where a DS line showed it next to the lower half (default 1), and a row's
        position is class x F. Active only after in-screen bands were seen in 20 frames of the stage (one-speed stages: m169 unchanged).
        Returns (position per row in DS px, class per row) or None."""
        L_ = getattr(self, '_bd_lines', None)
        col_ = GAME == 'BXS' and A.name in COL_BANDS                            # m259b (user): Colors Sweet Mountain, Planet Wisp, Starlight Carnival 2
        if L_ is None or not ((GAME == 'ASC' and A.name[:2] != 'z2') or col_): return None   # (Rush 1; Water Palace: per-line waves, its own m216 rule)
        bh = bg.shape[0]; st_ = getattr(self, '_bdtk', None)
        if st_ is None or st_['k'] != (A.name, bh):
            st_ = self._bdtk = {'k': (A.name, bh), 'votes': np.zeros((bh, 65)), 'F': None, 'pF': None, 'rate': 0.0, 'vx': vx, 'band': 0,
                                'sx': np.zeros(bh), 'sv': np.zeros(bh), 'px': np.full(bh, -1, np.int64), 'ref': None, 'xf': np.zeros((bh, 65)), 'ff': np.zeros((bh, 65)), 'x1': np.zeros((bh, 65)), 'f1': np.zeros((bh, 65))}
        dv_ = vx - st_['vx']; st_['vx'] = vx; Wp_ = float(bg.shape[1])
        groups_ = []; banded_ = False                                            # (engine, rows, X) per run of >= 8 equal lines
        for e_ in (0, 1):
            X_ = L_[e_, :, 1].astype(np.int64) & 0x1FF; Y_ = L_[e_, :, 5].astype(np.int64)
            ch_ = np.flatnonzero((np.diff(X_) != 0) | (np.diff(Y_) != 0)) + 1; ed_ = np.concatenate([[0], ch_, [192]])
            g_ = [(self._bd_rows(A, bg, Y_[a_:b_] + np.arange(a_, b_)), int(X_[a_])) for a_, b_ in zip(ed_[:-1], ed_[1:]) if b_ - a_ >= 16]
            u_ = sorted({x_ for _, x_ in g_})
            if any(abs(((a_ - c_ + 256) % 512) - 256) >= 8 for i_, a_ in enumerate(u_) for c_ in u_[i_ + 1:]): banded_ = True   # (per-line shimmer / waves: not bands)
            groups_ += g_
        if banded_: st_['band'] += 1
        if col_:                                                                 # Colors: the full-speed rows are the fastest rows (per-row DS X change vs
            npx_ = np.full(bh, -1, np.int64)                                     #  camera, >= 200 px of travel), not the lower half
            for r_, x_ in groups_:
                p_ = st_['px'][r_]; ok_ = p_ >= 0; d_ = (x_ - p_ + 256) % 512 - 256
                ok_ &= (np.abs(d_) <= abs(dv_) + 3) & (abs(dv_) >= 1)
                st_['sx'][r_[ok_]] += d_[ok_] * np.sign(dv_); st_['sv'][r_[ok_]] += abs(dv_); npx_[r_] = x_
            st_['px'] = npx_
            q_ = np.flatnonzero(st_['sv'] >= 200)
            vf_ = (st_['votes'].sum(1) >= 10) & (np.argmax(st_['votes'][:, ::-1], 1) == 0)   # rows voted full speed (ratio 1): the reference once
            if vf_.sum() >= 16: st_['ref'] = vf_; st_['sv'][:] = np.where(vf_, 1e9, 0)        #  known (the camera-delta speeds drift; only a bootstrap)
            elif len(q_) >= 16:
                rt_ = st_['sx'][q_] / st_['sv'][q_]; mx_ = float(np.percentile(rt_, 90))   # (a few noisy rows read faster than any band)
                if mx_ > 0.01: st_['ref'] = np.zeros(bh, bool); st_['ref'][q_[rt_ >= 0.85 * mx_]] = True
            if os.environ.get('SR_BDTREF') and st_['ref'] is not None and getattr(self, 'cur_f', 0) % 100 == 0:
                q2_ = np.flatnonzero(st_['sv'] >= 200); print('BDTREF', getattr(self, 'cur_f', -1), A.name, 'learned', len(q2_), 'ref', int(st_['ref'].sum()), 'rates', [(int(r), round(float(st_['sx'][r] / st_['sv'][r]), 3)) for r in q2_[::24]], file=sys.stderr)
            if st_['ref'] is None: return None
            full_ = [x_ for r_, x_ in groups_ if (st_['sv'][r_] >= 200).sum() >= 4 and np.mean(st_['ref'][r_][st_['sv'][r_] >= 200]) > 0.5]   # (judged on learned rows)
        else: full_ = [x_ for r_, x_ in groups_ if np.mean(r_ >= bh // 2) > 0.5]
        if full_:
            xf_ = int(np.median(full_))                                          # m259b: F IS the DS value every frame (9-bit register unwrapped by
            if st_['F'] is not None and not (st_['pF'] is None and abs(dv_) > 200) and abs(dv_) <= 200:   #  continuity), no absorbed jumps (they drifted 7 px
                Fn_ = xf_ + Wp_ * round((st_['F'] - xf_) / Wp_)                      #  when the view's x moved unlike the DS camera); the picture repeats every Wp_
            else:                                                                   # stage start / respawn: the wrap count that fits the slower bands best
                vt0_ = st_['votes'].sum(1) > 0; best_ = (1e9, float(xf_))
                if vt0_.any():
                    c0_ = (64 - np.argmax(st_['votes'][:, ::-1], 1)) / 64.0
                    for m_ in range(8):
                        Fc_ = xf_ + Wp_ * m_; e_ = 0.0
                        for r_, x_ in groups_:
                            v_ = vt0_[r_]
                            if v_.any(): e_ += float(np.mean(np.abs(((c0_[r_[v_]] * Fc_ - x_ + Wp_ / 2) % Wp_) - Wp_ / 2)))
                        if e_ < best_[0] - 1e-6: best_ = (e_, Fc_)
                Fn_ = best_[1]
            if st_['F'] is not None and abs(dv_) >= 1 and abs(Fn_ - st_['F']) <= abs(dv_) + 3: st_['rate'] = 0.9 * st_['rate'] + 0.1 * (Fn_ - st_['F']) / dv_
            st_['F'] = Fn_; st_['pF'] = xf_
            Fu_ = st_['F']                                                     # votes: ratio of each run's X to the unwrapped full scroll (24 .. 500 px:
            if 24 <= Fu_ <= min(500, Wp_ - 8) and abs(Fu_ - xf_) < 4:                           #  X = ratio x F exactly, no wrap / absorbed jump), 1/64 steps
                for r_, x_ in groups_:
                    if col_ and x_ == 0: continue                                   # (Colors has no fixed rows; X 0 = a card / transition frame)
                    q_ = x_ / Fu_
                    if q_ <= 1.03:
                        b_ = int(round(min(q_, 1.0) * 64)); st_['votes'][r_, b_] += 1; st_['xf'][r_, b_] += x_ * Fu_; st_['ff'][r_, b_] += Fu_ * Fu_
                        if not col_: pass
                        else: st_['x1'][r_, b_] += x_; st_['f1'][r_, b_] += Fu_
        else:
            st_['pF'] = None
            if st_['F'] is not None: st_['F'] += st_['rate'] * dv_
        if st_['F'] is None: return None
        if not col_ and st_['band'] < 20: return None
        if col_ and int(((st_['votes'][:, :58].sum(1) >= 10)).sum()) < 16: return None   # Colors: active once >= 16 rows are voted slower than 0.9
        bm_ = 64 - np.argmax(st_['votes'][:, ::-1], 1)                          # most voted ratio bin per row (ties -> faster); the ratio itself: least
        ix_ = np.arange(bh); sxf_ = np.zeros(bh); sff_ = np.zeros(bh)            #  squares X = ratio x F over the samples in that bin and its neighbours
        for o_ in (-1, 0, 1):
            bb_ = np.clip(bm_ + o_, 0, 64); sxf_ += st_['xf'][ix_, bb_]; sff_ += st_['ff'][ix_, bb_]
        cls_ = np.where(sff_ > 0, sxf_ / np.maximum(sff_, 1e-9), bm_ / 64.0)
        cls_ = np.where(bm_ == 64, 1.0, np.where(bm_ == 0, 0.0, cls_))            # (full speed / fixed rows exactly)
        off_ = np.zeros(bh)
        if col_:                                                                 # Colors: X = a F + b per row (each layer is its own floor(camera x k),
            n_ = np.zeros(bh); sx1_ = np.zeros(bh); sf1_ = np.zeros(bh)          #  not an exact fraction of the full layer's)
            for o_ in (-1, 0, 1):
                bb_ = np.clip(bm_ + o_, 0, 64); n_ += st_['votes'][ix_, bb_]; sx1_ += st_['x1'][ix_, bb_]; sf1_ += st_['f1'][ix_, bb_]
            den_ = n_ * sff_ - sf1_ * sf1_; okf_ = (n_ >= 30) & (den_ > 1e-6) & (bm_ > 0) & (bm_ < 64)
            a_ = np.where(okf_, (n_ * sxf_ - sf1_ * sx1_) / np.where(okf_, den_, 1), cls_); b0_ = np.where(okf_, (sx1_ - a_ * sf1_) / np.maximum(n_, 1), 0.0)
            cls_ = a_; off_ = np.clip(b0_, -4, 4)
        vt_ = np.flatnonzero(st_['votes'].sum(1) > 0)                               # unvoted rows: the nearest voted row's ratio (none: full speed)
        if len(vt_):
            j_ = np.clip(np.searchsorted(vt_, np.arange(bh)), 0, len(vt_) - 1); jl_ = np.clip(j_ - 1, 0, len(vt_) - 1)
            nr_ = np.where(np.abs(np.arange(bh) - vt_[jl_]) <= np.abs(vt_[j_] - np.arange(bh)), vt_[jl_], vt_[j_]); cls_ = cls_[nr_]; off_ = off_[nr_]
        else: cls_ = np.ones(bh); off_ = np.zeros(bh)
        if os.environ.get('SR_BDTCHK'):                                          # test: every row a DS line shows vs the DS's own X (mod 512)
            er_ = [float(np.max(np.abs(((cls_[r_] * st_['F'] + off_[r_] - x_ + Wp_ / 2) % Wp_) - Wp_ / 2))) for r_, x_ in groups_]   # (mod the picture width: what shows)
            if er_: print('BDTCHK', getattr(self, 'cur_f', -1), A.name, int(vx), round(max(er_), 1), len(groups_), round(float(st_['F']), 1), st_['pF'], [(int(r_[0]), int(r_[-1]), x_, round(float(cls_[r_[0]]), 3)) for r_, x_ in groups_] if os.environ.get('SR_BDTCHK') == '2' else '', file=sys.stderr)
        bmf_ = np.round(cls_ * 64).astype(np.int64)                             # m259b: bands, not rows: one position per ratio bin (rows median-filtered
        bmf_ = nd.median_filter(bmf_, size=15, mode='nearest')                   #  so a band never splits); each band's position is the DS's own X while a
        bo_ = st_.setdefault('bo', np.full(bh, -1, np.int64))                    #  (rows a DS line run shows at one X are one band: the run's majority band,
        for r_, x_ in groups_:                                                   #  kept for those rows from then on)
            if len(r_) >= 16 and not (col_ and x_ == 0):
                vr_ = st_['votes'][r_].sum(1) >= 10                                # (judged on measured rows only; unmeasured rows carry a neighbour's band)
                if vr_.sum() >= 0.7 * len(r_):
                    cb_ = np.bincount(np.round(cls_[r_[vr_]] * 64).astype(np.int64).clip(0, 64))
                    if cb_.max() >= 0.7 * vr_.sum(): bo_[r_] = int(cb_.argmax())    # (edge rows only: a death / card frame shows several bands at one X)
        bmf_ = np.where(bo_ >= 0, bo_, bmf_)
        P0_ = st_.get('P') or {}
        for r_, x_ in groups_:                                                   # never-measured rows the DS shows: the band whose position matches their X
            if len(r_) >= 8 and not (col_ and x_ == 0) and not (st_['votes'][r_].sum(1) >= 10).any() and P0_:
                bb_ = min(P0_, key=lambda k_: abs(((P0_[k_] - x_ + Wp_ / 2) % Wp_) - Wp_ / 2))
                if abs(((P0_[bb_] - x_ + Wp_ / 2) % Wp_) - Wp_ / 2) <= 2: bo_[r_] = bb_; bmf_[r_] = bb_
        P_ = st_.setdefault('P', {}); Fp_ = st_.get('Fp'); dF_ = 0.0 if Fp_ is None else st_['F'] - Fp_   #  DS line shows it (unwrapped by continuity; Starlight
        if abs(dv_) > 200: P_.clear()                                            #  Carnival 2's layers also drift on their own), else moved by ratio x dF
        st_['Fp'] = st_['F']; ab_ = {}; new_ = set()
        for b_ in np.unique(bmf_):                                               # (a ratio estimate moving by a bin or two stays the same band)
            if int(b_) not in P_ and P_:
                k_ = min(P_, key=lambda q_: abs(q_ - int(b_)))
                if abs(k_ - int(b_)) <= 3: bmf_[bmf_ == b_] = k_
        for b_ in np.unique(bmf_):
            m_ = bmf_ == b_; ab_[int(b_)] = float(np.median(cls_[m_])); ob_ = float(np.median(off_[m_]))
            if int(b_) not in P_: P_[int(b_)] = ab_[int(b_)] * st_['F'] + ob_; new_.add(int(b_))
            else: P_[int(b_)] += ab_[int(b_)] * dF_ + st_.setdefault('dr', {}).get(int(b_), 0.0)   # + the band's own drift per frame (autoscroll)
        for r_, x_ in groups_:
            b_ = int(np.bincount(bmf_[r_]).argmax())
            if col_ and x_ == 0: continue
            t_ = x_ + Wp_ * round((P_[b_] - x_) / Wp_); d_ = t_ - P_[b_]
            if abs(d_) <= 3 and abs(dv_) <= 200: dr_ = st_.setdefault('dr', {}); dr_[b_] = float(np.clip(dr_.get(b_, 0.0) + 0.05 * d_, -2, 2))   # learn the drift
            P_[b_] = t_ if (abs(d_) <= 3 or b_ in new_) else P_[b_] + np.sign(d_) * max(3.0, 0.25 * abs(d_))   # (re-shown after a drift: eased in, no snap; a new band: the DS value)
        lut_ = np.zeros(65)
        for k_, v_ in P_.items(): lut_[k_] = v_
        pos_ = lut_[np.clip(bmf_, 0, 64)]
        if os.environ.get('SR_BDTCHK'):
            er2_ = [float(np.max(np.abs(((pos_[r_] - x_ + Wp_ / 2) % Wp_) - Wp_ / 2))) for r_, x_ in groups_ if not (col_ and x_ == 0)]
            if er2_: print('BDTCHK2', getattr(self, 'cur_f', -1), A.name, int(vx), round(max(er2_), 1), file=sys.stderr)
        return pos_, np.array([ab_.get(int(b_), 1.0) for b_ in bmf_])
    def bd_smooth_x(self, key, raw, rows, vx):
        """m169 (user video: Leaf Storm backdrop snapped sideways at 0:12): the backdrop's column offset per view row, without jumps. The DS's
        BG1 X of the screen Sonic is on jumps when the game moves him to the other DS screen (the two screens scroll the picture differently)
        and when a row's parallax band changes. Per picture row the offset from the DS value is kept; a frame-to-frame change of a row's X
        larger than the camera's move + 3 px is a jump and is absorbed into that row's offset (the picture keeps moving at the DS's speed,
        never snaps). Rows newly in view take the offset of the nearest row seen last frame. SR_BD_NOSMOOTH=1: raw DS values."""
        raw = np.mod(np.asarray(raw, np.int64), 512); rows = np.asarray(rows, np.int64)   # (9-bit scroll registers; the game's 16-bit value wraps too)
        if os.environ.get('SR_BD_NOSMOOTH'): return raw
        st_ = getattr(self, '_bdsx', None); n_ = int(rows.max()) + 1 if len(rows) else 1
        if st_ is None or st_[0] != key or len(st_[1]) < n_:
            m_ = max(n_, 1024); self._bdsx = st_ = [key, np.zeros(m_, np.float64), np.full(m_, -1, np.int64), np.zeros(m_, np.int64), vx]
        _, acc_, seen_, last_, pvx_ = st_; t_ = self._bdsx_t = getattr(self, '_bdsx_t', 0) + 1
        lim_ = abs(vx - pvx_) + 3
        was_ = seen_[rows] == t_ - 1
        d_ = (raw - last_[rows] + 256) % 512 - 256                               # change since last frame (wrap-aware)
        d_ = np.where(np.abs(d_) > lim_, 0, d_)                                  # a jump (screen swap, band change, glitch): absorbed
        out_ = np.zeros(len(rows), np.float64)
        if was_.any():
            ur_, ix_ = np.unique(rows[was_], return_index=True); acc_[ur_] += d_[was_][ix_]; out_[was_] = acc_[rows[was_]]
        new_ = ~was_
        if new_.any():
            old_ = np.flatnonzero(was_)
            if len(old_):
                near_ = old_[np.clip(np.searchsorted(old_, np.flatnonzero(new_)), 0, len(old_) - 1)]
                out_[new_] = raw[new_] + (acc_[rows[near_]] - raw[near_])
            else:
                pv_ = np.flatnonzero(seen_ == t_ - 1)
                o_ = float(np.mean(acc_[pv_] - last_[pv_])) if len(pv_) else 0.0
                out_[new_] = raw[new_] + o_
            acc_[rows[new_]] = out_[new_]
        seen_[rows] = t_; last_[rows] = raw; st_[4] = vx
        return np.round(out_).astype(np.int64)
    def _water_surface(self, A, r0w_, h):
        """m198 (user: the water line and the underwater palette must move together, in every water stage): ONE water-surface row W (world)
        per frame for Rush Adventure / Colors. Sources: the scanline where an engine's live palette changes inside its screen (W = camera +
        line + 1), the engine nearest last frame's W when both change; without a change line last frame's W is held while the stage has
        water. The underwater palette: an engine whose end-of-frame terrain palette is the underwater one, else the last one seen in this
        stage. The terrain rows below W take it, the water-line sprites are moved onto W and the backdrop switches its picture band at W.
        Jumps > 24 px are accepted only after 3 frames (screen swaps / cameras disagreeing for a frame). Returns (W or None, palette or None)."""
        self._wsfallback = None
        if 'lines' not in r0w_ or 'extpal' not in r0w_ or os.environ.get('SR_NO_WATERLINE') or (GAME == 'BXS' and os.environ.get('SR_COL_NOUW')): return None, None
        ch2_ = getattr(self, '_wcamh', None)
        if ch2_ is None or ch2_[0] != A.name: ch2_ = self._wcamh = [A.name, []]
        ch2_[1].append((h[3] / 256.0, h[4] / 256.0)); del ch2_[1][:-3]
        cl_ = ch2_[1][0]                                                     # m200: the cameras two frames earlier (the game's display lag; Coral Cave: water row exactly constant with it)
        n_ = min(256, len(A.terpal)); st_ = A.name; wsv_ = getattr(self, '_wsurf', None)
        if wsv_ is None or wsv_.get('st') != st_: wsv_ = self._wsurf = {'st': st_, 'W': None, 'pal': None, 'n': 0, 'cand': None, 'age': 999}
        uwp_ = None; cands_ = []; fb_ = []; pal_c_ = []
        for e_ in (0, 1):
            lv_ = r0w_['extpal'][e_][:n_].astype(np.int32) & 0x7FFF
            hs_ = r0w_['lines'][e_, :, 12]; ch_ = np.flatnonzero(hs_[1:] != hs_[:-1])
            if os.environ.get('SR_UWFRAC'): print('UWFRAC', getattr(self, 'cur_f', -1), e_, round(float(np.mean(lv_ != A.terpal[:n_])), 3), len(ch_), int(ch_[0]) if len(ch_) else -1, file=sys.stderr)   # m269 debug
            if np.mean(lv_ != A.terpal[:n_]) >= UW_FRAC:
                p_ = v.bgr555(lv_.astype(np.uint16)).astype(np.uint8)
                if not len(ch_) and not os.environ.get('SR_UWPAL_ANY'):        # m205 (user: Plant Kingdom's underwater colours white): a stage's fade-in / white flash
                    b0_ = float(v.bgr555(A.terpal[:n_].astype(np.uint16)).astype(np.float64).mean()); b1_ = float(p_.astype(np.float64).mean())   #  is a whole-screen palette
                    if not (-60.0 <= b1_ - b0_ <= 30.0) or (b1_ < 0.35 * b0_ and not os.environ.get('SR_UWPAL_DARK_OLD')): p_ = None   # m239: or most of its brightness gone (a fade to black on a dark palette: act start, terrain black for ~0.5 s)                #  change too; with no in-screen palette edge, a much brighter / darker one is a fade
                if p_ is not None: fb_.append((e_, p_))
                if uwp_ is None and p_ is not None: uwp_ = p_
            if len(ch_) and int(ch_[0]) < 190: pal_c_.append(cl_[e_] + int(ch_[0]) + 1)
        if uwp_ is not None: wsv_['pal'] = uwp_
        water_ = wsv_['pal'] is not None
        if water_ and not os.environ.get('SR_WSYNC_NOLINE'):   # m200: the water line first (the level's water row), then the palette edge    # no palette edge on either screen: the water line itself (DS row + its screen's camera + 4)
            wb_ = r0w_.get('w2d'); ox_ = int(getattr(self, 'ox', 213))
            for eg_, oy_, _ in _water_line_rows(wb_['ents'] if wb_ else None, ox_):
                if 2 < oy_ < 178: cands_.append(cl_[eg_] + oy_ + 4)   # (rows at the screen edges are the game's clamp, not the water)
        if 0 < int(h[23]) < 0x7000 and any(abs(c_ - int(h[23])) <= 24 for c_ in cands_): wsv_['lvok'] = True   # m203 (user: Plant Kingdom broken): only a stage whose water line is at that row
        if not cands_: cands_ = pal_c_
        lw_ = int(h[23]) if GAME == 'A3Y' and len(h) > 23 else 0                # m201 (user: the line and palette must stay where the level puts the water): the
        if water_ and wsv_.get('lvok') and 0 < lw_ < 0x7000 and not os.environ.get('SR_WSYNC_NOLEVEL'):   #  level's water row (s16 at 0x02133B36: Coral Cave 1 = 1728, 2 = 1408, constant
            wsv_['W'] = float(lw_); wsv_['age'] = 0; wsv_['n'] = 0; wsv_['cand'] = None   #  over the act) replaces the readings (camera-lag jitter, other sprites
            return float(lw_), wsv_['pal']                                     #  taken for lines: 1786 / 1338 / 1087 seen in act 1)
        if cands_ and not os.environ.get('SR_WSYNC_NOMODE'):                 # m200: the level's water row = the most common reading of the last 60 frames (rounded)
            hist_ = wsv_.setdefault('hist', [])
            c0_ = int(round(min(cands_, key=lambda c: abs(c - wsv_['W'])) if wsv_['W'] is not None else cands_[0]))
            hist_.append(c0_); del hist_[:-60]
            vals_, cnt_ = np.unique(np.asarray(hist_), return_counts=True); md_ = int(vals_[np.argmax(cnt_)])
            near_ = [v_ for v_ in hist_[-8:] if abs(v_ - c0_) <= 2]
            if len(near_) >= 8 and abs(c0_ - md_) > int(os.environ.get('SR_WSYNC_JUMP', '24')): del hist_[:-8]; md_ = c0_   # the water row really changed (a new area): follow at once (m200: > 24 px; smaller runs are camera-lag readings)
            if wsv_['W'] is not None and len(hist_) >= 40 and abs(md_ - wsv_['W']) <= int(os.environ.get('SR_WSYNC_LOCK', '3')): md_ = int(round(wsv_['W']))   # (readings within 3 px of the row keep it: lag jitter, not the level)
            cands_ = [float(md_)]
        Wn_ = None
        if water_ and cands_:
            Wn_ = min(cands_, key=lambda c: abs(c - wsv_['W'])) if wsv_['W'] is not None else cands_[0]
            if wsv_['W'] is not None and abs(Wn_ - wsv_['W']) > 2:          # m200: the water row is the level's: changes only when a new row persists 8 frames
                if wsv_['cand'] is not None and abs(Wn_ - wsv_['cand']) <= 2: wsv_['n'] += 1
                else: wsv_['cand'] = Wn_; wsv_['n'] = 1
                if wsv_['n'] < 8: Wn_ = wsv_['W']
            else: wsv_['n'] = 0; wsv_['cand'] = None
            wsv_['age'] = 0
        elif water_ and wsv_['W'] is not None and wsv_['age'] < int(os.environ.get('SR_WSYNC_HOLD', '30')): Wn_ = wsv_['W']; wsv_['age'] += 1   # (m200: the level's water row is held while it is off screen)   # (held half a second at most: the water left the screens)
        if Wn_ is not None: wsv_['W'] = Wn_
        if Wn_ is None and fb_: self._wsfallback = fb_
        return Wn_, (wsv_['pal'] if Wn_ is not None else None)
    def r1_backdrop(self, A, h, hwA, vx, vy, W, H, dxr, dyr):
        """m167 (user: Zone 5 backdrop; backdrops must start at the picture's top-left, repeat only from there, the Zone 7 Earth seen
        once, zoom / crop allowed). Rush 1 backdrops are one 512 x 512 picture (Leaf Storm, Mirage Road, Night Carnival) or two 256 x 256
        pictures, one per DS screen (Water Palace sky / wall, Huge Crisis sea / machinery, Altitude Limit sky / cloud field, Dead Line
        Earth / machinery). The picture is zoomed by the smallest whole factor that makes it at least as wide as the view (512: x2,
        256: x3), so it is never shown more than once across the view. Two-picture stages show the picture of the DS screen Sonic is on
        (engine A's BG1 scroll), as on the DS. Vertically the picture's top row is the level's top: the visible rows move from the top
        of the picture to its bottom over the level's height (slower vertical parallax, never past either edge). Horizontally the
        picture starts at its left column at the level's left edge and moves at the DS's on-screen speed (scroll / zoom); past its right
        edge it continues from its left (as the DS BG wraps). Water waves (per-line offsets) are kept, divided by the zoom.
        Colors uses the same rule with its single picture (user: the picture's top must stay the level's top; it was stretched / extended
        above it and sprites leaked into the empty rows). Returns (picture, row per view row, column offset per view row, anchor column,
        zoom). SR_R1_BD_OLD=1 / SR_COL_BD_OLD=1: the m166 backdrops."""
        if not os.environ.get('SR_BD_WAVES'):   # m169: no per-line offsets on the zoomed backdrops (Rush 1: water waves flipped 10-30 px frame to frame at the zoom, one-frame glitches at screen swaps)
            dxr = np.zeros(H, np.int64); dyr = np.zeros(H, np.int64)   # (Rush Adventure's / Colors' per-line tables are picture bands, not waves: they made the zoomed picture jump)
        bg = A.bg
        bj_ = getattr(A, 'bgj', None)                                          # m169 (user videos: Water Palace town <-> wall and Dead Line flipping as Sonic
        if GAME == 'ASC' and bj_ is not None and bj_ is not False and not os.environ.get('SR_R1_BDHALVES'): bg = bj_   # changes DS screen): pictures that continue
        bh, bw = bg.shape[:2]                                                  # each other (town over the wall, Earth over the machinery, sky over the cloud field) are one tall picture
        two_ = GAME == 'ASC' and (bj_ is None or bj_ is False or os.environ.get('SR_R1_BDHALVES')) and bw <= 256 and bh >= 512   # (Colors: always one picture)
        if GAME == 'BXS' and A.name[:2] == 'z5' and not os.environ.get('SR_COL_BDWATER') and not os.environ.get('SR_COL_APNOBLEND'):   # m248 (user: Aquarium Park as one stacked picture):
            sb_ = getattr(A, '_bdstack', None)                                   #  the surface picture (dome, town, seabed) sits on the deep picture with a hard row edge;
            if sb_ is None or sb_[0] is not A.bg:                                #  its last K rows fade into the deep picture's first rows (as Altitude Limit's joined
                bgi_ = bg.astype(np.float32); sb_ = (A.bg, bg)                       #  pictures), so the seabed runs into the depth. Seam: the first row (64 .. bh-64) that starts
                fl_ = bgi_[..., :3].std(axis=1).max(axis=1) < 1                 #  8 flat rows (the deep picture's plain blue top) under a non-flat row
                c_ = [g for g in range(64, bh - 64) if fl_[g:g + 8].all() and not fl_[g - 1]]
                if c_:
                    g_ = c_[0]; K_ = min(int(os.environ.get('SR_COL_APBLEND', '24')), g_, bh - g_)
                    w_ = np.linspace(0, 1, K_ + 2)[1:-1][:, None, None]; o_ = bgi_.copy()
                    o_[g_ - K_:g_] = bgi_[g_ - K_:g_] * (1 - w_) + bgi_[g_:g_ + 1] * w_
                    sb_ = (A.bg, np.ascontiguousarray(np.clip(o_ + 0.5, 0, 255).astype(bg.dtype)))
                A._bdstack = sb_
            bg = sb_[1]
        Z = int(os.environ.get('SR_R1_BDZOOM', '0')) or max(1, -(-W // bw))
        if two_:
            half_ = bh // 2; pr_ = getattr(self, '_r1bdr', None)
            reg_ = 0 if (int(hwA[1]) % bh) + 96 < half_ else half_            # the picture engine A (Sonic's DS screen) shows
            if pr_ is not None and pr_[0] == A.name and pr_[1] != reg_ and pr_[2] < 30: reg_ = pr_[1]; self._r1bdr = (A.name, reg_, pr_[2] + 1)   # m169: the other picture only after 30 frames on it (no flip-flop at screen swaps)
            else: self._r1bdr = (A.name, reg_, 0)
            r0_, rh_ = reg_, half_
        else: r0_, rh_ = 0, bh
        if GAME == 'A3Y' and not os.environ.get('SR_SRA_BDONEBAND') and A.name[:2] not in SRA_BD_ONEIMAGE:   # m196 (user: Coral Cave drawn with a bright cyan water band): some Rush Adventure
            # (m261, user: Machine Labyrinth's backdrop flips between its parts like the old two-screen method: its file is ONE scene - sky,
            #  arcade, machinery - not two pictures; those zones (SR_SRA_BD_ONEIMAGE, default z2) scroll the whole picture with the level height)
            # backdrops are two pictures stacked in one file (Coral Cave: cave rows 0-319, underwater rows 320-511, split by a hard row edge). The
            # level-height parallax ran the view into the underwater picture while the DS showed the cave. Use only the band of the picture that
            # engine A (the player's screen) shows at its centre line; parallax within that band.
            Lr_ = getattr(self, '_bd_lines', None)
            if Lr_ is not None:
                rdf_ = getattr(A, '_rowdiffs', None)
                if rdf_ is None: bgi_ = bg.astype(np.int16); rdf_ = A._rowdiffs = np.abs(bgi_[1:] - bgi_[:-1]).mean(axis=(1, 2))
                ed_ = [0] + [int(k) + 1 for k in np.flatnonzero(rdf_ > 60)] + [bh]
                ed_ = [e for i_, e in enumerate(ed_) if i_ == 0 or e - ed_[i_ - 1] >= 64 or e == bh]
                if len(ed_) > 2:
                    rc_ = int((96 + int(Lr_[0, 96, 5])) % bh)
                    for b0_, b1_ in zip(ed_[:-1], ed_[1:]):
                        if b0_ <= rc_ < b1_: r0_, rh_ = b0_, b1_ - b0_; break
        vis_ = H / Z; frac_ = float(np.clip(vy / max(1, A.st.px_h - H), 0, 1))
        tr_ = max(0.0, rh_ - vis_)
        if not os.environ.get('SR_BD_FASTY'): tr_ = min(tr_, 0.75 * max(1, A.st.px_h - H) / Z)   # m169: never faster than 3/4 of the camera on screen (short levels:
        top_ = r0_ + frac_ * tr_                                                # the picture's bottom part is cropped instead)
        if GAME == 'ASC' and bj_ is not None and bj_ is not False and getattr(A, 'bgj_gap', None) and getattr(self, '_bd_lines', None) is not None and not os.environ.get('SR_R1_BDLEVELY'):
            # m199 (user: Altitude Limit full of white blocks with stepped edges): the level-height parallax showed the joined picture's nearly
            # white bottom rows (zoomed x3 = large flat areas) while the DS showed the blue sky and cloud tops. The picture row the DS screen
            # nearest the view centre shows at its centre line is placed at that screen's centre in the view (rows zoomed around it), smoothed.
            g0, g1, K, bho = A.bgj_gap; L_ = self._bd_lines
            jm_ = lambda r: r if r < g0 else (g0 - 1 if r < g1 else ((g0 - K) + (r - g1) if r < g1 + K else r - (g1 - g0) - K))
            best_ = None
            for e_, cy_ in enumerate((h[3] / 256.0, h[4] / 256.0)):
                vc_ = cy_ + 96.0 - vy; d_ = abs(vc_ - H / 2.0)
                if best_ is None or d_ < best_[0]: best_ = (d_, float(jm_(int((96 + int(L_[e_, 96, 5])) % bho))), vc_)
            t_ = best_[1] - best_[2] / Z; t_ = float(np.clip(t_, 0, max(0.0, bh - vis_)))
            pt_ = getattr(self, '_r1bdt', None)
            if pt_ is not None and pt_[0] == A.name and abs(t_ - pt_[1]) < 40: t_ = pt_[1] + 0.35 * (t_ - pt_[1])
            self._r1bdt = (A.name, t_); top_ = t_
            rr_ = sorted(float(jm_(int((96 + int(L_[e_, 96, 5])) % bho))) for e_ in (0, 1))
            if rr_[1] - rr_[0] >= 32 and not os.environ.get('SR_R1_BDDSFLIP'):    # m216 (user: Altitude Limit's backdrop flips between its two parts as on the DS): the DS
                c_ = float(os.environ.get('SR_R1_BDMID', '850')); w_ = float(os.environ.get('SR_R1_BDSPAN', '500'))   #  shows the sky part on the player's screen near the
                u_ = float(np.clip((vy - (c_ - w_)) / (2 * w_), 0, 1)); u_ = u_ * u_ * (3 - 2 * u_)   #  level top and the cloud field lower down, and swaps the parts between
                top_ = float(np.clip(rr_[0] + u_ * (rr_[1] - rr_[0]) - (H / 2.0) / Z, 0, max(0.0, bh - vis_)))   #  screens as the player changes screen. With one view the
                self._r1bdt = (A.name, top_)                                      #  picture row now follows the camera's height only: sky part near the top (vy < 350),
                                                                                  #  cloud part below (vy > 1350), sliding smoothly between (SR_R1_BDDSFLIP=1: m199 DS-following)
            if os.environ.get('SR_BDTLOG'): print('BDT', getattr(self, 'cur_f', -1), round(top_, 1), 'vy', int(vy), int(A.st.px_h), [round(float(jm_(int((96 + int(L_[e_, 96, 5])) % bho))), 1) for e_ in (0, 1)], round(h[3] / 256.0 + 96 - vy, 1), round(h[4] / 256.0 + 96 - vy, 1), file=sys.stderr)
        ry = np.clip(np.floor(top_ + (np.arange(H) + np.asarray(dyr)) / Z).astype(np.int64), r0_, r0_ + rh_ - 1)
        bands_ = locals().get('ed_'); wf_ = getattr(self, '_wsframe', (None, None))
        if os.environ.get('SR_BDPIC') and not getattr(A, '_bdpic_done', False):   # debug (m248): the backdrop picture once per stage
            A._bdpic_done = True; from PIL import Image; Image.fromarray(np.ascontiguousarray(bg[..., :3]).astype(np.uint8)).save(os.environ['SR_BDPIC'] + '_' + A.name + '.png')
        if GAME == 'BXS' and wf_[0] is not None and bands_ is None and not os.environ.get('SR_COL_BDONEBAND') and (A.name[:2] != 'z5' or os.environ.get('SR_COL_BDWATER')):   # m248 (user): not in Aquarium Park - one stacked picture there (SR_COL_BDWATER=1: m201 split at the water line)   # m201 (Colors Aquarium Park: the picture is a surface
            rdf_ = getattr(A, '_rowdiffs', None)                                #  part over a deep part; the DS shows the deep part below the water): the same
            if rdf_ is None: bgi_ = bg.astype(np.int16); rdf_ = A._rowdiffs = np.abs(bgi_[1:] - bgi_[:-1]).mean(axis=(1, 2))   #  two-band switch at W as Coral Cave
            ed_ = [0] + [int(k) + 1 for k in np.flatnonzero(rdf_ > 60)] + [bh]
            ed_ = [e for i_, e in enumerate(ed_) if i_ == 0 or e - ed_[i_ - 1] >= 64 or e == bh]
            if os.environ.get('SR_BANDLOG'): print('BANDS', A.name, bh, ed_, file=sys.stderr)
            bands_ = ed_
        if GAME in SRA_LIKE and wf_[0] is not None and bands_ is not None and len(bands_) == 3 and not os.environ.get('SR_WSYNC_NOBD'):   # m198: two-band backdrop in a water
            def _ryb(b0, b1):                                                  #  stage (Coral Cave: cave over underwater): rows above the frame's surface W show the
                rh2_ = b1 - b0; tr2_ = max(0.0, rh2_ - vis_)                   #  upper band, rows below it the lower one (as the DS switches at the surface)
                if not os.environ.get('SR_BD_FASTY'): tr2_ = min(tr2_, 0.75 * max(1, A.st.px_h - H) / Z)
                return np.clip(np.floor(b0 + frac_ * tr2_ + (np.arange(H) + np.asarray(dyr)) / Z).astype(np.int64), b0, b1 - 1)
            wr_ = wf_[0] - vy
            ry = np.where(np.arange(H) < wr_, _ryb(bands_[0], bands_[1]), _ryb(bands_[1], bands_[2]))
        if os.environ.get('SR_R1_BDXCAM'): x0row = int(np.floor(vx / 14.0 / Z)) + np.floor(np.asarray(dxr) / Z).astype(np.int64)
        else:                                                                    # m169: each row's DS X (screen scroll + wave) without jumps (bd_smooth_x)
            xr_ = self.bd_smooth_x((A.name, 'r1'), int(hwA[0]) + np.round(np.asarray(dxr, np.float64) * 0).astype(np.int64), ry, vx)
            x0row = np.floor_divide(xr_, Z) + np.floor(np.asarray(dxr) / Z).astype(np.int64)
        if GAME == 'ASC' and A.name[:2] == 'z2' and bw <= 256 and not os.environ.get('SR_R1_Z2BDWRAP'):   # m216 (user: check Water Palace's backdrop loops): the wall
            pb_ = getattr(A, '_bdper', None)                                      #  rows tile sideways (128 px period) and wrap seamlessly, but the town / sea picture
            if pb_ is None:                                                       #  above them does not: past its right edge its left edge (the green hill) came back
                bi_ = bg.astype(np.int16); per_ = np.abs(bi_[:, :bw // 2] - bi_[:, bw // 2:]).mean(axis=(1, 2)) < 4   #  next to the sea. Rows above the first row from which
                pb_ = bh                                                          #  every row repeats every half width show one pass of the picture over the level's
                for r_ in range(bh - 1, -1, -1):                                  #  width (as Dead Line); the wall rows keep the DS-speed scroll
                    if not per_[r_]: break
                    pb_ = r_
                A._bdper = pb_
            fx_ = float(np.clip(vx / max(1, A.st.px_w - W), 0, 1))
            x0row = np.where(np.asarray(ry) < pb_, int(round(fx_ * max(0.0, bw - W / Z))), x0row)
        if GAME == 'ASC' and A.name[:2] == 'z7' and not os.environ.get('SR_R1_Z7BDWRAP'):   # m216 (user: Dead Line's Earth repeats as the level scrolls; the picture's left and
            fx_ = float(np.clip(vx / max(1, A.st.px_w - W), 0, 1))           #  right should match the level's left and right): one pass of the picture over the
            x0row = np.full(H, int(round(fx_ * max(0.0, bw - W / Z))), np.int64)   #  level's width - its left column at the level's left end, its right column at
        tk_ = None if os.environ.get('SR_BD_NOROWS') else self.bd_track(A, bg, vx)   # m258b (user: parts of the backdrop scroll at different speeds on the DS;
        if tk_ is not None:                                                     #  the m258 learned speeds broke scenes): rows follow the DS's own BG1 X per row
            acc_, rate_ = tk_; ri_ = np.clip(np.asarray(ry, np.int64), 0, len(acc_) - 1)
            xt_ = np.floor(acc_[ri_] / Z).astype(np.int64)
            if GAME == 'ASC' and A.name[:2] == 'z7' and not os.environ.get('SR_R1_Z7BDWRAP'):   # Dead Line: the Earth (fixed on the DS) keeps the m216 one-pass pan
                x0row = np.where(rate_[ri_] > 0.02, xt_, x0row)
            else: x0row = xt_
            if os.environ.get('SR_BDRLOG'): print('BDT2', getattr(self, 'cur_f', -1), A.name, int(vx), [round(float(x), 2) for x in rate_[::16]], round(float(self._bdtk['F']), 1), file=sys.stderr)
        return bg, ry, x0row, 0, float(Z)                                    #  the right end (no wrap). SR_R1_Z7BDWRAP=1: m169 DS-speed scroll with wrap
    def r1_card(self, passes, W, H):
        """Rush 1 act-intro card while its white quad is opaque: the view is white, with the 3D model (non-white 3D pixels of the centre pass) and the
        sprites on top - what the full compose produced for these frames, without building terrain / backdrop or the GPU paint (Addendum 121, user video:
        41 fps during the card)."""
        c_ = {0: passes[0]}                                                   # centre pass only: the card's model and texts are screen-fixed in its 256 px
        f_o = _PP.submit(self.place_view, c_, 'obj'); d3v = self.place_view(passes, 'd3', (0,)); objv = f_o.result()   # (3D from every pass: the model runs off the centre screen)
        d_ = d3v.reshape(-1); i3_ = np.flatnonzero(d_ >> 24); v3_ = d_[i3_]          # work on the 3D pixels only
        w3_ = ((v3_ & 255) >= 240) & (((v3_ >> 8) & 255) >= 240) & (((v3_ >> 16) & 255) >= 240)
        nw_ = int(np.count_nonzero(w3_)); self._r1intro = nw_ > 0.2 * H * W; self._r1k = float(((v3_[w3_] >> 24) & 31).mean()) / 31.0 if nw_ else 0.0
        if not self._r1intro: self._r1post = 240
        canvas = np.full((H, W, 3), 255, np.uint8); cf_ = canvas.reshape(-1, 3)
        k3_ = i3_[~w3_]
        if len(k3_): cf_[k3_] = rgb_of(d_[k3_])
        o_ = objv.reshape(-1); io_ = np.flatnonzero(o_ >> 31); vo_ = o_[io_]; io_ = io_[((vo_ >> 24) & 3) <= int(os.environ.get('SR_R1_CARDPRIO', '1'))]   # sprites in front of the card only
        if len(io_): cf_[io_] = rgb_of(o_[io_])                              # (the bottom screen's zone-name sprites sit behind its BG panels)
        if self.want_masks: m3_ = np.zeros(H * W, bool); m3_[i3_] = True; mo_ = np.zeros(H * W, bool); mo_[io_] = True; self.lay = {'terrain': np.zeros((H, W), bool), 'obj': mo_.reshape(H, W), 'd3': m3_.reshape(H, W)}
        return canvas
    def joined_rows_ds(self, A, L, h, vy, H, ry_old):
        """m141 (user: Altitude Limit's cloud layer drawn mid-screen, never across the bottom): the joined picture (sky + cloud tops, filler
        rows cut, cloud field) was placed by the view's height in the stage, while the DS shows the sky part on one screen and the cloud field
        on the other, each from its BG1 scroll. The picture now follows the DS: for each screen, the offset (joined picture row - world row) at
        its centre line; the view uses the offset of the screen at its centre, blended between the two screens' centres (no jumps)."""
        g0, g1, K, bho = A.bgj_gap; nj = A.bgj.shape[0]
        if os.environ.get('SR_Z6PIC') and not os.path.exists(os.environ['SR_Z6PIC']):
            from PIL import Image; Image.fromarray(np.ascontiguousarray(A.bgj[..., :3]).astype(np.uint8)).save(os.environ['SR_Z6PIC']); Image.fromarray(np.ascontiguousarray(A.bg[..., :3]).astype(np.uint8)).save(os.environ['SR_Z6PIC'] + '.orig.png')
        jm = lambda r: np.where(r < g0, r, np.where(r < g1, g0 - 1, np.where(r < g1 + K, (g0 - K) + (r - g1), r - (g1 - g0) - K)))
        oc = []
        for e, cy in enumerate((h[3] / 256.0, h[4] / 256.0)):
            r96 = (96 + int(L[e, 96, 5])) % bho; oc.append((cy + 96.0, float(jm(np.array(r96))) - (cy + 96.0)))
        (c0, o0), (c1, o1) = sorted(oc)
        vc = vy + H / 2.0; t = float(np.clip((vc - c0) / max(1.0, c1 - c0), 0.0, 1.0)); o = o0 + t * (o1 - o0)
        j = np.rint(vy + np.arange(H) + o).astype(np.int64)
        if os.environ.get('SR_Z6LOG'): print('Z6', (g0, g1, K, bho, nj), oc, 'vy', vy, 't', round(t, 2), 'j', j[::64].tolist(), 'old', ry_old[::64].tolist(), file=sys.stderr)
        t_ = (j - nj) % 128; j = np.where(j > nj - 1, np.where(t_ < 64, nj - 1 - t_, nj - 64 + (t_ - 64)), j)   # past the bottom: the field's last 64 rows mirrored back and forth (m144: no seams)
        return np.clip(j, 0, nj - 1).astype(ry_old.dtype)

    def sra_hud_ids(self, native2d, b_, huds, zone, ox):
        """m213 (user video, Plant Kingdom act 2: the gauge / timer drawn at their DS place mid-view, not in the corner): the HUD is found
        in the DS picture (HUD-rule pixels), but with many sprites (block debris) the HUD's entries fall past the DS's 128 hardware sprites
        and the DS picture has none: nothing was moved or removed. The full list has them. The objects whose HUD-rule entries lie in the DS
        HUD mask are learned per stage (sprite object id, mgr bits 16-31); their entries are drawn from the list and added to the mask."""
        L_ = self.__dict__.setdefault('_hudids', {}); 
        if L_.get('zone') != zone: L_.clear(); L_['zone'] = zone; L_['n'] = {}
        e_ = b_['ents']; a0, a1, a2 = e_['a0'].astype(np.int32), e_['a1'].astype(np.int32), e_['a2'].astype(np.int32)
        hudc = (((a2 >> 10) & 3) == 0) & ((a2 >> 12) <= 2) & (((a0 >> 10) & 3) != 1) & ((e_['eng'] & 1) == 0)
        if not hudc.any(): return huds
        import native2d as _n2
        sz_ = _n2.sizes_of(e_['a0'], e_['a1']); cx_ = e_['x'].astype(np.int32) - ox + sz_[:, 0] // 2; cy_ = e_['y'].astype(np.int32) + sz_[:, 1] // 2
        inz_ = hudc & (cx_ >= 0) & (cx_ < 256) & (cy_ >= 0) & (cy_ < 192)
        inz_[inz_] = HUD_ZONES[cy_[inz_], cx_[inz_]]
        if not inz_.any(): return huds
        ids_ = (e_['eng'] >> 16).astype(np.int64); m0_ = huds[0][0]; N_ = L_['n']
        inm_ = np.zeros(len(e_), bool); k_ = np.flatnonzero(inz_)
        for i_ in k_:   # entry box touches the DS HUD mask
            x0_, y0_ = max(0, int(e_['x'][i_]) - ox), max(0, int(e_['y'][i_])); x1_, y1_ = min(256, int(e_['x'][i_]) - ox + int(sz_[i_, 0])), min(192, int(e_['y'][i_]) + int(sz_[i_, 1]))
            inm_[i_] = x1_ > x0_ and y1_ > y0_ and bool(m0_[y0_:y1_, x0_:x1_].any())
        for d_ in np.unique(ids_[k_]):
            s_ = ids_[k_] == d_; c_ = N_.setdefault(int(d_), [0, 0]); c_[0] += int(inm_[k_][s_].all()); c_[1] += 1
        G_ = L_.setdefault('good', set()); G_ |= {d_ for d_, c_ in N_.items() if c_[1] >= 20 and c_[0] >= 0.9 * c_[1]}; good_ = G_   # (once learned, kept: frames with the HUD missing from the DS picture do not unlearn it)
        if not good_: return huds
        sel_ = inz_ & np.isin(ids_, list(good_))
        if not (sel_ & ~inm_).any(): return huds                               # every learned HUD entry is in the DS picture: as before
        o_ = native2d.draw(dict(b_, ents=e_[sel_]), self.W, self.H, skip_hud=False, hud=(0, 2, False), mark_hud=True, crop=(ox, 0, 256, 192))[0]
        nm_ = (o_ != 0) & HUD_ZONES                                            # some are missing: the whole HUD from the list (one source, no doubled pieces)
        if not nm_.any(): return huds
        if os.environ.get('SR_HUDIDLOG'): print('HUDIDS', getattr(self, 'cur_f', -1), int(sel_.sum()), int((sel_ & ~inm_).sum()), int(nm_.sum()), int(m0_.sum()), sorted(hex(d_) for d_ in good_), file=sys.stderr)
        v_ = huds[0][1].copy(); v_[m0_] = 0; v_[nm_] = o_[nm_] | 0x40000000
        h0_ = (nm_, v_) + tuple(huds[0][2:]); huds = dict(huds); huds[0] = h0_
        return huds
    def _hudscan(self, passes, huds, objv, H, W, ox, rp, etop):
        """m226 (scan, user: broken HUD pieces / invisible HUD boxes in every level): per frame, the HUD mask (packed) and the DS
        world-sprite pixels in the HUD zones that are missing from the sprite layer where that DS screen sits in the view (+-2 px)."""
        import pickle
        rec_ = {'f': getattr(self, 'cur_f', -1), 'tag': getattr(getattr(self, 'stage', None), 'name', None), 'rp': rp}
        ov0_ = getattr(self, '_objv0', None)
        for e, r0 in ((0, 0), (1, 192)):
            o0 = self.dref(passes[0], e, 'obj'); hm = huds[e][0]; wp_ = np.zeros((192, 256), bool)
            hole_ = np.zeros((192, 256), bool)
            if ov0_ is not None and ov0_.shape == objv.shape and r0 + 192 <= H and ox + 256 <= W:   # sprite pixels the HUD / bank removal took away at the DS place
                hole_ = (ov0_[r0:r0 + 192, ox:ox + 256] != 0) & (objv[r0:r0 + 192, ox:ox + 256] == 0) & HUD_ZONES
            rec_[e] = (np.packbits(hm), int(hm.sum()), np.packbits(hole_), int(hole_.sum()), None)
            dd_ = os.environ.get('SR_HUDSCAN_DS')
            if dd_ and rec_['f'] in _HS_FR:
                from PIL import Image as _I; rg_ = passes[0].get('rgb')
                if rg_ is not None: _I.fromarray(np.asarray(rg_[e]).astype(np.uint8)).save(os.path.join(dd_, 'ds%d_%05d.png' % (e, rec_['f'])))
                _I.fromarray(np.where((o0 != 0)[..., None], rgb_of(o0), 0).astype(np.uint8)).save(os.path.join(dd_, 'obj%d_%05d.png' % (e, rec_['f'])))
        rec_['ents'] = getattr(self, '_ents_scan', None); rec_['ox'] = ox
        f_ = self.__dict__.get('_hsf')
        if f_ is None: f_ = self._hsf = open(os.environ['SR_HUDSCAN'], 'ab')
        pickle.dump(rec_, f_); f_.flush()
    def solo_no_hud(self, native2d, b_, huds, W, H, ox):
        """m142 (user: the HUD's original place stays an invisible block over the sprites, all three games): compose removes the HUD's copy at
        its DS place and draws the HUD in the view's corners. With one emulator that removal cut a hole into every sprite under it (the DS HUD
        is drawn over them; Colors' HUD rule - priority 0, palettes 0-3 - also matches world sprites). The sprite layer is drawn again without
        the HUD's own entries: HUD-class entries centred inside a HUD element's box (+8 px) at the DS place. Removed pixels take their
        value from it."""
        e_ = b_['ents']
        if not len(e_): return 'keep'
        lo_, hi_, f4_ = {'A3Y': (0, 2, False), 'BXS': (0, 3, False)}.get(GAME, (1, 1, True))
        a0, a1, a2 = e_['a0'].astype(np.int32), e_['a1'].astype(np.int32), e_['a2'].astype(np.int32)
        hudc = (((a2 >> 10) & 3) == 0) & ((a2 >> 12) >= lo_) & ((a2 >> 12) <= hi_) & (((a0 >> 10) & 3) != 1)
        if f4_: hudc &= (a0 & 0x2000) == 0
        if not hudc.any(): return 'keep'
        boxes = []
        for e, r0 in ((0, 0), (1, 192)):
            if not huds[e][0].any(): continue
            boxes += [(r0 + y0, r0 + y1, ox + x0, ox + x1) for y0, y1, x0, x1 in _hud_tile_boxes(self, huds[e][0])[1]]   # m165: cached on the 4 px tile mask
        if not boxes: return 'keep'
        SZ = np.array([[8, 8], [16, 16], [32, 32], [64, 64], [16, 8], [32, 8], [32, 16], [64, 32], [8, 16], [8, 32], [16, 32], [32, 64], [8, 8], [8, 8], [8, 8], [8, 8]])
        wh = SZ[(a0 >> 14) * 4 + (a1 >> 14)]; dbl = ((a0 & 0x300) == 0x300)[:, None]; wh = np.where(dbl, wh * 2, wh)
        x0, y0 = e_['x'].astype(np.int32), e_['y'].astype(np.int32); x1, y1 = x0 + wh[:, 0], y0 + wh[:, 1]
        own = np.zeros(len(e_), bool)
        cx_, cy_ = (x0 + x1) // 2, (y0 + y1) // 2                               # (sprite boxes carry transparent margins: the entry's centre decides)
        for by0, by1, bx0, bx1 in boxes: own |= hudc & (cx_ >= bx0) & (cx_ < bx1) & (cy_ >= by0) & (cy_ < by1)
        if os.environ.get('SR_NHLOG'): print('NH', boxes, [(int(x0[i]), int(y0[i]), int(x1[i]), int(y1[i]), bool(own[i])) for i in np.flatnonzero(hudc)][:20], file=sys.stderr)
        if not own.any(): return 'keep'
        if not os.environ.get('SR_NH_FULL') and 0 <= ox and ox + 256 <= W:   # m165: compose reads this layer only inside the DS screen's columns (HUD / bank pixels): draw just those
            nh_ = np.zeros((H, W), np.uint32); nh_[:, ox:ox + 256] = native2d.draw(dict(b_, ents=e_[~own]), W, H, skip_hud=False, hud=(lo_, hi_, f4_), mark_hud=True, crop=(ox, 0, 256, H))[0]; return nh_
        return native2d.draw(dict(b_, ents=e_[~own]), W, H, skip_hud=False, hud=(lo_, hi_, f4_), mark_hud=True)[0]   # (HUD-class pixels left in it stay marked: removed as before)

    def rf_panorama(self, r_, canvas, ox, W):
        """m141: Rush 1 final boss with one emulator (single-emulator engine): the space backdrop is one 256 px screen; the view's sides come
        from the backdrop's BG map (BG1: 256 / 512 px, wrapping as the DS draws it). Columns of a 512 px map not seen yet repeat the screen."""
        e_ = 0 if r_['hdr'][5] & 0x8000 else 1; rA_ = r_['rgb'][e_]; Hh = rA_.shape[0]
        L_ = r_.get('lines')
        cnt_ = int(L_[e_, 96, 14]) if L_ is not None else 0; mw_ = 512 if (cnt_ >> 14) & 1 else 256; mh_ = 512 if (cnt_ >> 14) & 2 else 256
        hs_ = int(L_[e_, 96, 1]) & 511 if L_ is not None else 0; vs_ = int(L_[e_, :Hh, 5].astype(np.int64)[0]) & 511 if L_ is not None else 0
        pn_ = getattr(self, '_rfpan', None)
        if pn_ is None or pn_[0].shape[:2] != (mh_, mw_): pn_ = (np.zeros((mh_, mw_, 3), np.uint8), np.zeros((mh_, mw_), bool)); self._rfpan = pn_
        pic_, ok_ = pn_
        my_ = (np.arange(Hh) + vs_) % mh_; mx_ = (np.arange(256) + hs_) % mw_
        pic_[np.ix_(my_, mx_)] = rA_; ok_[np.ix_(my_, mx_)] = True
        xs_ = np.arange(W); rel_ = xs_ - ox; side_ = (rel_ < 0) | (rel_ >= 256)
        if side_.any():
            cx_ = (rel_[side_] + hs_) % mw_; got_ = pic_[np.ix_(my_, cx_)]; seen_ = ok_[np.ix_(my_, cx_)]
            rep_ = rA_[:, rel_[side_] % 256]
            canvas[:, side_] = np.where(seen_[..., None], got_, rep_)
        return canvas

    def compose_view(self, passes, A, h, view, cx, cy):
        _sect(None)
        """Stage frame with the single-screen camera: terrain/backdrop drawn for the view, both engines' sprites already drawn for it by the workers."""
        self.layout = 'view'; W, H, ox = self.W, self.H, self.ox; vx, vy = view
        if GAME == 'BXS' and SOLO and not os.environ.get('SR_COL_LV_OLD'):      # m261b (user: Colors level sprites vibrate against the level): draw the frame with the view
            q0_ = getattr(self, '_w2dq', None); lv0_ = q0_[-1].get('lview') if q0_ else None   #  the sprite list shown this frame was built with (the worker converts its
            if lv0_ is not None:                                               #  sprites to that view: the game's own screen x, no re-rounded shift); the
                lvx_, lvy_ = int(lv0_[0]) - int(round(ox * XK)), int(lv0_[1])   #  planned view (one frame newer) moved sprites 1-3 px against the terrain at speed
                if abs(lvx_ - vx) <= 24 and abs(lvy_ - vy) <= 24: vx, vy = lvx_, lvy_; view = (vx, vy)
        self._art_want = (GAME == 'BXS' and SOLO and ART_MODE[0] and XK != 1.0 and getattr(self, 'unsq', True) and GPU_WANT
                          and re.fullmatch(r'(z\d\d|m\d\d|rz\d\d|zt\d)', A.name or '') is not None)   # m293: Colors stage -> the art-resolution renderer
        self._art_n3 = None
        if (self._art_want and NATIVE3D and NATIVE_USE and NATIVE_SCALE > 1 and 0 in passes and 'w3d' in passes[0] and N3MOD_.has_artgeo() and not _n3fail(None)):
            try:                                                                # m293: the 3D drawn once, in art geometry (640 x 360 view; its 1x layer read
                ax0_ = int(round(W * XK / 2.0)) - ART_W // 2; ry0_ = (H - ART_H) // 2   #  back asynchronously for the layer mix); no DS-shaped 3D render
                N3MOD_.init(W, H, NATIVE_SCALE)                                 #  (the renderer: same size as the DS-shaped path, no re-init between scenes)
                N3MOD_.render_art(_super_trail(passes[0]), ox, int(passes[0]['hdr'][27]) - ry0_, XK, ax0_, ART_W, ART_H, NATIVE_SCALE, flags=2 | _stage_poly_super(passes[0]))
                self._art_n3 = (ax0_, ry0_)
            except Exception as ex_: print('render_art', repr(ex_), file=sys.stderr); self._art_n3 = None; N3MOD_.PEND[0] = None
        elif (SOLO and NATIVE3D and NATIVE_USE and NATIVE_SCALE > 1 and 0 in passes and 'w3d' in passes[0] and hasattr(N3MOD_, 'fetch')
                and not os.environ.get('SR_N3_NOASYNC') and not _n3fail(None)):   # m164: start the native 3D render now; its 1x layer is fetched at the 3D step
            try:
                w3t_ = _super_trail(passes[0])                                  # m165: Super Sonic's boost trail in gold (vertex colours)
                pk0_ = (id(w3t_), W, H, NATIVE_SCALE, ox, int(passes[0]['hdr'][27]))
                sp0_ = _stage_poly_super(passes[0]); pk0_ = pk0_ + (sp0_,)       # m166: Super colours per polygon (player model IDs 32-63)
                N3MOD_.render(w3t_, W, H, NATIVE_SCALE, ox, int(passes[0]['hdr'][27]), flags=64 | sp0_); N3MOD_.PEND[0] = pk0_
            except Exception: N3MOD_.PEND[0] = None
        prio = {'bg0': h[8] & 3, 'bg1': h[9] & 3, 'bg2': h[10] & 3, 'bg3': h[11] & 3}
        if os.environ.get('SR_PRIOLOG'): print('PRIO', getattr(self, 'cur_f', -1), [hex(int(h[8 + k_])) for k_ in range(4)], hex(int(h[6])), hex(int(h[7])), file=sys.stderr)   # m267 debug
        if GAME == 'ASC' and getattr(self, '_r1intro', 0) and getattr(self, '_r1k', 0) >= 0.99 and 0 in passes and not os.environ.get('SR_R1_OLDINTRO') and not os.environ.get('SR_R1_NOFAST') and (not SOLO or os.environ.get('SR_R1_SOLOFAST')):   # m213 (user: the act intro flickers): single emulator: no fast path (it alternated with the full one: HUD / wide name bar in every other frame only)
            return self.r1_card(passes, W, H)                                 # Addendum 121: opaque intro card: white + the model + sprites only (no terrain / backdrop / GPU pass)
        etop = 0 if h[5] & 0x8000 else 1
        hwA, hwB_ = (h[12], h[13]), (h[14], h[15]); hwT, hwBot = (hwA, hwB_) if etop == 0 else (hwB_, hwA)
        # Backdrop (BG1): one continuous picture pinned to the DS top screen with that engine's scroll (inside the DS window it matches the
        # hardware exactly), wrapping vertically like the hardware. The bottom DS screen may scroll its own BG1 (z21); on the DS the 80 px gap hides
        # the join, in a single view a join would show, so the top screen's scroll is extended instead. Outside the DS's 256 px window,
        # 256-wide backdrops are mirrored (their art does not tile horizontally; the DS never shows those edges); 512-wide ones wrap.
        # Pinned to the view like a DS screen (top row = the top screen's first row, the DS's 256 px window centred). The backdrop's parallax
        # is so slow (z11: x/14, y*48/3520) that ignoring the view-vs-DS-camera offset costs ~1-2 px, and the image can no longer run off its
        # bottom and wrap (the blue band seen when the view sat below the DS camera).
        rc, rT = ox, int(os.environ.get("SR_BD_ROW", (H - 192) // 2))   # engine A screen centred in the view (Addendum 35; was 0 = top: z42 lost its sky)
        bg = A.bg
        if getattr(A, 'bgj', None) is None:                                    # Addendum 58: per-picture layout, worked out once per stage
            b_ = bg.astype(np.int32); A.bg_tiles = bg.shape[1] <= 256 and np.abs(b_[:, 0] - b_[:, -1]).mean() < 2 * np.abs(b_[:, 0] - b_[:, 1]).mean() + 1   # art that tiles sideways wraps (Altitude Limit); the rest mirrors
            fl_ = b_.std(1).max(1) < 1; hh_ = bg.shape[0] // 2                  # two pictures that continue each other (Altitude Limit: sky + cloud tops over a cloud field,
            A.bgj = False                                                         # separated by flat filler rows): one tall picture at 1x, no per-screen switching
            if GAME in SRA_LIKE: A.bgj = bg; A.bg_cont = True; A.bg_tiles = True       # Addendum 70: SRA backdrops are one picture; rows from the DS BG1 scroll
            if A.bgj is not False: pass
            elif A.bg_tiles and fl_[hh_ - 16:hh_].all():
                g0 = hh_ - 16
                while g0 > 0 and fl_[g0 - 1]: g0 -= 1
                g1 = hh_
                while g1 < bg.shape[0] and fl_[g1]: g1 += 1
                K_ = 32; w_ = np.linspace(0, 1, K_)[:, None, None]                 # 32-row crossfade: no hard line where the two pictures meet
                mix_ = (bg[g0 - K_:g0] * (1 - w_) + bg[g1:g1 + K_] * w_ + 0.5).astype(bg.dtype)
                A.bgj = np.ascontiguousarray(np.concatenate([bg[:g0 - K_], mix_, bg[g1 + K_:]], 0))
                A.bgj_gap = (g0, g1, K_, bg.shape[0])                                # m141: joined -> original rows (DS-anchored rows, below)
            elif bg.shape[1] <= 256 and (A.name[:2] in (('z2', 'z7') if os.environ.get('SR_R1_HC_SWAP') else ('z2', 'z7', 'z5')) or np.abs(b_[hh_ - 1] - b_[hh_]).mean() <= 1.1 * np.abs(b_[hh_ - 2] - b_[hh_ - 1]).mean()):   # Addendum 65: Dead Line too
                A.bgj = bg; A.bg_cont = True                                      # already one continuous picture (Water Palace: town and sky over the wall)
        joined = A.bgj is not False
        if joined: bg = A.bgj
        mirror_ = bg.shape[1] <= 256 and not A.bg_tiles
        bdxe_ = None
        bh, bw = bg.shape[:2]
        if os.environ.get('SR_BDSHAPE') and getattr(self, '_bdsh', None) != A.name: self._bdsh = A.name; print('BDSHAPE', A.name, bg.shape, 'joined', joined, 'px_h', A.st.px_h, file=sys.stderr); (os.environ.get('SR_BGPIC') and __import__('PIL.Image').Image.fromarray(np.ascontiguousarray(bg)).save(os.environ['SR_BGPIC'] + A.name + '.png'))
        t = np.arange(W) - rc
        if bw <= 256: t = np.mod(t, 512); t = np.where(t >= 256, 511 - t, t)
        hwS = hwA                                                              # engine A = the screen Sonic is on, through every DS screen swap (no backdrop jump at a swap)
        dxr, dyr = line_offsets(passes, h, vy, H, anchor=etop if A.name[:2] == 'z7' else None)                              # per-row backdrop wave (Water Palace etc.; Addendum 35); zeros when flat
        dxr = np.clip((dxr + 256) % 512 - 256, -32, 32); dyr = np.clip((dyr + 256) % 512 - 256, -16, 16)   # 9-bit scroll registers wrap; real waves are a few px
        # One continuous backdrop from engine A's scroll (A's screen centred in the view). When the game moves Sonic to the other DS screen, engine A's
        # scroll jumps by about a screen; the jump is absorbed into an offset that then eases back to the DS value (no snap). Same for X.
        # Backdrop covers the whole view height with no mirroring at the top/bottom (m34). The vertical position comes from the view's place in the
        # level (a slower vertical parallax than the DS), so it never runs off the image. 512-wide images: the full 512 rows at 1x (384 visible,
        # 128 rows of travel). 256-wide images hold two separate 256-row pictures (one per DS screen): the top DS screen's picture, scaled 1.75x.
        # Horizontal: DS scroll (+ the eased offset that absorbs screen-swap jumps), divided by the scale so the on-screen speed stays the DS's.
        bx0 = hwS[0]
        dxw = (bx0 + self.bd_off[1] - self.bd_prev[1] + bw // 2) % bw - bw // 2 if self.bd_prev is not None else 0
        if abs(dxw) > 12: self.bd_off[1] -= dxw
        self.bd_off[1] -= int(np.clip(self.bd_off[1], -6, 6)); self.bd_off[0] = 0
        if os.environ.get('SR_BD_SNAP'): self.bd_off = [0, 0]
        if bw <= 256 and not joined:
            hwTop = hwA if etop == 0 else hwB_
            reg_ = 0 if (hwS[1] % bh) + 96 < bh // 2 else bh // 2             # Addendum 52: the picture engine A (the player's screen) shows now: Water Palace's
            self.bd_region = (A.st.name, reg_)                                # bottom-screen picture is the underwater wall (was fixed per stage: sky shown under water)
            reg0 = self.bd_region[1]; reg_len = bh // 2; sc = 1.75
        else: reg0, reg_len, sc = 0, bh, 1.0
        frac = float(np.clip(vy / max(1, A.st.px_h - H), 0, 1))
        top = reg0 + frac * (reg_len - H / sc)
        if joined and getattr(A, 'bg_cont', False):                            # Addendum 60: continuous picture: row from engine A's own BG1 scroll, as on the DS
            top = float(hwA[1] % bh) + (vy - h[3] / 256.0)                     # Addendum 65: picture row of view row 0 = engine A's BG1 row at its own camera, 1:1 (as on the DS)
            if A.name[:2] == 'z7': top = float(hwT[1] % bh)                     # Dead Line: the screens scroll the picture independently (planet on top, machinery below): anchor to the top screen
            top = max(0.0, top)                                                # below the picture: repeat its last 64 rows (wall courses), see ry
            if os.environ.get("SR_BCDBG"): print("BC", hwA, hwB_, h[19], top, file=sys.stderr)
        self.bd_prev = (top, bx0 + self.bd_off[1])
        yb = top + (np.arange(H) + dyr) / sc
        if BDLOG is not None: BDLOG.append((int(yb[H // 4]), int(yb[3 * H // 4]), int(bx0 + self.bd_off[1])))
        ry = np.clip(np.floor(yb).astype(np.int64), reg0, reg0 + reg_len - 1)
        if joined and getattr(A, 'bg_cont', False):
            r_ = np.maximum(np.floor(yb).astype(np.int64), 0); ry = np.where(r_ >= bh, bh - 64 + (r_ - bh) % 64, r_)
        if GAME in SRA_LIKE and not os.environ.get('SR_SRA_BDLINES') and not SRA_BDDS():            # Addendum 81: SRA backdrop vertical = parallax over the stage height: picture top at the stage top,
            ph_ = max(1, A.st.px_h - H); zs_ = float(os.environ.get('SR_SRA_BDZOOM', '1.0' if GAME == 'BXS' else '1.75')); sc = zs_   # zoom as Rush's 256-wide pictures (x and y)   # picture bottom at the stage bottom; never wraps vertically (sideways it tiles)
            fr_ = min(1.0, max(0.0, vy / ph_)); top_ = fr_ * max(0.0, bh - H / zs_)
            r0d_ = passes.get(0) or {}
            if 'lines' in r0d_ and not os.environ.get('SR_SRA_BDPARALLAX'):   # Addendum 84: anchor to the DS: the picture row the DS shows at the middle of the screen Sonic is on
                Ls_ = r0d_['lines'].astype(np.int64); et_ = 0 if h[5] & 0x8000 else 1; c1_, c2_ = h[3] / 256.0, h[4] / 256.0
                cmap_ = {0: c1_, 1: c2_}; py_ = h[21] / 256.0                   # (same engine -> camera mapping as the per-line mode, SR_SRAMAP 0)
                e_ = min((0, 1), key=lambda k: 0 if cmap_[k] <= py_ < cmap_[k] + 192 else min(abs(py_ - cmap_[k]), abs(py_ - cmap_[k] - 191)))
                pe_ = getattr(self, '_bdanc', None)                             # Addendum 112: keep the anchor screen while Sonic is within 32 px of it
                if pe_ is not None and pe_[0] == A.st.name and pe_[1] != e_ and pe_[2] == et_ and cmap_[pe_[1]] - 32 <= py_ < cmap_[pe_[1]] + 192 + 32 and not os.environ.get('SR_SRA_BDNOHYST'): e_ = pe_[1]
                self._bdanc = (A.st.name, e_, et_)
                ra_ = int((96 + Ls_[e_, 96, 5]) % bh); va_ = cmap_[e_] + 96 - vy   # picture row / view row of DS line 96
                top_ = ra_ - va_ / zs_
                if os.environ.get('SR_BDALOG'): print('BDA', 'dc', hex(h[6]), 'bgcnt', [hex(x) for x in h[8:12]], 'bh', bh, 'e', e_, 'cam', c1_, c2_, 'vy', vy, 'py', py_, 'ra', ra_, 'va', va_, 'top', top_, 'L', Ls_[e_, ::16, 5].tolist(), file=sys.stderr)
            if GAME != 'BXS': top_ = min(max(top_, 0.0), max(0.0, bh - H / zs_))   # never past the picture's top or bottom (no vertical wrap); Colors (1x, 512 rows < view + travel): DS-exact rows, edge rows repeated (Addendum 90)
            ry = np.clip(np.floor(top_ + np.arange(H) / zs_).astype(np.int64), 0, bh - 1)
            if 'lines' in r0d_ and not os.environ.get('SR_SRA_BDPARALLAX') and os.environ.get('SR_SRA_BDTABLE', '1') != '0':
                # Addendum 86: the DS can build the backdrop from repeated bands with per-line BG1 Y scroll (Sky Babylon Act 2: the tower is one
                # 32-row band of round windows shown again every 32 lines). When the screen's row table repeats with a period, map every view row
                # through it, zoomed around DS line 96 like the anchor, and continue the period past the screen edges.
                R_ = (np.arange(192) + Ls_[e_, :, 5]) % bh
                br_ = np.flatnonzero((np.diff(R_) % bh) != 1)
                if os.environ.get('SR_BDALOG'): print('BDR', br_[:6].tolist(), R_[:4].tolist(), [int(R_[b + 1]) for b in br_[:4]], file=sys.stderr)
                s_ = int(br_[0] + 1) if len(br_) else 0; P_ = int(br_[1] - br_[0]) if len(br_) >= 2 else 0
                rep_ = P_ >= 16 and s_ + 2 * P_ <= 192 and np.all(np.diff(R_[s_:s_ + P_]) == 1) and np.array_equal(R_[s_:s_ + P_], R_[s_ + P_:s_ + 2 * P_])
                if rep_:                                                        # a band of >= 16 rising rows shown again right below itself (period P), twice or more
                    li_ = np.floor(96 + (np.arange(H) - va_) / zs_).astype(np.int64)
                    per_ = R_[s_ + np.mod(li_ - s_, P_)]                         # the repeated band continued
                    top_rep_ = s_ <= P_                                          # the repeats reach the screen top (Sky Babylon tower)
                    bot_rep_ = np.array_equal(R_[s_ + P_:192], R_[s_:192 - P_])  # ... or run to the screen bottom (Plant Kingdom shoreline)
                    ry = np.where(li_ < 0, per_ if top_rep_ else R_[0] + li_, np.where(li_ > 191, per_ if bot_rep_ else R_[191] + (li_ - 191), R_[np.clip(li_, 0, 191)]))
                    ry = np.clip(ry, 0, bh - 1).astype(np.int64)
                    if os.environ.get('SR_BDALOG'): print('BDT band', P_, 'rows', ry[::32].tolist(), file=sys.stderr)
            # Addendum 88: at a DS screen swap the camera pair swaps a frame before the scroll tables do: for 1-2 frames the anchor read the other
            # picture band (Plant Kingdom: the beach flashed into the forest). A jump of the middle picture row by > 48 rows must hold 3 frames.
            mid_ = int(ry[H // 2]); pv_ = getattr(self, '_bdj', None)
            if pv_ is not None and pv_[0] == A.st.name and abs(mid_ - pv_[1]) > 48 and not os.environ.get('SR_SRA_BDNOHOLD'):
                n_ = pv_[3] + 1 if pv_[4] is not None and abs(mid_ - pv_[4]) <= 48 else 1
                if n_ < 3: ry = pv_[2]; self._bdj = (pv_[0], pv_[1], pv_[2], n_, mid_)
                else: self._bdj = (A.st.name, mid_, ry, 0, None)
            else: self._bdj = (A.st.name, mid_, ry, 0, None)
            if not os.environ.get('SR_SRA_BDNOEASE'):                          # Addendum 112: an accepted jump of the picture (anchor moved to the other DS screen:
                pe2_ = getattr(self, '_bdease', None); m2_ = int(ry[H // 2])           # Plant Kingdom bright jungle <-> dark forest) slides over ~20 frames, no snap
                off_ = 0.0
                if pe2_ is not None and pe2_[0] == A.st.name:
                    off_ = pe2_[2]
                    if abs(m2_ - pe2_[1]) > 48: off_ = (pe2_[1] + pe2_[2]) - m2_
                    off_ *= 0.85
                    if abs(off_) < 1: off_ = 0.0
                self._bdease = (A.st.name, m2_, off_)
                if off_: ry = np.clip(ry + int(round(off_)), 0, bh - 1)
            if GAME == 'BXS' and not os.environ.get('SR_COL_BDCLAMP'):       # Addendum 117: Colors: past the picture's bottom the last row was repeated (vertical streaks
                rr_ = np.floor(top_ + np.arange(H) / zs_).astype(np.int64)   # under the cake city); repeat the bottom 64-row band instead (cake layers), as Rush's wall courses
                if (rr_ > bh - 1).any(): ry = np.where(rr_ > bh - 1, bh - 64 + (rr_ - bh) % 64, ry)
            if 'lines' in r0d_ and not os.environ.get('SR_SRA_BDPARALLAX') and not os.environ.get('SR_SRA_BDNOCUT') and GAME != 'BXS':
                # Addendum 112: past the anchor screen's first / last DS line the view used to continue into the picture's neighbouring band (Plant
                # Kingdom: the opening beach above the jungle sky). Stop at a hard edge (row-to-row change) and repeat the last row before it.
                rt_ = int((0 + Ls_[e_, 0, 5]) % bh); rb_ = int((191 + Ls_[e_, 191, 5]) % bh)
                rdf_ = getattr(A, '_rowdiff', None)
                if rdf_ is None:
                    bgi_ = bg.astype(np.int16); rdf_ = np.abs(bgi_[1:] - bgi_[:-1]).mean(axis=(1, 2)); A._rowdiff = rdf_
                    if os.environ.get('SR_BDCUTLOG'): print('ROWDIFF', bh, [(int(k), round(float(rdf_[k]), 1)) for k in np.argsort(-rdf_)[:12]], file=sys.stderr)
                lo_, hi_ = int(ry.min()), int(ry.max())
                if lo_ < rt_ <= bh - 1:
                    ed_ = np.flatnonzero(rdf_[lo_:rt_] > 40)
                    if len(ed_): cut_ = lo_ + int(ed_[-1]) + 1; ry = np.where(ry < cut_, cut_, ry)
                if hi_ > rb_ >= 0:
                    ed_ = np.flatnonzero(rdf_[rb_:hi_] > 40)
                    if len(ed_): cut_ = rb_ + int(ed_[0]); ry = np.where(ry > cut_, cut_, ry)
        elif GAME in SRA_LIKE and 'lines' in (passes.get(0) or {}):            # Addendum 70: SRA positions its backdrop with per-scanline BG1 Y scroll
            Ls_ = passes[0]['lines'].astype(np.int64); best_ = np.full(H, 10 ** 9); ry_ = np.zeros(H, np.int64); wy_ = vy + np.arange(H)
            sz_ = SRA_BDZ(W) if SRA_BDDS() else 1                              # m168: zoomed so the 256-wide picture is shown once across the view (rows around the view centre)
            if sz_ > 1: wy_ = vy + H / 2.0 + (np.arange(H) - H / 2.0 + 0.5) / sz_ - 0.5
            et_ = 0 if h[5] & 0x8000 else 1; c1_, c2_ = h[3] / 256.0, h[4] / 256.0; mm_ = int(os.environ.get('SR_SRAMAP', '0'))
            cmap_ = [{0: c1_, 1: c2_}, {0: c2_, 1: c1_}, {et_: min(c1_, c2_), 1 - et_: max(c1_, c2_)}, {et_: max(c1_, c2_), 1 - et_: min(c1_, c2_)}, {et_: c2_, 1 - et_: c1_}, {et_: c1_, 1 - et_: c2_}][mm_]
            py_ = h[21] / 256.0; dist_ = {e_: (0 if cmap_[e_] <= py_ < cmap_[e_] + 192 else min(abs(py_ - cmap_[e_]), abs(py_ - cmap_[e_] - 191))) for e_ in (0, 1)}
            eng_ = np.zeros(H, np.int64); lnr_ = np.zeros(H, np.int64)
            ebest_ = min((0, 1), key=lambda e_: dist_[e_])                        # Addendum 72: one table (the screen Sonic is on) for the whole view: no doubled bands
            for e_, cyw in (((0, cmap_[0]), (1, cmap_[1])) if SRA_BDDS() else ((ebest_, cmap_[ebest_]),)):   # SR_SRA_BD2 (Addendum 118 test): each view row from the DS screen nearest to it
                R = (np.arange(192) + Ls_[e_, :, 5]) % bh                       # picture row shown on each scanline of this engine
                ln = np.rint(wy_ - cyw).astype(np.int64); d_ = np.where(ln < 0, -ln, np.where(ln > 191, ln - 191, 0))
                s0 = 1 if R[1] - R[0] == 1 else 0; s1 = 1 if R[191] - R[190] == 1 else 0   # continue the edge pattern: rising rows or a held row
                rr = np.where(ln < 0, R[0] + s0 * ln, np.where(ln > 191, R[191] + s1 * (ln - 191), R[np.clip(ln, 0, 191)]))
                if SRA_BDDS():                                                    # Addendum 118: past the screen's edge continue inside its band only: stop at the picture
                    rdf_ = getattr(A, '_rowdiff', None)                          # edge or a hard row-to-row change (the other band belongs to the other screen)
                    if rdf_ is None: bgi_ = bg.astype(np.int16); rdf_ = np.abs(bgi_[1:] - bgi_[:-1]).mean(axis=(1, 2)); A._rowdiff = rdf_
                    hard_ = np.flatnonzero(rdf_ > 40) + 1                        # first row of each new band
                    if os.environ.get('SR_BDDUMP') and not getattr(A, '_bddumped', False): A._bddumped = True; from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(bg[..., :3])).save(os.environ['SR_BDDUMP']); print('BDROWS', [round(float(x), 1) for x in rdf_], file=sys.stderr)
                    t0_, t1_ = int(R[0]) % bh, int(R[191]) % bh
                    lo_ = int(hard_[hard_ <= t0_].max()) if (hard_ <= t0_).any() else 0
                    hi_ = int(hard_[hard_ > t1_].min()) - 1 if (hard_ > t1_).any() else bh - 1
                    rr = np.where(ln < 0, np.maximum(rr, lo_ + (int(R[0]) - t0_)), np.where(ln > 191, np.minimum(rr, hi_ + (int(R[191]) - t1_)), rr))
                use = d_ < best_; ry_ = np.where(use, rr, ry_); best_ = np.where(use, d_, best_)
                eng_ = np.where(use, e_, eng_); lnr_ = np.where(use, np.clip(ln, 0, 191), lnr_)
            self._sraz = (sz_, Ls_[eng_, lnr_, 1].astype(np.int64)) if sz_ > 1 else None
            if SRA_BDDS() and not os.environ.get('SR_SRA_BDXOLD'): bdxe_ = (eng_, Ls_[eng_, lnr_, 1].astype(np.int64))   # Addendum 119: each row's own engine's BG1 X
            ry = np.mod(ry_, bh)   # Addendum 80: the DS BG wraps at the picture height (Coral Cave deep water: rows past 255 showed the edge row)
            if os.environ.get('SR_RYLOG'): print('RY', h[3] / 256, h[4] / 256, vy, 'py', py_, 'eb', ebest_, 'et', et_, 'L0', Ls_[0, ::16, 5].tolist(), 'L1', Ls_[1, ::16, 5].tolist(), 'ry', ry[::24].tolist(), file=sys.stderr)
        if bw <= 256 and not joined and not os.environ.get('SR_BD_ONEPIC'):                 # Addendum 52: two pictures (one per DS screen): each view row takes the picture of
            rel = ry - reg0; er_ = row_engine(h, vy, H)                          # the DS screen it belongs to, in the picture that engine's own BG1 scroll selects
            pa = 0 if (hwA[1] % bh) + 96 < bh // 2 else bh // 2; pb = 0 if (hwB_[1] % bh) + 96 < bh // 2 else bh // 2   # (Dead Line: outdoor/indoor; Water Palace: sky/wall)
            ry = np.where(er_ == 0, pa, pb) + rel
        if GAME == 'ASC' and joined and getattr(A, 'bgj_gap', None) and 'lines' in (passes.get(0) or {}) and not os.environ.get('SR_Z6_OLD'):
            ry = self.joined_rows_ds(A, passes[0]['lines'], h, vy, H, ry)    # m141: Altitude Limit: rows as each DS screen shows them (cloud field under the bottom screen)
        if os.environ.get('SR_RYFULL') and getattr(self, 'cur_f', -1) == int(os.environ['SR_RYFULL']): np.save('/home/claude/runs/ryfull.npy', np.asarray(ry)); from PIL import Image as _I; _I.fromarray(np.ascontiguousarray(np.asarray(bg)[..., :3])).save('/home/claude/runs/bgused.png'); print('RYFULL bh', bh, 'bw', bw, 'joined', joined, file=sys.stderr)
        xsh_ = 0
        if GAME in SRA_LIKE and not os.environ.get('SR_SRA_BDLINES') and not SRA_BDDS() and not os.environ.get('SR_SRA_BDXLEFT'):   # Addendum 86: zoomed picture anchored at the DS screen's
            xsh_ = int(round(128 * (1 - 1 / sc)))                              # centre column (128), as the vertical anchor uses line 96 (was its left edge: ~55 px off)
        gp = gpu_painter(W, H); gv = gp is not None and not os.environ.get('SR_BD_OLD') and not os.environ.get('SR_BGDUMP')   # Addendum 57: backdrop on the GPU
        tt = np.floor((np.arange(W) - rc) / sc).astype(np.int64)
        if gv and not GPU_CHECK: xs = None                                     # Addendum 61: the shader does the backdrop columns
        else:
          xs = (bx0 + self.bd_off[1] + xsh_) + tt[None, :] + np.floor(dxr / sc).astype(np.int64)[:, None]
          if mirror_: xs = np.mod(xs, 512); xs = np.where(xs >= 256, 511 - xs, xs)    # 256-wide art does not tile: mirror sideways
          else: xs = np.mod(xs, bw)
        if os.environ.get('SR_BD_OLD'):
            yb0 = (hwS[1] - rT + np.arange(H) + dyr); ry = np.mod(yb0, 2 * bh); ry = np.where(ry >= bh, 2 * bh - 1 - ry, ry)
            xs = np.mod(hwS[0] + t[None, :] + dxr[:, None], bw)
        if bdxe_ is not None and xs is not None:
            x1_ = bdxe_[1][:, None] + tt[None, :]
            if mirror_: x1_ = np.mod(x1_, 512); x1_ = np.where(x1_ >= 256, 511 - x1_, x1_)
            else: x1_ = np.mod(x1_, bw)
            xs = np.where((bdxe_[0] == 1)[:, None], x1_, xs)
        bd = bg[ry[:, None], xs] if (not gv or GPU_CHECK) else None
        x0row = (bx0 + self.bd_off[1] + xsh_) + np.floor(dxr / sc).astype(np.int64)
        if bdxe_ is not None: x0row = np.where(bdxe_[0] == 1, bdxe_[1], x0row)   # (Addendum 119: rows from the bottom-engine screen scroll with its X: Leaf Storm forest was 42 px off)
        if GAME == 'A3Y' and getattr(self, '_sraz', None) is not None and SRA_BDDS() and os.environ.get('SR_SRA_BD_DS'):   # m168 (user: the picture seen once, scrolling from its top-left, zoom allowed):
            Z_, xl_ = self._sraz; self._sraz = None                             # columns zoomed by Z from the picture's left edge; each row's own DS BG1 X
            xl_ = self.bd_smooth_x((A.name, 'sra'), xl_, ry, vx)                # m169: no snaps at DS screen swaps / band changes
            x0row = np.floor_divide(xl_, int(Z_)).astype(np.int64); rc, sc = 0, float(Z_); mirror_ = False; bdxe_ = None   # (parallax bands kept) / Z: DS on-screen speed
            tt = np.floor((np.arange(W) - rc) / sc).astype(np.int64)
            if gv and not GPU_CHECK: xs = None; bd = None
            else: xs = np.mod(x0row[:, None] + tt[None, :], bw); bd = bg[ry[:, None], xs]
        self._wsframe = self._water_surface(A, passes.get(0) or {}, h) if (GAME in SRA_LIKE and not os.environ.get('SR_WSYNC_OLD')) else (None, None); self._wsvy = vy
        if (GAME == 'ASC' and not os.environ.get('SR_R1_BD_OLD')) or (GAME == 'BXS' and not os.environ.get('SR_COL_BD_OLD')) or (GAME == 'A3Y' and not os.environ.get('SR_SRA_BD_DS') and not os.environ.get('SR_SRA_BD_OLD')):   # m169: Rush Adventure too (user: its backdrops scrolled top to bottom too fast at the zoom)   # m167: Rush 1 / Colors backdrops anchored at their top-left, zoomed to cover the view once
            self._bd_lines = passes[0]['lines'].astype(np.int64) if 'lines' in (passes.get(0) or {}) else None
            if os.environ.get('SR_BDLINELOG') and self._bd_lines is not None:   # m258 debug: per frame view x/y, header, BG1 X/Y per line (both engines)
                if not hasattr(self, '_bdll'): self._bdll = []
                self._bdll.append((A.name, int(vx), int(vy), np.asarray(h[:24], np.int64), self._bd_lines[:, :, [1, 5]].copy()))
                if len(self._bdll) % 50 == 0:
                    import pickle; pickle.dump(self._bdll, open(os.environ['SR_BDLINELOG'], 'wb'))
            bg, ry, x0row, rc, sc = self.r1_backdrop(A, h, hwA, vx, vy, W, H, dxr, dyr); bh, bw = bg.shape[:2]; mirror_ = False; bdxe_ = None
            tt = np.floor((np.arange(W) - rc) / sc).astype(np.int64)
            if gv and not GPU_CHECK: xs = None; bd = None
            else: xs = np.mod(x0row[:, None] + tt[None, :], bw); bd = bg[ry[:, None], xs]
        if not os.environ.get('SR_NO_PALANIM') and not os.environ.get('SR_NO_BDPALANIM'):   # m258: backdrop palette cycling (bd_live_pal)
            bgl_ = bd_live_pal(A, bg, passes.get(0) or {})
            if bgl_ is not bg:
                bg = bgl_
                if locals().get('bd') is not None and locals().get('xs') is not None: bd = bg[ry[:, None], xs]
        if BDXLOG: BDXLOG.write('%s %d %d %d %.2f %d %d\n' % (A.name, vx, vy, int(np.asarray(x0row).reshape(-1)[H // 2] if np.ndim(x0row) else x0row), float(sc), int(ry[H // 2]), int(rc))); BDXLOG.flush()   # m169 test: backdrop column per frame (snap check)
        tintrow = np.zeros((H, 3), np.int32)
        # Addendum 64: the independent sprite/3D jobs run in parallel (numpy releases the GIL on these 200 KB arrays) while this thread builds the terrain
        _sect('pre'); lowobj_ = self.lower and not os.environ.get('SR_NO_LOWER_OBJ')
        r0b_ = passes.get(0) or {}
        if 'lines' in r0b_:
            ev_ = int(r0b_['lines'][0, 0, 9]); bc_ = int(r0b_['lines'][0, 0, 8]); globals()['BLEND'] = (min(16, ev_ & 31), min(16, (ev_ >> 8) & 31)) if (bc_ >> 8) & 0xF else (16, 0)   # no BG 2nd target: semi-transparent sprites draw opaque
            if os.environ.get('SR_BLEND_FORCE'): globals()['BLEND'] = tuple(int(x_) for x_ in os.environ['SR_BLEND_FORCE'].split(','))   # debug (m313)
            if 'gpucomp' in sys.modules: sys.modules['gpucomp'].BLEND_REF[0] = BLEND
            if os.environ.get('SR_BLENDLOG'): print('BLEND', getattr(self, 'cur_f', -1), hex(bc_), hex(ev_), BLEND, 'lines', sorted({(int(x), int(y)) for x, y in zip(r0b_['lines'][0, :, 8], r0b_['lines'][0, :, 9])})[:6], file=sys.stderr)
        solo2d_ = SOLO and 'w2d' in (passes.get(0) or {}) and not os.environ.get('SR_NO_LAZYJOBS')   # m165: the single emulator's sprite layer replaces the placed one below,
        lazyd3_ = (SOLO and NATIVE3D and NATIVE_USE and 0 in passes and 'w3d' in passes[0] and not self.lower and not os.environ.get('SR_W3CMP')   #  and the native 3D the placed
                   and not os.environ.get('SR_NO_LAZYJOBS'))                                                                                           #  3D (kept as the fallback, made on demand)
        self._hb_zone = A.name   # m170: hud_both's strip rule is Water Palace's only in Rush 1
        f_h = _PP.submit(_jt, 'hud', self.hud_both, passes); f_o = None if solo2d_ else _PP.submit(_jt, 'obj', self.place_view, passes, 'obj'); f_d = (_Lazy if lazyd3_ else _PP.submit)(_jt, 'd3', self.place_view, ({0: passes[0]} if getattr(self, '_r1intro', 0) and 0 in passes else passes), 'd3', (0,))   # Addendum 121: during the Rush 1 intro card only the centre pass's 3D (the side passes' full-screen white quads are whitened anyway)
        f_l3 = _PP.submit(_jt, 'lo3', self.place_view, self.lower, 'd3', (0,)) if self.lower and not getattr(self, '_r1intro', 0) else None
        f_lo = _PP.submit(_jt, 'loobj', self.place_view, self.lower, 'obj', (0,), passes) if lowobj_ and os.environ.get('SR_LOOBJ_OLD') else None
        if os.environ.get('SR_LINEDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_LINEDUMP']) and 'lines' in (passes.get(0) or {}): np.save(os.environ.get('SR_LINEDUMP_OUT', 'lines.npy'), passes[0]['lines']); print('LINEDUMP hdr', [hex(int(x)) for x in h[:12]], 'view', vx, vy, file=sys.stderr)
        if os.environ.get('SR_PALLOG') and 'extpal' in (passes.get(0) or {}): lv0_ = passes[0]['extpal'][0][:len(A.terpal)].astype(np.int32) & 0x7FFF; d0_ = np.flatnonzero(lv0_ != A.terpal[:len(lv0_)]); print('PALLOG', getattr(self, 'cur_f', -1), len(d0_), d0_[:24].tolist(), [int(lv0_[k]) for k in d0_[:6]], file=sys.stderr)
        self._wsurfW = None
        if os.environ.get('SR_BGPALDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_BGPALDUMP']): np.save('/home/claude/runs/bgpal.npy', np.asarray(passes[0]['bgpal'])); np.save('/home/claude/runs/bgpal_file.npy', np.asarray(A.bgpal)); np.save('/home/claude/runs/extpal.npy', np.asarray(passes[0]['extpal'])); np.save('/home/claude/runs/terpal.npy', np.asarray(A.terpal))
        uw_ = []                                                               # Addendum 100: SRA underwater terrain = the live BG palette below the surface (Coral Cave swaps
        r0w_ = passes.get(0) or {}                                             # the palette mid-screen; not a plain tint). [(view rows, 256x3 colours)]
        if GAME == 'ASC' and 'extpal' in r0w_ and not os.environ.get('SR_NO_PALANIM') and not os.environ.get('SR_R1_NOPALANIM'):   # m258 (user: Dead Line's cycling lights static): Rush 1
            n_ = min(256, len(A.terpal))                                       #  animates terrain lights by cycling entries of the BG2/3 extended palette too (Dead Line:
            for e_ in (0, 1):                                                  #  23 entries); the m196 live-palette terrain was only on for Rush Adventure / Colors
                lv_ = r0w_['extpal'][e_][:n_].astype(np.int32) & 0x7FFF; fr_ = np.mean(lv_ != A.terpal[:n_])
                if 0 < fr_ < UW_FRAC: uw_.append((np.ones(H, bool), v.bgr555(lv_.astype(np.uint16)).astype(np.uint8))); break
        if (GAME == 'A3Y' or (GAME == 'BXS' and not os.environ.get('SR_COL_NOUW'))) and 'lines' in r0w_ and 'extpal' in r0w_ and not os.environ.get('SR_NO_WATERLINE'):   # terrain = BG2/3 extended palette (captured at the end of frame) (Addendum 120: Colors too: Aquarium Park underwater palette)
            wy_ = vy + np.arange(H); er_ = row_engine(h, vy, H); n_ = min(256, len(A.terpal))
            if not os.environ.get('SR_NO_PALANIM'):                            # m196 (user: Coral Cave waterfalls stopped): the games animate terrain (waterfalls, lights) by
                for e_ in (0, 1):                                                #  cycling a few entries of the live terrain palette; the terrain was drawn with the ROM palette.
                    lv_ = r0w_['extpal'][e_][:n_].astype(np.int32) & 0x7FFF; fr_ = np.mean(lv_ != A.terpal[:n_])   # A dry engine's live palette (few entries differ) now colours
                    if 0 < fr_ < UW_FRAC: uw_.append((np.ones(H, bool), v.bgr555(lv_.astype(np.uint16)).astype(np.uint8))); break   #  every row first; underwater rows override below
            if os.environ.get('SR_WSYNC_OLD'):
                for e_ in (0, 1):
                    lv_ = r0w_['extpal'][e_][:n_].astype(np.int32) & 0x7FFF
                    if np.mean(lv_ != A.terpal[:n_]) < UW_FRAC: continue             # this engine's (end-of-frame) terrain palette is the stage's own: dry (Addendum 120: 0.5 -> 0.25; Pirates' Island 2 lower area: 34% of the entries)
                    hs_ = r0w_['lines'][e_, :, 12]; ch_ = np.flatnonzero(hs_[1:] != hs_[:-1])
                    rows_ = (wy_ >= (h[3] if e_ == 0 else h[4]) / 256.0 + int(ch_[0]) + 1) if len(ch_) else (er_ == e_)
                    if rows_.any(): uw_.append((rows_, v.bgr555(lv_.astype(np.uint16)).astype(np.uint8)))
            else:                                                              # m198: one surface row per frame (_water_surface, computed before the backdrop)
                Wn_, wpal_ = getattr(self, '_wsframe', (None, None))
                if Wn_ is not None and wpal_ is not None:
                    rows_ = wy_ >= Wn_
                    if rows_.any(): uw_.append((rows_, wpal_))
                elif getattr(self, '_wsfallback', None) is not None:                # underwater with no surface known yet: the old per-screen rule
                    for rr_, pp_ in self._wsfallback: uw_.append((er_ == rr_, pp_))
                self._wsurfW = Wn_
        if os.environ.get('SR_PALSWEEP') and 'extpal' in r0w_ and 'bgpal' in r0w_:   # m258 test: palette entries the game animates (changed between frames) per stage
            ps_ = getattr(self, '_psw', None)
            if ps_ is None or ps_[0] != A.name: ps_ = self._psw = [A.name, None, None, set(), set(), 0]
            ex_ = np.asarray(r0w_['extpal']).astype(np.int32) & 0x7FFF; sp_ = np.asarray(r0w_['bgpal']).astype(np.int32) & 0x7FFF
            if ps_[1] is not None:                                             # (fades / tints change most entries at once: not counted)
                c3_ = np.flatnonzero((ex_ != ps_[1]).any(0)); c4_ = np.flatnonzero((sp_ != ps_[2]).any(0))
                if len(c3_) < 64: ps_[3].update(c3_.tolist())
                if len(c4_) < 64: ps_[4].update(c4_.tolist())
            ps_[1], ps_[2] = ex_, sp_; ps_[5] += 1
            if ps_[5] % 30 == 0:
                n_ = min(256, len(A.terpal)); bdn_ = None if A.bgpal is None else int((sp_[0][:min(256, len(A.bgpal))] != (A.bgpal[:256] & 0x7FFF)).sum())
                print('PSW', getattr(self, 'cur_f', -1), A.name, 'ext-anim', sorted(ps_[3])[:40], len(ps_[3]), 'std-anim', sorted(ps_[4])[:40], len(ps_[4]), 'terdiff', int((ex_[0][:n_] != A.terpal[:n_]).sum()), 'bddiff', bdn_, 'uw', len(uw_), file=sys.stderr)
        if os.environ.get('SR_WSYNCLOG'): self._wsync = [(int(np.argmax(u_[0])) if u_[0].any() and not u_[0].all() else (-1 if not u_[0].any() else 0)) for u_ in uw_]
        uwg_ = bool(uw_) and getattr(A, 'cell_idx', None) is not None and (len(_uw_pals(uw_)) <= 2 if not os.environ.get('SR_UW_ONEPAL') else all(np.array_equal(u_[1], uw_[0][1]) for u_ in uw_)) and not os.environ.get('SR_UW_CPU')   # Addendum 128: two live palettes on the GPU too (user: Colors Aquarium Park underwater fell back to the CPU terrain, +10 ms)   # Addendum 120: one live palette: on the GPU
        if os.environ.get('SR_UWLOG') and uw_: print('UW', getattr(self, 'cur_f', -1), len(uw_), uwg_, [int(u_[0].sum()) for u_ in uw_], file=sys.stderr)
        ter_gpu = gv and not self.want_masks and not os.environ.get('SR_BGDUMP') and not os.environ.get('SR_NO_GPU_TERRAIN') and (not uw_ or uwg_)   # Addendum 64: terrain on the GPU (Colors: squeezed in the shader, Addendum 92)
        if ter_gpu: gp.set_terrain(A, A.cell_rgb, A.cell_mask, A.layers[7], A.layers[8], getattr(A, 'cell_idx', None))
        if (not ter_gpu or GPU_CHECK) and XK != 1.0:                         # Addendum 90: Colors: canvas column c shows world column vx + floor(c * 340 / 256), as the DS's affine BG
            Ww_ = int(W * XK) + 2; xs_ = (np.arange(W) * 340) >> 8
            l8, m8 = A.layer(8, vx, vy, Ww_, H); l7, m7 = A.layer(7, vx, vy, Ww_, H)
            l8, m8, l7, m7 = l8[:, xs_], m8[:, xs_], l7[:, xs_], m7[:, xs_]; l7r, l8r = l7, l8
        elif not ter_gpu or GPU_CHECK: l8, m8 = A.layer(8, vx, vy, W, H); l7, m7 = A.layer(7, vx, vy, W, H); l7r, l8r = l7, l8
        if uw_ and (not ter_gpu or GPU_CHECK):                                 # Addendum 100: recolour terrain rows under the surface through the live palette
            if XK == 1.0: i8_, i7_ = A.layer_idx(8, vx, vy, W, H), A.layer_idx(7, vx, vy, W, H)
            else: i8_, i7_ = A.layer_idx(8, vx, vy, Ww_, H)[:, xs_], A.layer_idx(7, vx, vy, Ww_, H)[:, xs_]   # Addendum 120: Colors (squeezed columns)
            l8 = l8.copy(); l7 = l7.copy()
            for rows_, lut_ in uw_:
                for L_, M_, I_ in ((l8, m8, i8_), (l7, m7, i7_)):
                    sel_ = M_ & rows_[:, None]
                    if sel_.any(): L_[sel_] = lut_[I_[sel_]]
            l7r, l8r = l7, l8
        r0_ = passes.get(0) or next(iter(passes.values()))
        if 'bgpal' in r0_:                                                     # underwater palette tint (Addendum 35), per engine by row
            eng_row = row_engine(h, vy, H)
            wl_ = None                                                         # Addendum 100: water line. Coral Cave switches the BG palette mid-screen (HBlank): the
            if GAME == 'A3Y' and 'lines' in r0_ and os.environ.get('SR_WATER_RECOLOUR'):   # line-12 palette hash changes at the surface. The live palette (end of
                for e_ in (0, 1):                                              # frame) is the one below it. Tint view rows by their world Y vs the surface, not by DS screen.
                    hs_ = r0_['lines'][e_, :, 12]; ch_ = np.flatnonzero(hs_[1:] != hs_[:-1])
                    if len(ch_) and palette_tint(A, r0_['bgpal'][e_]):
                        wl_ = (e_, (h[3] if e_ == 0 else h[4]) / 256.0 + int(ch_[0]) + 1); break
            if GAME == 'ASC' and not os.environ.get('SR_WSYNC_OLD'):              # m198 (user: water line and underwater colours must move together): Rush 1's
                hq_ = getattr(self, '_r1wh', None)                              #  tint went by DS screen (row_engine): the screens' boundary in the view, up to
                if hq_ is None or hq_[0] != A.name: hq_ = self._r1wh = [A.name, [], None, 0]   #  100+ px from the water line. Now one surface row W per frame from the
                hq_[1].append((int(round(h[3] / 256.0)), int(round(h[4] / 256.0)))); del hq_[1][:-3]   #  line itself (DS row + that screen's camera two frames earlier, the
                cm_ = hq_[1][0]                                                 #  m172 rule that places the line): rows below W take the underwater tint.
                wb_ = r0_.get('w2d'); lr_ = _water_line_rows(wb_['ents'] if wb_ else None, int(getattr(self, 'ox', 213)))
                Wr_ = None
                lw1_ = (int(h[23]) >> 16) & 0xFFFF if not os.environ.get('SR_WSYNC_NOLEVEL') else 0   # m201: the level's water row (u16 at 0x0236AB3A)
                if 0 < lw1_ < 0x7000 and (lr_ or hq_[2] is not None): Wr_ = lw1_; hq_[2] = Wr_; hq_[3] = 0
                elif lr_:
                    cs_ = [cm_[eg_] + oy_ + 4 for eg_, oy_, _ in lr_]
                    Wr_ = min(cs_, key=lambda c: abs(c - hq_[2])) if hq_[2] is not None else cs_[0]; hq_[2] = Wr_; hq_[3] = 0
                elif hq_[2] is not None and hq_[3] < 30: Wr_ = hq_[2]; hq_[3] += 1
                dw_ = [palette_tint(A, r0_['bgpal'][e_]) for e_ in (0, 1)]; ew_ = next((e_ for e_ in (0, 1) if dw_[e_]), None)
                if Wr_ is not None and ew_ is not None: wl_ = (ew_, float(Wr_))
                self._wsurfW = Wr_
            if wl_ is None and GAME in SRA_LIKE and getattr(self, '_wsurfW', None) is not None and not os.environ.get('SR_TINT_BYSCREEN'):   # m201 (user: Coral Cave's colours
                dw_ = [palette_tint(A, r0_['bgpal'][e_]) for e_ in (0, 1)]; ew_ = next((e_ for e_ in (0, 1) if dw_[e_]), None)   #  switch before the water): the tint went by
                if ew_ is not None: wl_ = (ew_, float(self._wsurfW))                #  DS screen (up to 130 px above the line); now by the held surface row
            if wl_ is not None:
                eng_row = np.where(vy + np.arange(H) >= wl_[1], wl_[0], 2)   # rows below the surface take that engine's (underwater) palette; rows above: none
            for e in (0, 1):
                d = palette_tint(A, r0_['bgpal'][e]); rows = eng_row == e
                if os.environ.get('SR_PALDUMP') and not os.path.exists(os.environ['SR_PALDUMP'] + str(e)): np.save(os.environ['SR_PALDUMP'] + str(e), r0_['bgpal'][e])
                if os.environ.get('SR_TINTLOG'): lp_ = r0_['bgpal'][e].astype(np.int32) & 0x7FFF; print('TINT', e, d, round(float(np.mean(A.bgpal[:256] == lp_[:len(A.bgpal[:256])])), 3), file=sys.stderr)
                if d:
                    tintrow[rows] = d
                    if bd is not None: bd = apply_tint(bd, rows, d)
                    if (not gv or GPU_CHECK) and not uw_: l7 = apply_tint(l7, rows, d); l8 = apply_tint(l8, rows, d)   # (Addendum 100: not twice under the water line)
        if os.environ.get('SR_D3PASSDUMP') and getattr(self, 'cur_f', -1) == int(os.environ.get('SR_D3PASSDUMP_AT', '-2')):
            from PIL import Image
            Image.fromarray(np.concatenate([np.concatenate([(lambda v: np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], -1).astype(np.uint8))(self.dense(passes[D_], e_, 'd3').astype(np.uint32)) for e_ in (0, 1)], 0) for D_ in sorted(passes)], 1)).save(os.environ['SR_D3PASSDUMP'])
        if os.environ.get('SR_OBJDUMP') and getattr(self, 'cur_f', 0) >= int(os.environ.get('SR_OBJDUMP_FROM', '0')):
            from PIL import Image
            rows_ = []
            for P_, nm_ in ((passes, 'main'), (self.lower or {}, 'lower')):
                for D_ in sorted(P_):
                    rows_.append(np.concatenate([((lambda v: np.stack([(v >> 16) & 255, (v >> 8) & 255, v & 255], -1).astype(np.uint8))(self.dense(P_[D_], e_, 'obj').astype(np.uint32)) if os.environ.get('SR_OBJDUMPC') else np.repeat(np.where(self.dense(P_[D_], e_, 'obj') != 0, 255, 0).astype(np.uint8)[..., None], 3, -1)) for e_ in (0, 1)], 1))
            self._odn = getattr(self, '_odn', 0) + 1; Image.fromarray(np.concatenate(rows_, 0)).save(os.environ['SR_OBJDUMP'].replace('%d', '%05d' % self._odn))
        _sect('layers+tint'); huds = f_h.result()
        if GAME == 'BXS' and SOLO and not os.environ.get('SR_COL_HUDHOLD_OLD'):   # m291 (user video, Aquarium Park: the HUD vanished / sat at its DS place for single frames): on
            n_ = int(huds[0][0].sum()) + int(huds[1][0].sum()); ph_ = getattr(self, '_hudprev', None); cf_ = getattr(self, 'cur_f', -1)   #  some frames the game's
            self._hudheld = False
            if n_ == 0 and ph_ is not None and ph_[0] == A.name and 0 < cf_ - ph_[1] <= 3 and ph_[2] >= 1000: huds = ph_[3]; self._hudheld = True   #  OAM (what the DS shows) lacks the HUD for one
            else: self._hudprev = (A.name, cf_, n_, huds)                         #  frame while its sprite list has it: no HUD mask, so the HUD was left at its DS
                                                                                  #  place or dropped. A HUD that was there one to three frames ago is kept.
        if os.environ.get('SR_HUDDBG'): print('HUDDBG', getattr(self, 'cur_f', -1), [int(huds[e_][0].sum()) for e_ in (0, 1)], int(huds[0][0][26:150, :34].sum()), int(huds[0][0][:26].sum()), 'etop', 0 if h[5] & 0x8000 else 1, [int(np.count_nonzero(self.dref(passes[0], e_, 'obj'))) for e_ in (0, 1)], [int(np.count_nonzero(self.dref(passes[0], e_, 'obj') & 0x40000000)) for e_ in (0, 1)], len((passes.get(0) or {}).get('w2d', {}).get('ents', [])) if (passes.get(0) or {}).get('w2d') is not None else -1, file=sys.stderr)
        if os.environ.get('SR_DECORLOG'): self._dc = getattr(self, '_dc', 0) + 1; print('DECOR', getattr(self, 'cur_f', -1), h[21] // 256 - vy, int(huds[0][2].sum()), int(huds[1][2].sum()), int(huds[0][3].sum()), int(huds[1][3].sum()), file=sys.stderr)
        objv = f_o.result() if f_o is not None else None; d3v = None if lazyd3_ else f_d.result(); _sect('jobs')
        self._solo_noh = None
        if SOLO and 'w2d' in (passes.get(0) or {}):                          # Phase 2: the whole view's sprites from the single pass (delayed to the
            import native2d                                                     #  frame the DS shows them: the list is built one frame before its display)
            q_ = self.__dict__.setdefault('_w2dq', deque(maxlen=4)); q_.append(passes[0]['w2d'])   # (m138: each block carries its own VRAM copy; no shared buffer swap)
            k_ = min(len(q_), 1 + int(os.environ.get('SR_SOLO_SLAG', '1'))); b_ = q_[-k_]
            if os.environ.get('SR_ENTLOG'):
                en_ = b_['ents']; sel_ = (en_['eng'] & 0x101) == 0
                self.__dict__.setdefault('_entlog', []).append((getattr(self, 'cur_f', -1), vx, vy, int(h[2]), int(h[3]), en_['x'][sel_].copy(), en_['y'][sel_].copy(), (en_['a2'][sel_] & 0x3FF).copy(), (int(h[29]) >> 20) & 255, b_.get('lview'), (en_['eng'][sel_] >> 16).copy()))
                if len(self._entlog) % 50 == 0: import pickle; pickle.dump(self._entlog, open(os.environ['SR_ENTLOG'], 'wb'))
            if os.environ.get('SR_ANCHORLOG'):
                vh_ = self.__dict__.setdefault('_vhist', deque(maxlen=8)); vh_.append(tuple(view))
                e_ = b_['ents']; ss_ = (e_['eng'] & 0x101) == 0
                print('ANCH', getattr(self, 'cur_f', -1), list(vh_), [(int(x_), int(y_), int(t_) & 0x3FF) for x_, y_, t_ in zip(e_['x'][ss_], e_['y'][ss_], e_['a2'][ss_])][:60], file=sys.stderr)
            if len(b_['ents']) and not os.environ.get('SR_KEEP_PARKED'):     # m203 (user video, Colors: sprites stuck in the view's top-left / top-right corner):
                en_ = b_['ents']; ox_ = int(getattr(self, 'ox', 213)); cx_, cy_ = (int(h[2]) >> 8, int(h[3]) >> 8) if os.environ.get('SR_PARK_GAMECAM') else (int(vx), int(vy))   #  the game parks unused sprites off the DS screen (m279: the VIEW's move - with the view still and the game camera drifting, every object off the DS screen was 'parked')
                e1_ = (en_['eng'] & 1).astype(np.int32); dx_ = en_['x'].astype(np.int32) - ox_; dy_ = en_['y'].astype(np.int32) - 192 * e1_   #  (e.g. DS x -67 / 445,
                oy_ = (en_['a0'].astype(np.int32) & 0xFF); oxs_ = (en_['a1'].astype(np.int32) & 0x1FF)   # (m205: by the entry's own DS place: OAM y 192-255 = above the screen,
                sh_ = (en_['a0'].astype(np.int32) >> 14) & 3; sz_ = (en_['a1'].astype(np.int32) >> 14) & 3; dbl_ = ((en_['a0'].astype(np.int32) & 0x300) == 0x300).astype(np.int32) + 1   # m207 (user: the Colors
                wt_ = np.array([[8,16,32,64],[16,32,32,64],[8,8,16,32],[8,8,8,8]])[sh_, sz_] * dbl_; ht_ = np.array([[8,16,32,64],[8,8,16,32],[16,32,32,64],[8,8,8,8]])[sh_, sz_] * dbl_   #  multi-kill bonus was cut
                sxx_ = np.where(oxs_ >= 256, oxs_ - 512, oxs_); syy_ = np.where(oy_ >= 192, oy_ - 256, oy_)   #  in half): only sprites wholly off the DS screen count as parked
                off_ = ((sxx_ + wt_ <= 0) | (sxx_ >= 256) | (syy_ + ht_ <= 0) | (syy_ >= 192)) & ((en_['eng'] & 0x100) == 0)   #  y -2): invisible on the DS, in the wide view a
                ph_ = self.__dict__.setdefault('_parkh', {}); nh_ = {}; drop_ = np.zeros(len(en_), bool)   #  sprite that stays put while the camera moves. An entry
                for j_ in np.flatnonzero(off_):                                 #  off the DS screen at the same view place and tile for 20+ frames while the
                    k_ = (int(e1_[j_]), int(en_['a2'][j_]) & 0x3FF, int(en_['x'][j_]), int(en_['y'][j_]))   #  camera moved 24+ px is left out (SR_KEEP_PARKED=1: kept)
                    n0_, c0_ = ph_.get(k_, (0, (cx_, cy_))); nh_[k_] = (n0_ + 1, c0_)
                    if n0_ + 1 >= 20 and abs(cx_ - c0_[0]) + abs(cy_ - c0_[1]) >= 24: drop_[j_] = True
                self._parkh = nh_
                if drop_.any():
                    if os.environ.get('SR_PARKLOG'): print('PARKED', getattr(self, 'cur_f', -1), [(int(en_['x'][j]), int(en_['y'][j]), hex(int(en_['a2'][j]))) for j in np.flatnonzero(drop_)][:16], file=sys.stderr)
                    b_ = dict(b_, ents=en_[~drop_])
            if GAME == 'A3Y' and getattr(self, '_nolr', False) and len(b_['ents']) and not os.environ.get('SR_SOLO_TUTB'):   # m143: Rush Adventure tutorial: Tails' dialog
                en_ = b_['ents'].copy(); fb_ = ((en_['eng'] & 0x101) == 0x101); en_['y'][fb_] -= 192; b_ = dict(b_, ents=en_)   #  box on the bottom screen goes to the view top (six-emulator build: same)
            if GAME == 'ASC' and len(b_['ents']) and not os.environ.get('SR_R1_KEEPSWEEP'):   # m226 (scan, every act start): the boost-gauge sweep (effect object
                en_ = b_['ents']; sw_ = ((en_['eng'] >> 16) == 0x2B40) & ((en_['a2'] & 0xF000) == 0x1000) & ((en_['x'].astype(np.int32) - ox) < 64)   #  0x2B40, palette 1, priority 0, at the gauge (m228: also the boost arrow, tile 87 affine;
                if sw_.any(): b_ = dict(b_, ents=en_[~sw_])                      #  tile 83, 32x8) slides out of the gauge to the screen's left: off the DS screen
                                                                                #  it was drawn in the view's left margin / mid-view. Its DS-visible part is in the
                                                                                #  HUD capture (drawn in the corner with the gauge); the list copies go.
            if GAME == 'ASC' and len(b_['ents']) and not os.environ.get('SR_SOLO_NOINTROHUD'):   # m148: the act-start HUD (palette 1, priority 3 / 2 while it fades in)
                en_ = b_['ents']; a2_ = en_['a2'].astype(np.int32); pr_ = (a2_ >> 10) & 3   #  counts as HUD-class where the HUD sits (else it stayed at its DS place)
                cand_ = ((a2_ >> 12) == 1) & (pr_ != 0) & ((en_['a0'] & 0x2000) == 0)
                if int(np.count_nonzero(((a2_ >> 12) == 1) & (pr_ == 0) & ((en_['a0'] & 0x2000) == 0))) >= 6: cand_[:] = False   # m200: the HUD is up at priority 0: no other palette-1 sprite is HUD
                if cand_.any():
                    cx_ = en_['x'].astype(np.int32) - ox + 8; cy_ = en_['y'].astype(np.int32) + 8; ins_ = cand_ & (cx_ >= 0) & (cx_ < 256) & (cy_ >= 0) & (cy_ < 192)
                    ins_[ins_] = HUD_ZONES[cy_[ins_], cx_[ins_]]
                    if ins_.any(): en_ = en_.copy(); en_['a2'][ins_] = en_['a2'][ins_] & 0xF3FF; b_ = dict(b_, ents=en_)
            if WLINELOG: WLINELOG.write('F %d %d %d %d\n' % (vx, vy, int(round(h[3] / 256.0)), int(round(h[4] / 256.0))))
            if GAME == 'ASC' and not os.environ.get('SR_R1_NOSTRIPX') and (A.name[:2] == 'z2' or os.environ.get('SR_R1_STRIPX_ALL')):   # m170: Water Palace only (user: Altitude Limit zip line extended forever)   # m166: screen-wide sprite strips (water surface) across the whole view;
                ys_ = {0: int(round(h[3] / 256.0)) - vy, 1: int(round(h[4] / 256.0)) - vy} if (A.name[:2] == 'z2' and not os.environ.get('SR_R1_STRIP_DSROW')) else None
                if ys_ is not None:
                    hd_ = getattr(self, '_wlhold', None)
                    if hd_ is None or hd_.get('n') != A.name: hd_ = self._wlhold = {'n': A.name}
                    hs_ = hd_.setdefault('hist', []); fk_ = getattr(self, 'cur_f', None)   # m172 (user: water line displaced when Sonic drops underwater): logged over Water
                    if not hs_ or hs_[-1][0] != fk_: hs_.append((fk_, int(round(h[3] / 256.0)), int(round(h[4] / 256.0)))); del hs_[:-3]   # Palace 2, the line's row is the
                    if len(hs_) >= 3 and not os.environ.get('SR_R1_WLCAM0'):          # camera two frames earlier (and the bottom engine's row already counts its
                        ys_ = {0: hs_[-3][1] - vy, 1: hs_[-3][2] - vy - 192}          # screen's 192): world row stable in 1335 of 1337 frames (was 1221)
                    else: ys_['hold'] = hd_; ys_['vy'] = vy                             # (m171's nearest-place rule only until the history is there)   # m167: Water Palace's
                b_ = _extend_strips(b_, W, ox, ys_)                                #  line at its world row (the water surface), not at its DS-screen row
            if GAME == 'ASC' and not os.environ.get('SR_R1_BANKDRAW'):           # m167 (user: the cloud bank left invisible sprites that hide other layers): the bank's
                bpe_ = {e_: set(self._wmkf.get(('pal', e_)) or ()) for e_ in (0, 1)} if hasattr(self, '_wmkf') else {}   #  rows at their DS place covered the sprites
                if any(bpe_.values()):                                         #  behind them (one pixel per sprite layer), and removing the bank afterwards left
                    en_ = b_['ents']; drop_ = np.zeros(len(en_), bool)         #  holes there; the bank rows are left out of this layer (the bank is drawn at
                    rows_ = _strip_rows(en_, ox)                               #  the view's bottom from the DS screen, as before)
                    if not os.environ.get('SR_R1_BANKSTRICT'):                  # m171 (user: the glider / parachute broken while it moves): a bank row cut by the DS
                        import native2d as _n2b; szb_ = _n2b.sizes_of(en_['a0'], en_['a1'])   #  screen's edge (fewer than 8 / not edge to edge) stayed in the layer at its
                        kb_ = (en_['y'].astype(np.int64) << 32) | (szb_[:, 0].astype(np.int64) << 20) | (szb_[:, 1].astype(np.int64) << 8) | ((en_['a2'].astype(np.int64) >> 12) << 1) | (en_['eng'].astype(np.int64) & 1)   #  DS place, mid-view,
                        for k_ in np.unique(kb_):                              #  over the glider (prio 0 over 2): rows of >= 3 same tiles at one line count too
                            ix_ = np.flatnonzero(kb_ == k_)
                            if len(ix_) >= 3 and int(szb_[ix_[0], 0]) >= 32: rows_.append(ix_)
                    if os.environ.get('SR_BANKDBG'): print('BANKDBG', getattr(self, 'cur_f', -1), {k: sorted(v) for k, v in bpe_.items()}, [(int(en_['y'][r[0]]), int(en_['a2'][r[0]]) >> 12, int(en_['eng'][r[0]]) & 1, len(r)) for r in rows_], file=sys.stderr)
                    for r_ in rows_:
                        if int(en_['a2'][r_[0]]) >> 12 in bpe_.get(int(en_['eng'][r_[0]]) & 1, ()) and ((((int(en_['a0'][r_[0]]) & 0xFF) if (int(en_['a0'][r_[0]]) & 0xFF) < 192 else (int(en_['a0'][r_[0]]) & 0xFF) - 256) >= 48 if not os.environ.get('SR_R1_BANKCAMROW') else (int(en_['y'][r_[0]]) - (int(round((h[3] if (int(en_['eng'][r_[0]]) & 1) == 0 else h[4]) / 256.0)) - vy)) >= 48) or os.environ.get('SR_R1_BANKDROP_ANYROW')): drop_[r_] = True   # m200: the row on its DS screen from the sprite itself (OAM y), not from the camera (they disagree when the screens are apart: the bank stayed mid-view)   # m171: the bank lies in the lower half of its own DS screen (row - that engine's camera place); a zip-line rail higher up stays (a zip-line rail at the top was dropped: user's missing / endless zip line)
                    bt_ = self.__dict__.setdefault('_banktiles', {})            # m216 (sweep / user: a cloud-bank piece left mid-view): the bank's tiles past the
                    if bt_.get('n') != A.name: bt_.clear(); bt_['n'] = A.name; bt_['t'] = set()   #  DS screen's edge (invisible on the DS) were drawn at their place in the
                    if drop_.any(): bt_['t'] |= set(int(t) for t in (en_['a2'][drop_] & 0xF3FF))   #  wide view (rows of 2 there, under the 3-tile row rule). Tiles seen in
                    if bt_['t'] and not os.environ.get('SR_R1_BANKEDGE'):       #  bank rows, wholly off the DS screen, are left out too (SR_R1_BANKEDGE=1: kept)
                        oxs_ = en_['a1'].astype(np.int32) & 0x1FF; oxs_ = np.where(oxs_ >= 256, oxs_ - 512, oxs_)
                        import native2d as _n2c; wb2_ = _n2c.sizes_of(en_['a0'], en_['a1'])[:, 0] * (((en_['a0'] & 0x300) == 0x300).astype(np.int32) + 1)
                        off_ = ((oxs_ >= 256) | (oxs_ + wb2_ <= 0)) & np.isin((en_['a2'] & 0xF3FF).astype(np.int64), list(bt_['t'])) & ((en_['eng'] & 0x100) == 0)
                        if not os.environ.get('SR_R1_BANKHYST_OLD'): off_ &= np.array([(int(a_) >> 12) in bpe_.get(int(g_) & 1, ()) for a_, g_ in zip(en_['a2'], en_['eng'])], bool) if len(en_) else off_   # m236: tiles of the current bank palettes only
                        if os.environ.get('SR_BANKDBG') and off_.any(): print('BANKEDGE', getattr(self, 'cur_f', -1), int(off_.sum()), file=sys.stderr)
                        drop_ |= off_
                    if drop_.any(): b_ = dict(b_, ents=en_[~drop_])
            if GAME == 'ASC' and not os.environ.get('SR_R1_KEEPBCOPY'):         # m171 (user: Altitude Limit fans duplicated / broken up when Sonic moves fast): objects
                en_ = b_['ents']; e1_ = np.flatnonzero((en_['eng'] & 1) == 1)    #  on both DS screens come once per engine; the two copies sit at one place in the
                if len(e1_):                                                     #  view, but at speed the bottom engine's copy can be placed with the other screen's
                    e0_ = np.flatnonzero((en_['eng'] & 1) == 0)                  #  camera (a few to tens of px off): a second, shifted fan. A bottom-engine entry
                    if len(e0_):                                                 #  with the same tile / palette / size / shape on the top engine within 48 px is
                        k_ = lambda ix: (en_['a2'][ix].astype(np.int64) << 20) | ((en_['a1'][ix].astype(np.int64) >> 14) << 16) | ((en_['a0'][ix].astype(np.int64) >> 8) & 0xFF3F)   #  left out (the top engine's copy is drawn)
                        k0_ = k_(e0_); k1_ = k_(e1_); drop_ = np.zeros(len(en_), bool)
                        for j_, kk_ in zip(e1_, k1_):
                            m_ = e0_[k0_ == kk_]
                            if len(m_) and (np.abs(en_['x'][m_] - en_['x'][j_]) + np.abs(en_['y'][m_] - en_['y'][j_])).min() <= 48: drop_[j_] = True
                        if not os.environ.get('SR_R1_KEEPBONLY'):                # m180 (user: Huge Crisis crane drawn twice while it carries Sonic): a 3D gimmick
                            bo_ = ((en_['eng'] & 0x101) == 1) & ~drop_           #  (crane, glider, hand, rope, slide, table, wheel) is a 3D model on the 3D engine
                            bo_[e1_[[len(e0_[k0_ == kk_]) > 0 for kk_ in k1_]]] = False   #  (A) and a 2D stand-in on the other screen's engine (B) only; both engines
                            if bo_.any() and ((en_['eng'][bo_] >> 16) == 0x2B40).any(): bo_[:] = False   #  (not on the act-start / respawn banner frames: the white card's name row is an engine-B-only 20.12-cell row)
                            cv_ = getattr(self, '_d3cov8', None)                 # m261 (user: Water Palace fan poles cut off): only where the view draws 3D. A stand-in
                            if bo_.any() and cv_ is not None and not os.environ.get('SR_R1_BONLYALL'):   #  with no 3D under it is the only picture of that part (the pole /
                                arow_ = int(h[3] / 256.0) - vy; etB_ = -1; bxr_ = (0, int(h[4] / 256.0) - vy)   # m263: engine A's (3D) DS screen rows in the view (h[3]; engine B: h[4])
                                for j_ in np.flatnonzero(bo_):                   #  upper fan on the other DS screen are not in the 3D list): kept. >= 25 % of its box on
                                    a0j_ = int(en_['a0'][j_]); a1j_ = int(en_['a1'][j_]); ww_, hh_ = OBJ_WH[(a0j_ >> 14) & 3][(a1j_ >> 14) & 3]   #  3D blocks (8 px, the
                                    if (a0j_ & 0x300) == 0x300: ww_, hh_ = 2 * ww_, 2 * hh_   #  previous frame's 3D) = a stand-in of drawn 3D: left out as before
                                    x0j_ = int(en_['x'][j_]); y0j_ = int(en_['y'][j_])
                                    bx0_, by0_ = max(0, x0j_ // 8), max(0, y0j_ // 8); bx1_, by1_ = min(cv_.shape[1], (x0j_ + ww_ + 7) // 8), min(cv_.shape[0], (y0j_ + hh_ + 7) // 8)
                                    on3_ = not (bx1_ <= bx0_ or by1_ <= by0_ or cv_[by0_:by1_, bx0_:bx1_].mean() < 0.25)
                                    cyj_ = y0j_ + hh_ // 2; inB_ = not (arow_ <= cyj_ < arow_ + 192)   # m263: not on the rows of the 3D engine's (A) DS screen
                                    if os.environ.get('SR_R1_BONLYDBG'): print('BONLYDBG', getattr(self, 'cur_f', -1), x0j_, y0j_, ww_, hh_, 'on3D', on3_, 'inB', inB_, 'Brect', bxr_, 'cams', int(h[3] / 256.0) - vy, int(h[4] / 256.0) - vy, 'etB', etB_, file=sys.stderr)
                                    if not on3_ and (inB_ or os.environ.get('SR_R1_BONLY261')): bo_[j_] = False   # (m263, user: Leaf Storm vine doubled since m261: a stand-in on the 3D
                                                                                                                    #  screen's rows is a stale entry - there the DS shows that screen's 3D, never engine B - dropped as before m261)
                            if os.environ.get('SR_R1_BONLYLOG') and bo_.any(): print('BONLY', getattr(self, 'cur_f', -1), int(bo_.sum()), sorted({int(v_) >> 12 for v_ in en_['a2'][bo_]}), sorted({hex(int(v_) >> 16) for v_ in en_['eng'][bo_]}), sorted({int(v_) for v_ in en_['y'][bo_]})[:6], file=sys.stderr)   #  see the whole view, so a bottom-engine world sprite with
                            drop_ |= bo_                                         #  no top-engine copy of its tile (any place) is such a stand-in: left out
                        if drop_.any(): b_ = dict(b_, ents=en_[~drop_])
            if os.environ.get('SR_ENTRECT'):                                     # m264 debug: entries inside a view rect x0:y0:x1:y1
                rx0_, ry0_, rx1_, ry1_ = map(int, os.environ['SR_ENTRECT'].split(':')); en0_ = b_['ents']
                m_ = (en0_['x'] >= rx0_) & (en0_['x'] < rx1_) & (en0_['y'] >= ry0_) & (en0_['y'] < ry1_)
                print('ENTRECT', getattr(self, 'cur_f', -1), int(m_.sum()), 'objs', sorted({hex((int(e_['aff'][1]) & 0xFFFF) << 16 | (int(e_['aff'][0]) & 0xFFFF)) for e_ in en0_[m_]})[:8], 'camA', int(h[3] / 256.0) - vy, 'camB', int(h[4] / 256.0) - vy, 'camX', int(h[2] / 256.0) - vx, 'h5', hex(int(h[5])), [(int(e_['x']), int(e_['y']), hex(int(e_['a2'])), hex(int(e_['a0'])), hex(int(e_['a1'])), hex(int(e_['eng']) >> 16) + '/' + hex(int(e_['eng']) & 0xFFFF), hex((int(e_['aff'][1]) & 0xFFFF) << 16 | (int(e_['aff'][0]) & 0xFFFF))) for e_ in en0_[m_][:int(os.environ.get('SR_ENTRECTN', '14'))]], file=sys.stderr)
            if os.environ.get('SR_ENTROWS'):                                     # debug: entries per view row band (y0:y1)
                y0e_, y1e_ = map(int, os.environ['SR_ENTROWS'].split(':')); en0_ = b_['ents']; m_ = (en0_['y'] >= y0e_) & (en0_['y'] < y1e_)
                import collections as _co; c_ = _co.Counter((int(e_['y']), int(e_['eng']) & 1) for e_ in en0_[m_])
                print('ENTROWS', getattr(self, 'cur_f', -1), int(m_.sum()), sorted([k_ for k_, n_ in c_.items() if n_ >= 6]), file=sys.stderr)
                for (yy_, eg_), n_ in c_.items():
                    if n_ >= 6:
                        sel_ = en0_[m_][(en0_[m_]['y'] == yy_) & ((en0_[m_]['eng'] & 1) == eg_)]; xs_ = np.sort(sel_['x'])
                        print('ENTROW', yy_, eg_, n_, xs_[:5].tolist(), xs_[-3:].tolist(), sorted({hex(int(a_)) for a_ in sel_['a0']})[:3], sorted({hex(int(a_)) for a_ in sel_['a1']})[:3], sorted({int(a_) & 0x3FF for a_ in sel_['a2']})[:6], 'ox', ox, file=sys.stderr)
            if GAME == 'BXS' and not os.environ.get('SR_SOLO_COLB'): b_ = dict(b_, ents=b_['ents'][(b_['ents']['eng'] & 1) == 0])   # Colors stages: the bottom engine's entries are screen-fixed overlays the six-worker build drops (identical in every pass)
            if GAME == 'A3Y' and len(b_['ents']) and not os.environ.get('SR_SRA_BOLD'):   # m196 (user: Coral Cave water line floating under water): the capture places engine B's
                en_ = b_['ents']; dB_ = int(round(h[4] / 256.0)) - vy - 192            #  world sprites 192 px below engine A's (the DS screens stacked), but the game can
                if abs(dB_) < 1024:                                             #  show the two screens apart / swapped (Coral Cave: B 272 px above A). Placed by
                    sb_ = ((en_['eng'] & 0x101) == 1)                                   #  engine B's own camera now (screen-fixed entries keep their place).
                    if sb_.any(): en_ = en_.copy(); en_['y'][sb_] += dB_; b_ = dict(b_, ents=en_)
            if GAME == 'ASC' and len(b_['ents']) and not os.environ.get('SR_R1_KEEPHUDOVER'):   # m200 (user: stray pieces near the top left in Altitude Limit): HUD sprites
                en_ = b_['ents']; a2_ = en_['a2'].astype(np.int32)                       #  the game places partly left of its DS screen (the ring-counter bar at DS x -4)
                hc_ = ((a2_ >> 12) == 1) & (((a2_ >> 10) & 3) == 0) & ((en_['a0'] & 0x2000) == 0) & ((en_['eng'] & 1) == 0)
                ov_ = hc_ & (en_['x'] < ox) & (en_['x'] > ox - 64) & (en_['y'] < 192)   #  were removed only inside the DS screen: the overhang stayed. Such entries go
                if ov_.any(): b_ = dict(b_, ents=en_[~ov_])                              #  (the HUD itself is drawn in the view's corner)
            self._col_entstrip = False
            if os.environ.get('SR_COLWLDBG') and GAME == 'BXS':
                en9_ = b_['ents']; c9_ = np.flatnonzero(((en9_['a0'] >> 14) == 1) & (((en9_['a1'] >> 14) & 3) <= 1))
                print('WLALL', getattr(self, 'cur_f', -1), vy, vx, XK, ox, [(int(en9_['eng'][j]), int(en9_['x'][j]), int(en9_['y'][j]), int(en9_['a2'][j]) & 0x3FF, int(en9_['a0'][j]) & 0xFF) for j in c9_], getattr(self, '_wsurfW', None), file=sys.stderr)
            if GAME == 'BXS' and SOLO and len(b_['ents']) >= 8 and not os.environ.get('SR_COL_HUDSTRIP'):   # m261 (user: Colors water line drawn again ~100 px under the
                en_ = b_['ents']; c_ = np.flatnonzero(((en_['eng'] & 1) == 0) & ((en_['a0'] >> 14) == 1) & (((en_['a1'] >> 14) & 3) <= 1))   #  water, Aquarium Park): the list holds the line as a
                if len(c_) >= 8:                                                     #  world-placed row of 16x8 / 32x8 tiles laid every 24 px (overlapping: not the edge-to-edge
                    pcs_ = []                                                         #  strip rule) that the game builds for its DS screen only (left part missing as the camera
                    for y1_ in np.unique(en_['y'][c_]):                               #  moves), at times in two pieces from consecutive frames (fast vertical camera: up to ~10 px
                        ix_ = c_[en_['y'][c_] == y1_]; ix_ = ix_[np.argsort(en_['x'][ix_], kind='stable')]   #  apart, the right piece one frame behind). Pieces that continue each
                        if len(ix_) >= 3: pcs_.append([int(y1_), ix_, int(en_['x'][ix_[0]]), int(en_['x'][ix_[-1]])])   #  other (gap of one step, <= 16 px apart) are one line on the
                    if os.environ.get('SR_COLWLDBG'): print('WLDBG', getattr(self, 'cur_f', -1), len(c_), [(q_[0], len(q_[1]), q_[2], q_[3]) for q_ in pcs_], file=sys.stderr)
                    pcs_.sort(key=lambda q_: q_[2]); chains_ = []                     #  leftmost (newest) piece's row; with a steady step over >= 256 px it is extended to both view
                    for q_ in pcs_:                                                   #  edges with the game's own tiles, and the DS-screen strip copy (Addendum 121, placed by the
                        for ch_ in chains_:                                           #  screen camera the row was not built with: the second line ~100 px under the water) is not
                            lq_ = ch_[-1]                                             #  drawn / erased
                            if abs(q_[0] - lq_[0]) <= 16 and 8 <= q_[2] - lq_[3] <= 40: ch_.append(q_); break
                            if abs(q_[0] - lq_[0]) <= 2 and q_[2] - lq_[3] < 8: ch_.append(q_); break
                        else: chains_.append([q_])
                    chains_.sort(key=lambda ch_: -sum(len(q_[1]) for q_ in ch_))
                    for ch_ in chains_:
                        o_ = np.concatenate([q_[1] for q_ in ch_]); y0c_ = ch_[0][0]
                        o_ = o_[np.argsort(en_['x'][o_], kind='stable')]; xs_ = en_['x'][o_].astype(np.int64)
                        dd_ = np.diff(xs_); dd_ = dd_[dd_ > 0]
                        if len(o_) < 8 or len(dd_) < 6: continue
                        st_ = int(np.median(dd_))
                        if st_ < 8 or st_ > 32 or np.mean(np.abs(dd_ - st_) <= 8) < 0.8 or int(xs_[-1] - xs_[0]) < 256: continue
                        self._col_entstrip = True
                        if os.environ.get('SR_COL_WLNOEXT'): break
                        en_ = en_.copy(); en_['y'][o_] = y0c_                         # (pieces onto one row)
                        P_ = st_ * 2; add_ = []                                       # (tiles alternate: copy the row by two steps)
                        x0_, x1_ = int(xs_[0]), int(xs_[-1])
                        pl_ = o_[xs_ < x0_ + P_]; m_ = 1
                        while x0_ - P_ * m_ + P_ > -40 and m_ < 64:
                            cp_ = en_[pl_].copy(); cp_['x'] -= P_ * m_; add_.append(cp_[cp_['x'] > -40]); m_ += 1
                        pr_ = o_[xs_ > x1_ - P_]; m_ = 1
                        while x1_ + P_ * m_ - P_ < W + 8 and m_ < 64:
                            cp_ = en_[pr_].copy(); cp_['x'] += P_ * m_; add_.append(cp_[cp_['x'] < W + 8]); m_ += 1
                        add_ = [q_ for q_ in add_ if len(q_)]
                        b_ = dict(b_, ents=np.concatenate([en_] + add_) if add_ else en_)
                        if os.environ.get('SR_COLWLLOG'): print('COLWL', getattr(self, 'cur_f', -1), y0c_, len(ch_), st_, x0_, x1_, sum(len(q_) for q_ in add_), file=sys.stderr)
                        break
            if GAME == 'BXS' and SOLO and len(b_['ents']) and not os.environ.get('SR_COL_STACK_OLD'):   # m291 (user video: single-frame junk - an item-box sized block of
                en_ = b_['ents']; ex_ = en_['x'].astype(np.int32); ey_ = en_['y'].astype(np.int32)   #  wrong tiles mid-view, bits of a waterfall): on the frames where the
                if len(en_) <= 2048:                                                   #  game's OAM lacks the HUD its list also holds runs of dozens of entries at
                    nm_ = (np.abs(ex_[:, None] - ex_[None, :]) <= 4) & (np.abs(ey_[:, None] - ey_[None, :]) <= 4); nb_ = nm_.sum(1)   #  one place with consecutive tiles (a tile sweep,
                    th_ = 6 if getattr(self, '_hudheld', False) else int(os.environ.get('SR_COL_STACK', '12'))   #  not an object): entries with 12 or more others within 4 px, of 12 or
                    big_ = nb_ >= th_; tl_ = en_['a2'].astype(np.int32) & 0x3FF               #  more different tiles, are not drawn (6 on a frame whose HUD is held);
                    for j_ in np.flatnonzero(big_):                                       #  a burst of one particle tile (Starlight Carnival: 32 copies) is drawn
                        if len(np.unique(tl_[nm_[j_]])) < th_: big_[j_] = False
                else: big_ = np.zeros(len(en_), bool)
                if big_.any():
                    if os.environ.get('SR_COLJDUMP'): np.savez(os.environ['SR_COLJDUMP'] + '_%d.npz' % getattr(self, 'cur_f', -1), en=en_, big=big_)
                    if os.environ.get('SR_COLWLLOG'): print('COLJUNK', getattr(self, 'cur_f', -1), int(big_.sum()), len(en_), file=sys.stderr)
                    b_ = dict(b_, ents=en_[~big_])
            if GAME == 'BXS' and SOLO and not os.environ.get('SR_COL_WLHOLD_OLD'):   # m291 (user video, Aquarium Park: the water line vanished while the surface was still
                en_ = b_['ents']; c_ = np.flatnonzero(((en_['eng'] & 1) == 0) & ((en_['a0'] >> 14) == 1) & (((en_['a1'] >> 14) & 3) == 1))   #  in view): the game lists its line
                yv_, yn_ = np.unique(en_['y'][c_], return_counts=True) if len(c_) else (np.zeros(0), np.zeros(0))   #  (32x8 pieces, two alternating tiles, laid from its DS
                wW_ = getattr(self, '_wsurfW', None)                                    #  screen's left edge) only while the surface is on its own DS screen; once the
                if len(yn_) and yn_.max() >= 8:                                         #  camera drops below it the DS shows the line on the other screen and the list
                    ix_ = c_[en_['y'][c_] == yv_[int(yn_.argmax())]]; ix_ = ix_[np.argsort(en_['x'][ix_], kind='stable')]   #  is empty, but the 16:9 view still shows the surface
                    self._colwl = (A.name, en_[ix_[:2]].copy())                         #  (~45 rows). The last pieces seen are kept; with none listed and the level's
                elif wW_ is not None and getattr(self, '_colwl', None) is not None and self._colwl[0] == A.name:   #  water row inside the view they are laid across the
                    t_ = int(round(wW_ - vy)) - int(os.environ.get('SR_WSYNC_OFS', '4'))   #  view at that row (the game's phase: from the DS screen's left edge)
                    if -8 < t_ < H:
                        p2_ = self._colwl[1]; k0_ = -((ox + 40) // 32); ad_ = []
                        for k_ in range(k0_, (W - ox) // 32 + 2):
                            q_ = p2_[k_ % len(p2_): k_ % len(p2_) + 1].copy(); q_['x'] = ox + 32 * k_; q_['y'] = t_; ad_.append(q_)
                        b_ = dict(b_, ents=np.concatenate([en_] + ad_))
                        if os.environ.get('SR_COLWLLOG'): print('COLWLHOLD', getattr(self, 'cur_f', -1), t_, len(ad_), file=sys.stderr)
            if GAME in SRA_LIKE and not os.environ.get('SR_SRA_NOSTRIPX'): wW_ = getattr(self, '_wsurfW', None); b_ = _extend_strips(b_, W, int(getattr(self, 'ox', 213)), target=(int(round(wW_ - vy)) - int(os.environ.get('SR_WSYNC_OFS', '4')) if wW_ is not None else None), scrcam={0: int(round(h[3] / 256.0)) - vy, 1: int(round(h[4] / 256.0)) - vy})   # m196: Rush Adventure water surface lines across the view (as Rush 1's Water Palace)
            if os.environ.get("SR_BANNER_ANY"): b_ = _extend_banners(b_, int(getattr(self, 'ox', 213)), W)   # m194: results-screen bars to the view's width (m215: off - the results are two-screen since m195; it widened the Rush Adventure tutorial dialog text and moved Tails into the HUD corner)
            if GAME == 'A3Y' and len(b_['ents']) and not os.environ.get('SR_SRA_NOHUDIDS'): huds = self.sra_hud_ids(native2d, b_, huds, A.name, ox)   # m213: HUD past the DS's 128 sprites
            if os.environ.get('SR_DRAWLOG'):   # debug (m218): every entry drawn into the view this frame, with the camera
                dl_ = self.__dict__.setdefault('_drawlog', []); dl_.append((getattr(self, 'cur_f', -1), vx, vy, int(h[2]), int(h[3]), b_['ents'].copy()))
                if len(dl_) % 25 == 0: import pickle; pickle.dump(dl_, open(os.environ['SR_DRAWLOG'], 'wb'))
            b_ = self._drop_box_sprites(native2d, b_)
            objv, st_ = native2d.draw(b_, W, H, skip_hud=False, hud={'A3Y': (0, 2, False), 'BXS': (0, 3, False)}.get(GAME, (1, 1, True)), mark_hud=True)
            objv = self._objpal2(native2d, b_, objv, W, H, h, vy)
            self._sprblk = dict(b_, f=getattr(self, 'cur_f', -1))              # m293: the drawn sprite block (the art renderer draws the same list; b_ is reused below)
            if os.environ.get('SR_ARTDUMP') and GAME == 'BXS':                  # m292 debug: the sprite list at art resolution
                oa_ = native2d.draw_art(b_, int(np.ceil(W * XK)), H, int(round(XK * 256)), 0)
                if oa_ is not None and getattr(self, 'cur_f', 0) % int(os.environ.get('SR_ARTDUMP_EVERY', '10')) == 0:
                    from PIL import Image as _I; c_ = np.stack([oa_ & 255, (oa_ >> 8) & 255, (oa_ >> 16) & 255], -1).astype(np.uint8); c_[(oa_ >> 31) == 0] = (0, 128, 0)
                    _I.fromarray(c_).save(os.path.join(os.environ['SR_ARTDUMP'], 'spr%05d.png' % getattr(self, "cur_f", 0)))
            if os.environ.get('SR_HUDSCAN'): self._objv0 = objv.copy(); self._ents_scan = b_['ents'].copy()   # m226 scan
            if os.environ.get('SR_ENTDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_ENTDUMP']): np.save('/home/claude/runs/ents.npy', b_['ents'])
            if os.environ.get('SR_W2DDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_W2DDUMP'].split(':')[0]): import pickle; pickle.dump({k_: v_ for k_, v_ in b_.items()}, open(os.environ['SR_W2DDUMP'].split(':')[1], 'wb'))   # m267 debug: the drawn block
            self._p2blk = (b_, W, H)                                         # m193: the drawn list (the Super step completes the aura per sprite object)
            self._solo_noh = None if os.environ.get('SR_SOLO_HOLES') else self.solo_no_hud(native2d, b_, huds, W, H, ox)   # m142: the layer without the HUD's own sprites (what is under the DS HUD's place)   # Rush Adventure / Colors: centre-camera capture (screen-fixed sprites and the HUD where the centre worker has them; compose removes the HUD copy as before)
        if self.lower and f_l3 is not None:
            lo3 = f_l3.result(); nz_ = np.nonzero(lo3[192:])
            if len(nz_[0]) and (lo3[192:][nz_] == d3v[:-192][nz_]).mean() > 0.5: lo3[:] = 0   # screen-fixed 3D (results Sonic) drawn by both bands: keep one (Addendum 44)
            if os.environ.get('SR_D3SPLIT') and getattr(self, 'cur_f', -1) == int(os.environ['SR_D3SPLIT']):
                from PIL import Image; Image.fromarray(np.concatenate([(((d3v >> 24) & 31) > 0), (((lo3 >> 24) & 31) > 0)], 1).astype(np.uint8) * 255).save(os.environ.get('SR_D3SPLIT_OUT', 'd3split.png')); np.save(os.environ.get('SR_D3SPLIT_OUT', 'd3split.png') + '.npy', np.stack([d3v, lo3, objv])); (Image.fromarray(np.asarray(passes[0]['rgb']).reshape(-1, 256, 3)[:384].astype(np.uint8)).save(os.environ.get('SR_D3SPLIT_OUT', 'd3split.png') + '.real.png') if 'rgb' in passes[0] else None); print('D3SPLITPOS', [int(x) for x in passes[0]['hdr'][2:5]], int(passes[0]['hdr'][20]) // 256, int(passes[0]['hdr'][21]) // 256, int(passes[0]['hdr'][5]), file=sys.stderr); print('D3SPLIT bldcnt', sorted({hex(int(x)) for x in passes[0]['lines'][0, :, 8]}) if 'lines' in passes[0] else None, 'hdr27', [r['hdr'][27] for r in passes.values()], [r['hdr'][27] for r in self.lower.values()], 'view', view, file=sys.stderr)
            d3v = d3v + lo3          # 3D of the lower half (engine A drew it in the A-bottom workers)
            if os.environ.get('SR_SEAM3DLOG'):
                sr_ = 192 + int(r0b_['hdr'][27]) if r0b_ else 192
                if 1 <= sr_ < H:
                    op_ = ((d3v >> 24) & 31) > 0; a_ = op_[sr_ - 1]; b_ = op_[sr_]
                    if a_.any() or b_.any(): print('SEAM3D', getattr(self, 'cur_f', -1), sr_, int(a_.sum()), int(b_.sum()), int((a_ ^ b_).sum()), file=sys.stderr)
            if H > 194 and not os.environ.get('SR_NO_SEAMFIX'):                # Addendum 112: each band's 3D is clipped at its screen edge; the rasteriser marks the clipped
                au_ = (d3v[189:195] >> 24) & 31                                     # edge (anti-aliased outline pixels, half alpha, dark) on the last row of the upper band
                for r_, src_ in ((2, 1), (3, 4)):                                   # (view row 191) and the first of the lower (192): a dark stripe across the player. Where
                    bad_ = (au_[r_] < 31) & (au_[src_] == 31) & (au_[2 * r_ - src_] == 31 if 0 <= 2 * r_ - src_ < 6 else True)   # both neighbours are solid, take
                    bad_ |= (au_[r_] == 31) & (au_[src_] == 31) & ((d3v[189 + r_] & 0xFFFFFF) == 0x4D0C0C)   # the neighbour's pixel (outline colour 12,12,77 too)
                    if bad_.any(): d3v[189 + r_] = np.where(bad_, d3v[189 + src_], d3v[189 + r_]); au_ = (d3v[189:195] >> 24) & 31
        _sect('lower3d')
        n3st_ = {'on': False}; self._d3a = None
        if self._art_n3 is not None:                                          # m293: art mode - the 3D is drawn in art geometry (no 1x readback); the DS-shaped
            self.native3d_last = passes[0]['w3d']; n3st_ = {'on': True, 'shift': (0, 0), 'rec': None, 'drop': None, 'fn': None, 'poly': bool(_stage_poly_super(passes[0])), 'art': True}
            d3pre_ = None
        elif NATIVE3D and 0 in passes and 'w3d' in passes[0] and not _n3fail(None):   # Addendum 135: native 3D, the centre worker's whole list drawn once for the view
            hi_async_ = NATIVE_USE and NATIVE_SCALE > 1 and not os.environ.get('SR_W3CMP') and not os.environ.get('SR_N3_SYNC') and not SOLO   # m132: no 1x readback (no CPU/GPU stall):
            w3t_ = _super_trail(passes[0]); spp_ = _stage_poly_super(passes[0]); pk_ = (id(w3t_), W, H, NATIVE_SCALE if NATIVE_USE else 1, self.ox, int(passes[0]['hdr'][27]), spp_)
            try:
                if getattr(N3MOD_, 'PEND', [None])[0] == pk_ and not hi_async_: nd3_ = N3MOD_.fetch(W, H)   # m164: started at the top of compose (GPU overlapped the CPU work)
                else: nd3_ = N3MOD_.render(w3t_, W, H, NATIVE_SCALE if NATIVE_USE else 1, self.ox, int(passes[0]['hdr'][27]), flags=(2 if hi_async_ else 0) | spp_)   #  compose keeps the
            except Exception as e_: _n3fail(e_); nd3_ = d3v if d3v is not None else f_d.result()                                      #  workers' 1x 3D (same list, same place)
            if nd3_ is None: nd3_ = d3v if d3v is not None else f_d.result()
            self.native3d_last = passes[0]['w3d']; n3st_ = {'on': NATIVE_USE and NATIVE_SCALE > 1, 'shift': (0, 0), 'rec': None, 'drop': None, 'fn': None}
            n3st_['poly'] = bool(spp_) and NATIVE_USE and nd3_ is not d3v
            if os.environ.get('SR_W3CMP'):
                os.makedirs(os.environ['SR_W3CMP'], exist_ok=True); np.savez_compressed(os.path.join(os.environ['SR_W3CMP'], 'f%05d.npz' % getattr(self, 'cur_f', 0)), ds=d3v, nat=nd3_, hdr=np.array(h))
            if NATIVE_USE: d3v = nd3_
            if n3st_['on']: d3pre_ = d3v.copy()
            _sect('native3d')
        if d3v is None: d3v = f_d.result()                                     # m165: the placed 3D when the native layer was not used
        if n3st_.get('art'): d3pre_ = d3v.copy()                               # m293: (the Super step's change mask, on the worker's 1x 3D)
        if GAME == 'ASC' and d3v is not None and d3v.ndim == 2:                  # m261: 3D coverage on an 8 px grid (next frame's stand-in rule)
            o3_ = ((d3v >> 24) & 31) > 0; hb_, wb_ = (o3_.shape[0] + 7) // 8, (o3_.shape[1] + 7) // 8
            pd_ = np.zeros((hb_ * 8, wb_ * 8), bool); pd_[:o3_.shape[0], :o3_.shape[1]] = o3_
            self._d3cov8 = pd_.reshape(hb_, 8, wb_, 8).any(axis=(1, 3))
        if os.environ.get('SR_LAYDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_LAYDUMP']): np.savez(os.environ.get('SR_LAYDUMP_OUT', 'laydump.npz'), d3=d3v, obj=(objv if objv is not None else np.zeros(1)), view=np.array(view))   # m188 (debug): this frame's 3D / sprite layers
        polysup_ = bool(n3st_.get('poly')) if isinstance(n3st_, dict) else False   # m166: the renderer recoloured the player's polygons
        if os.environ.get('SR_D3BOX'): m_ = ((d3v >> 24) & 31) > 0; ys_, xs_ = np.nonzero(m_); print('D3BOX', getattr(self, 'cur_f', -1), int(h[26]), int((h[20] / 256 - vx) / XK), int(h[21] / 256) - vy, (int(ys_.min()), int(ys_.max()), int(xs_.min()), int(xs_.max())) if len(ys_) else None, file=sys.stderr)
        if h[26]:
            # Addendum 91: every morphology step works on a window around the player (the full-view label / closing / 14-step dilation of
            # Addendum 88 cost ~12 ms per Super frame: 60 -> 45-50 fps). Same pixels selected and recoloured (checked frame by frame), ~3 ms.
            sxs, sys_ = int((h[20] / 256 - vx) / XK), int(h[21] / 256) - vy; self._ppos = (sxs, sys_)   # m158: the player's view position (debug / texture probe)
            if os.environ.get('SR_SUPPOS'): m_ = ((d3v >> 24) & 31) > 0; ys_, xs_ = np.nonzero(m_); print('SUPPOS', getattr(self, 'cur_f', -1), sxs, sys_, (int(ys_.min()), int(ys_.max()), int(xs_.min()), int(xs_.max())) if len(ys_) else None, file=sys.stderr)
            if not os.environ.get('SR_SHOW_SUPER_SHIELD'):                    # Addendum 65: shields are translucent 3D spheres around the player; Super's
                px_, py_ = sxs, sys_                                            # model is opaque. While Super, drop translucent 3D near the player.
                y0_, y1_, x0_, x1_ = max(0, py_ - 72), min(H, py_ + 56), max(0, px_ - 64), min(W, px_ + 64)
                if y1_ > y0_ and x1_ > x0_:
                    sub_ = d3v[y0_:y1_, x0_:x1_]; a_ = (sub_ >> 24) & 31
                    if os.environ.get('SR_D3ALPHA'): print('A3', np.unique(a_, return_counts=True), file=sys.stderr)
                    drop_ = (a_ > 0) & (a_ < 31)
                    tc_ = (passes.get(0) or {}).get('_w3tc')                  # m165: the gold boost trail is not a shield: it stays
                    if tc_ is not None: drop_ &= (sub_ & 0xFFFFFF) != tc_
                    if os.environ.get('SR_SUPERDROPLOG'):
                        op_ = a_ == 31; in_ = drop_ & nd.binary_fill_holes(nd.binary_dilation(op_, iterations=2))
                        print('SUPERDROP', getattr(self, 'cur_f', -1), int(op_.sum()), int(drop_.sum()), int(in_.sum()), file=sys.stderr)
                    if drop_.any():
                        if not os.environ.get('SR_SUPER_OLDDROP'):                # Addendum 88: the player's own model has translucent pixels (on average 68 of
                            op_ = a_ == 31; keep_ = np.zeros_like(drop_); b_ = _bbox(op_, 4)   # ~420 in SRA): deleting them striped Super Sonic. Keep those inside the silhouette.
                            if b_ is not None: c0, c1, c2, c3 = b_; keep_[c0:c1, c2:c3] = nd.binary_fill_holes(nd.binary_dilation(op_[c0:c1, c2:c3], iterations=2))   # Addendum 94: on the opaque pixels' box only
                            drop_ &= ~keep_
                        if GAME == 'BXS' and not os.environ.get('SR_COL_SUPERDROP'): drop_[:] = False   # m303 (user videos: a rectangular gap in the boost streak / Wisp light burst near Super Sonic): Colors has no shields, nothing to drop
                        sub_ = np.where(drop_, 0, sub_)
                        if GAME == 'BXS' and not os.environ.get('SR_SUPER_OLDDROP') and b_ is not None and not os.environ.get('SR_COL_SUPER_AA'):   # Addendum 111: Colors' Super model: edge-antialiased pixels inside the
                            sub_ = np.where(keep_ & (a_ > 0), sub_ | np.uint32(31 << 24), sub_)            # silhouette (waist / limbs) blended gold with the scenery into a mottled
                            c0, c1, c2, c3 = b_; ss_ = sub_[c0:c1, c2:c3]; sa_ = ((ss_ >> 24) & 31) > 0      # olive stripe: draw them opaque, and close pin holes (<= 3 px) in the body
                            hl_ = nd.binary_fill_holes(sa_) & ~sa_
                            if hl_.any():
                                lb_, nh_ = nd.label(hl_); sz_ = np.bincount(lb_.ravel()); small_ = (sz_ <= 3); small_[0] = False; fm_ = small_[lb_]
                                if fm_.any():
                                    _, (iy_, ix_) = nd.distance_transform_edt(~sa_, return_indices=True); ss_[fm_] = ss_[iy_[fm_], ix_[fm_]]; sub_[c0:c1, c2:c3] = ss_
                        d3v[y0_:y1_, x0_:x1_] = sub_
            rec_ = blaze_recolor if h[28] == 1 else (super_recolor_tex if GAME in SRA_LIKE and not os.environ.get('SR_SUPER_OLDRAMP') else super_recolor)   # Addendum 103
            psel_w = None; wy0 = wx0 = 0
            if os.environ.get('SR_SUPER_OLDRECOLOR'):                           # m81: whole 3D layer + every sprite in a 224x160 box (recoloured nearby rings/robots)
                d3v = rec_(d3v)
            else:                                                               # Addendum 88: only the player: the 3D blob(s) at the player's position
                wy0, wy1, wx0, wx1 = max(0, sys_ - 104), min(H, sys_ + 88), max(0, sxs - 96), min(W, sxs + 96)   # (labelled inside this window only, Addendum 91)
                found_ = False
                if (h[31] & 1) and h[28] == 1 and not os.environ.get('SR_SUPER_LABEL'): found_ = True   # m179: Burning Blaze's model is drawn: neither her body nor her sprites are recoloured, so no player labelling (Super Sonic keeps it: his 2D aura uses the body mask)
                elif wy1 > wy0 and wx1 > wx0:
                    win_ = d3v[wy0:wy1, wx0:wx1]; m3_ = ((win_ >> 24) & 31) > 0
                    by0, by1, bx0, bx1 = max(0, sys_ - 40) - wy0, min(H, sys_ + 24) - wy0, max(0, sxs - 32) - wx0, min(W, sxs + 32) - wx0
                    if by1 > by0 and bx1 > bx0 and m3_[by0:by1, bx0:bx1].any():
                        c0, c1, c2, c3 = _bbox(m3_, 2); sm_ = m3_[c0:c1, c2:c3]          # Addendum 94: label only the box holding 3D pixels
                        lab3_, n3_ = nd.label(nd.binary_closing(sm_, iterations=1) | sm_)
                        ids_ = np.unique(lab3_[max(0, by0 - c0):max(0, by1 - c0), max(0, bx0 - c2):max(0, bx1 - c2)]); ids_ = ids_[ids_ > 0]
                        psel_w = np.zeros_like(m3_); psel_w[c0:c1, c2:c3] = np.isin(lab3_, ids_) & sm_
                        if psel_w.any():
                            if not polysup_ and not (h[31] & 1): d3v[wy0:wy1, wx0:wx1] = rec_(win_, psel_w, wide=True)   # (m174: not the Super model)   # m166: per polygon: already gold (1x and full resolution)
                            found_ = True
                        else: psel_w = None
                if not found_:
                    if not polysup_ and not (h[31] & 1): d3v = rec_(d3v)       # (m166: per polygon: nothing else is recoloured; m176: nor with the Super model drawn - this whole-layer fallback tinted 3D scenery)
                    psel_w = None                    # player not found (screen swap frame): m81 rule for this frame
            y0_, y1_, x0_, x1_ = max(0, sys_ - 96), min(H, sys_ + 64), max(0, sxs - 112), min(W, sxs + 112)   # boost aura (2D sprites) around the player turns gold too (Addendum 44)
            if y1_ > y0_ and x1_ > x0_:
                sub = objv[y0_:y1_, x0_:x1_]; so_ = (sub >> 31) == 1
                if (psel_w is not None or not os.environ.get('SR_SUPER_OLDFALLBACK')) and so_.any():   # Addendum 88: only sprites touching the player (aura), not rings/enemies nearby
                    ps_ = np.zeros(sub.shape, bool)
                    if os.environ.get('SR_AURADBG'): print('AURA', getattr(self, 'cur_f', -1), 'psel', psel_w is not None, 'so px', int(so_.sum()), file=sys.stderr)
                    if psel_w is not None:
                        ys_, xs_ = np.nonzero(psel_w); ys_ = ys_ + wy0 - y0_; xs_ = xs_ + wx0 - x0_
                        k_ = (ys_ >= 0) & (ys_ < sub.shape[0]) & (xs_ >= 0) & (xs_ < sub.shape[1]); ps_[ys_[k_], xs_[k_]] = True
                    else:                                                       # Addendum 121: player's 3D blob not found this frame: a disc at his position stands in
                        yy_, xx_ = np.ogrid[:sub.shape[0], :sub.shape[1]]; ps_ = (yy_ - (sys_ - 12 - y0_)) ** 2 + (xx_ - (sxs - x0_)) ** 2 <= 12 ** 2   # (was: every sprite in a 224 x 160 box)
                    b_ = _bbox(ps_, 15); near_ = np.zeros_like(so_)                  # = 14 cross dilations, one pass, on the player's box + 15 (Addendum 94)
                    if b_ is not None: c0, c1, c2, c3 = b_; near_[c0:c1, c2:c3] = nd.distance_transform_cdt(~ps_[c0:c1, c2:c3], metric='taxicab') <= 14
                    if not os.environ.get('SR_SUPER_NOSHAPE'):                   # Addendum 121: per sprite shape (connected, same palette): recolour a shape only when
                        pal_ = ((sub >> 26) & 7).astype(np.int32); keep_ = np.zeros_like(so_)   # >= 70% of it lies within reach of the body and its centre is near the
                        pys_, pxs_ = np.nonzero(ps_)                                    # body's centre (the aura hugs him); a splash rising off him, fish, enemies,
                        if len(pys_):                                                   # springs touching him keep their colours
                            pcy_, pcx_ = pys_.mean(), pxs_.mean(); prad_ = max(np.ptp(pys_), np.ptp(pxs_)) / 2 + 10
                            if _SRF is not None and not os.environ.get('SR_AURADBG'):   # Addendum 127: native (same selection)
                                keep_ = _SRF.aura(so_, pal_, near_, pcy_, pcx_, prad_, not os.environ.get('SR_AURA_OLDCENTRE'))
                            for pv_ in (np.unique(pal_[so_ & near_]) if _SRF is None or os.environ.get('SR_AURADBG') else ()):
                                lb_, nl_ = nd.label(so_ & (pal_ == pv_))
                                if not nl_: continue
                                ids_ = np.arange(1, nl_ + 1); lbr_ = lb_.ravel(); tot_ = np.bincount(lbr_, minlength=nl_ + 1)[1:].astype(np.float64); inn_ = np.bincount(lb_[near_], minlength=nl_ + 1)[1:].astype(np.float64)   # (Addendum 124: bincount; nd.sum / center_of_mass took ~1.8 ms)
                                yy_, xx_ = np.nonzero(lb_); lv_ = lb_[yy_, xx_]; cy_ = np.bincount(lv_, yy_, minlength=nl_ + 1)[1:] / np.maximum(tot_, 1); cx_ = np.bincount(lv_, xx_, minlength=nl_ + 1)[1:] / np.maximum(tot_, 1)
                                cm_ = list(zip(cy_.tolist(), cx_.tolist()))
                                bb_ = nd.find_objects(lb_); ok_ = [i_ for i_, t_, n_, c_ in zip(ids_, tot_, inn_, cm_) if n_ >= 0.4 * t_ and (np.hypot(c_[0] - pcy_, c_[1] - pcx_) <= max(10.0, 0.45 * prad_) or (not os.environ.get('SR_AURA_OLDCENTRE') and bb_[i_ - 1] is not None and t_ <= 6000 and n_ >= 0.5 * t_ and ((bb_[i_ - 1][0].start <= pcy_ < bb_[i_ - 1][0].stop and bb_[i_ - 1][1].start <= pcx_ < bb_[i_ - 1][1].stop) or np.hypot(c_[0] - pcy_, c_[1] - pcx_) <= 0.8 * prad_)))]   # Addendum 125 (user: the gold dash did not always stay gold): the boost aura trails him (centre ~22 px behind); a shape enclosing his body centre counts too   # the aura is centred on him (SRA boost aura: 4 px off, only 61% within reach); a splash rising off him: 18 px
                                if os.environ.get('SR_AURADBG'): print('AURA', getattr(self, 'cur_f', -1), 'pal', int(pv_), 'body c', round(pcy_), round(pcx_), 'rad', round(prad_), [(int(t_), int(n_), [round(x) for x in c_]) for t_, n_, c_ in zip(tot_, inn_, cm_)][:6], 'ok', len(ok_), file=sys.stderr)
                                if ok_: keep_ |= np.isin(lb_, ok_)
                        so_ = keep_
                    else: so_ &= near_
                    if AURALOG is not None: AURALOG.append((getattr(self, 'cur_f', -1), int(so_.sum()), int((so_ & ~near_).sum())))
                if os.environ.get('SR_SUPER_NO2D'): so_ = np.zeros_like(so_)   # debug: no 2D sprite recolour
                if h[28] == 1 and len(h) > 31 and (h[31] & 1): so_ = np.zeros_like(so_)   # m177: Burning Blaze's own model is drawn: her fire sprites keep the game's colours (no old colour mask)
                if os.environ.get('SR_AURAOBJLOG'): print('AURASO', getattr(self, 'cur_f', -1), int(so_.sum()), file=sys.stderr)
                if (GAME in SRA_LIKE or GAME == 'ASC') and not os.environ.get('SR_AURA_NOOBJ') and not os.environ.get('SR_SUPER_NO2D') and not (h[28] == 1 and len(h) > 31 and (h[31] & 1)):   # m193 (user video: blue jagged pieces trailing Super Sonic / Burning Blaze at top speed):
                    so2_ = _aura_objects(self, objv, so_, y0_, y1_, x0_, x1_)          #  the boost aura is one sprite object of 4-6 rotated pieces; the pixel test kept only the
                    (y0_, y1_, x0_, x1_), so_ = so2_; sub = objv[y0_:y1_, x0_:x1_]   #  pieces near the body. Every piece of an object the test kept now turns gold.
                if so_.any(): objv[y0_:y1_, x0_:x1_] = blaze_recolor(sub, so_, wide=psel_w is not None) if h[28] == 1 else super_recolor(sub, so_, 2.4, wide=psel_w is not None)   # 2D sprite blues are darker: brighter ramp (no brown)
        _sect('super')
        if os.environ.get('SR_D3ALOG') and getattr(self, 'cur_f', -1) % 100 == 0:   # debug (m315): 3D layer alpha histogram
            a9_ = (d3v >> 24) & 31; print('D3A', getattr(self, 'cur_f', -1), np.bincount(a9_[a9_ > 0].ravel(), minlength=32).tolist(), 'st', None if self.native3d_last is None else self.native3d_last['state'][:8].hex(), file=sys.stderr)
        if os.environ.get('SR_WSYNCLOG'):
            print('WSURF', getattr(self, 'cur_f', -1), getattr(self, '_wsurfW', None), 'h23', int(h[23]) if len(h) > 23 else None, 'vy', vy, 'ws', {k_: (v_ if not hasattr(v_, 'shape') else 'arr') for k_, v_ in (getattr(self, '_wsurf', None) or {}).items() if k_ != 'hist'}, file=sys.stderr)
            tr_ = locals().get('tintrow'); tz_ = np.asarray(tr_).reshape(len(tr_), -1).any(1) if tr_ is not None else None; tb_ = int(np.argmax(tz_)) if tz_ is not None and tz_.any() and not tz_.all() else (0 if tz_ is not None and tz_.all() else -1)
            print('WSYNC', getattr(self, 'cur_f', -1), 'vy', vy, 'strips', sorted(set(_STRIPROWS), key=str), 'uw', getattr(self, '_wsync', None), 'tint', tb_, 'cam', int(h[3] / 256), int(h[4] / 256), file=sys.stderr)
        del _STRIPROWS[:]; self._wsync = None
        if n3st_['on'] and h[26]:                                              # Addendum 135: where the Super step changed the 3D (recolour / shield drop): the native
            ch_ = d3v != d3pre_                                                #  hi-res 3D gets the same treatment there (lookup of the same colour function)
            if ch_.any() or locals().get('psel_w') is not None:
                op_ = None                                                     # m165: the opaque mask only where it is needed (the drop box; the whole view without a blob)
                if os.environ.get('SR_N3SUP_OLD'): dil_ = nd.binary_dilation(ch_, iterations=1)
                else: dil_ = _dilate_box(ch_, 1)                               # m133: dilations on the changed pixels' box only (was full view: ~3 ms per Super frame)
                ps_ = locals().get('psel_w')
                if ps_ is not None:                                            # the player's 3D blob (the same selection compose recoloured), grown 6 px so
                    rm_ = np.zeros((H, W), bool); rm_[wy0:wy0 + ps_.shape[0], wx0:wx0 + ps_.shape[1]] = ps_   # hi-res edge pixels of the model are covered
                    rm_ = nd.binary_dilation(rm_, iterations=6) if os.environ.get('SR_N3SUP_OLD') else _dilate_box(rm_, 6)   # (thin quill tips vanish in the 1x point sample)
                else: op_ = ((d3v >> 24) & 31) > 0; rm_ = op_ | dil_                                         # (no blob found: compose recoloured the whole 3D layer)
                n3st_['rec'] = rm_; n3st_['drop'] = (dil_ & ~op_) if op_ is not None else _and_not_opaque(dil_, d3v)
                n3st_['fn'] = rec_ if 'rec_' in locals() else None
                if polysup_: n3st_['rec'] = None; n3st_['fn'] = None           # m166: no screen-space recolour mask at full resolution
                if os.environ.get('SR_N3RECLOG'): print('N3REC', getattr(self, 'cur_f', -1), 'model', int(h[31]) if len(h) > 31 else -1, 'rec', None if n3st_['rec'] is None else int(n3st_['rec'].sum()), 'fn', n3st_['fn'] is not None, file=sys.stderr)
                if len(h) > 31 and (h[31] & 1) and not os.environ.get('SR_N3SUP_MODELREC'): n3st_['rec'] = None; n3st_['fn'] = None   # m193 (user video: the 3D vines in Plant Kingdom turned red in a box around Super Sonic):
                #  with the Super model drawn nothing in the 3D may be recoloured; the player's 'blob' here was every 3D pixel joined to him (the vine he stands on).
        _sect('n3super')
        if os.environ.get('SR_D3GAPLOG'):                                      # debug (Addendum 112): rows inside the player's 3D box with fewer pixels than both neighbours' half
            sxg_, syg_ = int((h[20] / 256 - vx) / XK), int(h[21] / 256) - vy; y0g_, x0g_ = max(0, syg_ - 48), max(0, sxg_ - 32)
            mg_ = (((d3v[y0g_:syg_ + 24, x0g_:sxg_ + 32] >> 24) & 31) > 0); cg_ = mg_.sum(1)
            gp_ = [int(y0g_ + k) for k in range(1, len(cg_) - 1) if cg_[k] * 3 < min(cg_[k - 1], cg_[k + 1]) and min(cg_[k - 1], cg_[k + 1]) >= 6]
            if gp_: print('D3GAP', getattr(self, 'cur_f', -1), h[26], gp_, cg_.tolist(), file=sys.stderr)
        k3 = self.vlag + self.d3lag + self.vofs
        v3 = self.views[-1 - k3] if len(self.views) > k3 and self.views[-1 - k3] is not None else view
        sx3, sy3 = int(round((v3[0] - vx) / XK)), v3[1] - vy                                     # 3D is one frame older than 2D: re-express it in this frame's view
        if self.d3cam and len(self.camA) >= 4:                                # optional: keep the DS's own 3D latency relative to the terrain
            sx3 += int(self.camA[-3][0]) - int(self.camA[-4][0]); sy3 += int(self.camA[-3][1]) - int(self.camA[-4][1])
        if self.d3fix and (sx3 or sy3) and abs(sx3) < 64 and abs(sy3) < 64:
            if n3st_['on']: n3st_['shift'] = (sx3, sy3)
            sh = np.zeros_like(d3v); ys0, ys1 = max(0, sy3), min(H, H + sy3); xs0, xs1 = max(0, sx3), min(W, W + sx3)
            sh[ys0:ys1, xs0:xs1] = d3v[ys0 - sy3:ys1 - sy3, xs0 - sx3:xs1 - sx3]; d3v = sh
        if GAME == 'ASC' and os.environ.get('SR_R1_3DCLIP'):   # (opt-in: no effect in the tested scenes; the real cause was the 3D band offset changing mid-list - fixed in GPU3D, latched at the swap)              # Addendum 122 (user state, Leaf Storm swing vine doubled): Rush 1 draws a 3D object's part on the
            b0_ = int(round(h[4] / 256.0)) - vy                                # other DS screen with sprites (only engine A has 3D). The wide view has both, so where engine B's
            r0_, r1_ = max(0, b0_), min(H, b0_ + 192)                         # screen lies (its camera, world rows camB..camB+191) the 3D copy is dropped and the game's sprite
            if r1_ > r0_: d3v[r0_:r1_] = 0                                     # copy stays - as on the DS
            if os.environ.get('SR_R1CLIPDBG'): print('R1CLIP', getattr(self, 'cur_f', -1), 'vy', vy, 'camA', h[3] / 256.0, 'camB', h[4] / 256.0, 'etop', 0 if h[5] & 0x8000 else 1, 'rows', r0_, r1_, file=sys.stderr)
        _sect('pj-d3fix')
        ah_r_ = ((passes[0]['hdr'][19] >> 1) & 1) if (0 in passes and not SOLO and not os.environ.get('SR_HUDRM_FIXED')) else 0   # m147: six emulators: engine A's band (as place_view):
        for e, r0 in (((0, 192 * ah_r_), (1, 192 * (1 - ah_r_))) if not os.environ.get('SR_NOHUDRM') else ()):   #  the HUD copy was looked for in the wrong band when the game swapped
            hy, hx = _nz_or(huds[e][0], huds[e][2]); ok = (r0 + hy < H); hy, hx = hy[ok], hx[ok]
            same = (objv[r0 + hy, ox + hx] == huds[e][1][hy, hx]) if not SOLO else ((objv[r0 + hy, ox + hx] >> 30) & 1) == 1
            nh_ = getattr(self, '_solo_noh', None) if SOLO else None
            if not SOLO and (e, 'objnh') in passes[0]:                         # m142 (six emulators): the centre worker's HUD-free capture fills the HUD's place
                objv[r0 + hy[same], ox + hx[same]] = self.dref(passes[0], e, 'objnh')[hy[same], hx[same]]
            elif nh_ is None or isinstance(nh_, str): objv[r0 + hy[same], ox + hx[same]] = 0
            else: v_ = nh_[r0 + hy[same], ox + hx[same]]; objv[r0 + hy[same], ox + hx[same]] = np.where((v_ >> 30) & 1, 0, v_)   # m142 (single emulator): the world sprites under the HUD, not a hole   # remove only the HUD's own copy, not objects behind it (Addendum 39) (Phase 2 centre capture: every HUD-marked pixel in the HUD's place)
            if e == 0: hud_holes_ = (r0 + hy[same], ox + hx[same])           # Addendum 87: where the DS HUD covered world sprites (filled below)
            if SOLO and huds[e][0].any():                     # Phase 2 centre capture: the HUD sprites' outline pixels the DS HUD mask
                nr_ = nd.binary_dilation(huds[e][0], structure=_S3, iterations=2) if not os.environ.get('SR_HUDBOX_OLD') else None
                if nr_ is not None and not os.environ.get('SR_HUD_NOLAYOUT'):   # where the HUD's own pieces sit (its layout) HUD-rule pixels still go even when
                    ly_ = _hud_layout(GAME, A.name) if GAME != 'BXS' else _col_layout(_hud_layout(GAME, A.name))                             #  the DS capture missed them (m226 A/B: Mirage Road restart, the lives / star
                    if ly_ is not None: nr_ = nr_ | ly_                         #  being faded in were left at their DS place mid-view); the top bar
                    nr_ = nr_.copy(); nr_[:26, :] = True                         #  as before (the act-start HUD slides in from above the screen)
                for sl_ in _hud_tile_boxes(self, huds[e][0])[0]:            # m140: boxes per HUD mask (m165: cached on its 4 px tile mask, which the timer digits rarely change)
                    if GAME == 'BXS' and XK == 1.0: sl_ = (slice(max(0, sl_[0].start - 4), min(192, sl_[0].stop + 4)), slice(max(0, sl_[1].start - 4), min(256, sl_[1].stop + 4)))   # m316: (a piece can be drawn 1 px past its captured box)
                    y0_, y1_ = r0 + sl_[0].start, min(H, r0 + sl_[0].stop); x0_, x1_ = ox + sl_[1].start, min(W, ox + sl_[1].stop)
                    if y1_ > y0_ and x1_ > x0_:
                        sub_ = objv[y0_:y1_, x0_:x1_]; mk_ = ((sub_ >> 30) & 1) == 1
                        if nr_ is not None:                                     # m226 (user: invisible HUD boxes over other sprites): only HUD-rule pixels
                            nb_ = nr_[sl_[0].start:sl_[0].start + (y1_ - y0_), sl_[1].start:sl_[1].start + (x1_ - x0_)]   # next to the HUD (its outline, <= 2 px) go;
                            far_ = mk_ & ~nb_; mk_ = mk_ & nb_                  #  the rest of the box is world sprites drawn with a HUD-like palette (Colors'
                            if far_.any(): sub_[far_] &= np.uint32(0xBFFFFFFF)  #  GO banner, Rush 1 / SRA objects): kept, no longer HUD-marked
                        if nh_ is None or isinstance(nh_, str): sub_[mk_] = 0
                        else: v_ = nh_[y0_:y1_, x0_:x1_][mk_]; sub_[mk_] = np.where((v_ >> 30) & 1, 0, v_)
                if GAME == 'BXS' and XK == 1.0 and huds[e][0][170:, :92].any() and r0 + 192 < H:   # m316: the lives icon hangs a few rows past the DS screen's bottom edge
                    sub_ = objv[r0 + 192:min(H, r0 + 204), ox:ox + 92]; mk_ = ((sub_ >> 30) & 1) == 1   #  (clipped there on the DS, a white arc in the view)
                    if mk_.any(): v_ = 0 if nh_ is None or isinstance(nh_, str) else nh_[r0 + 192:min(H, r0 + 204), ox:ox + 92][mk_]; sub_[mk_] = v_ if isinstance(v_, int) else np.where((v_ >> 30) & 1, 0, v_)
        if GAME == 'ASC' and not os.environ.get('SR_SOLO_NOBANK'):            # m142: the decoration (Altitude Limit cloud bank) is drawn at the view's bottom
            for e, r0 in ((0, 0), (1, 192)):                                    #  below; its copies where the DS screens sit in the view go (user: the cloud line
                if len(huds[e]) > 3:                                            #  floated mid-view in both engines). Strips: single emulator only (as m141).
                    if huds[e][2].any():                                        # the cloud bank: the widened pass builds it across the whole width (its own
                        bv_ = np.unique(huds[e][1][huds[e][2]])                  #  screen-relative band): every sprite pixel with the bank's exact values goes
                        if os.environ.get('SR_R1_BANKGLOBAL'): objv[np.isin(objv, bv_)] = 0   #  (layer value = colour + palette + priority)
                        else:                                                   # m200 (user: objects invisible across Altitude Limit 1): only in the bank's own rows
                            rb_ = np.flatnonzero(huds[e][2].any(1)) + r0; rb_ = rb_[(rb_ >= 0) & (rb_ < H)]   #  (the whole-view removal also erased every object pixel
                            if len(rb_):                                                                          #  that happened to share a cloud colour)
                                sub_ = objv[rb_]; hit_ = np.isin(sub_, bv_)
                                if os.environ.get('SR_BANKLOG'): print('BANKRM', getattr(self, 'cur_f', -1), e, int(hit_.sum()), int(np.isin(objv, bv_).sum()), file=sys.stderr)
                                sub_[hit_] = 0; objv[rb_] = sub_
                    dm_ = huds[e][3]
                    if dm_.any() and SOLO:
                        dy_, dx_ = np.nonzero(dm_); ok_ = (r0 + dy_ < H) & (ox + dx_ < W); dy_, dx_ = dy_[ok_], dx_[ok_]
                        m_ = (objv[r0 + dy_, ox + dx_] & 0xBFFFFFFF) == (huds[e][1][dy_, dx_] & 0xBFFFFFFF); objv[r0 + dy_[m_], ox + dx_[m_]] = 0
        _sect('pj-hudrm')
        if self.lower and H > 192 and not os.environ.get('SR_KEEP_STANDIN'):   # Addendum 123: 2D stand-ins of 3D objects. The DS has 3D on one screen only, so the games draw a
            m3_ = (d3v[192:] & 0x1F000000) != 0                                # 3D object on the other screen (engine B, the view's lower band in the main workers) as sprites
            if m3_.any():                                                      # (Rush Adventure anchor / masts, Rush 1 swing rope). The lower workers draw that band's real 3D,
                ob_ = objv[192:]; R3_ = int(os.environ.get('SR_STANDIN_R', '40')); hb3_, wb3_ = m3_.shape   # so both showed: a doubled object, split where it crosses the band seam.
                r3_ = np.flatnonzero(m3_.any(1)); c3_ = np.flatnonzero(m3_.any(0)); M_ = R3_ + 64      # A sprite shape (not HUD, priority > 0) of >= 150 px lying mostly (>= 50%)
                y0w_, y1w_, x0w_, x1w_ = (max(0, r3_[0] - M_), min(hb3_, r3_[-1] + M_ + 1), max(0, c3_[0] - M_), min(wb3_, c3_[-1] + M_ + 1)) if os.environ.get('SR_STANDIN_WIN') else (0, hb3_, 0, wb3_)   # (window: stand-ins are connected to long ropes / masts: whole band)   # within 40 px of the band's 3D, in the
                obw_ = ob_[y0w_:y1w_, x0w_:x1w_]; cand_ = (obw_ != 0) & ((obw_ & 0x03000000) != 0) & ((obw_ & 0x40000000) == 0)   # same colours, is a stand-in and is dropped;
                if np.count_nonzero(cand_) >= 150:                             # rings / effects / springs stay. (Addendum 124: only in the 3D's box + 104 px; shapes cut by that
                    lb_, nl_ = nd.label(cand_, structure=np.ones((3, 3)))       # window's inner edge are left alone)
                    area_ = np.bincount(lb_[cand_], minlength=nl_ + 1)[1:] if nl_ else np.zeros(0)
                    if (area_ >= 150).any():
                        m3w_ = m3_[y0w_:y1w_, x0w_:x1w_]; hb_, wb_ = -(-m3w_.shape[0] // 4), -(-m3w_.shape[1] // 4); nb_ = np.zeros((hb_, wb_), bool)   # 4x4 blocks within R
                        by0_, by1_ = max(0, r3_[0] - y0w_) >> 2, (r3_[-1] - y0w_) // 4 + 1; bx0_, bx1_ = max(0, c3_[0] - x0w_) >> 2, (c3_[-1] - x0w_) // 4 + 1   # of the 3D (only its box)
                        if by1_ > by0_ and bx1_ > bx0_:
                            sb_ = np.zeros(((by1_ - by0_) * 4, (bx1_ - bx0_) * 4), np.uint8); src_ = m3w_[by0_ * 4:by1_ * 4, bx0_ * 4:bx1_ * 4]; sb_[:src_.shape[0], :src_.shape[1]] = src_
                            rr_ = sb_[0::4] | sb_[1::4] | sb_[2::4] | sb_[3::4]; blk_ = rr_[:, 0::4] | rr_[:, 1::4] | rr_[:, 2::4] | rr_[:, 3::4]; g_ = R3_ // 4   # (strided OR: reshape-max took 0.4 ms)
                            ey0_, ey1_, ex0_, ex1_ = max(0, by0_ - g_), min(hb_, by1_ + g_), max(0, bx0_ - g_), min(wb_, bx1_ + g_); pad_ = np.zeros((ey1_ - ey0_, ex1_ - ex0_), np.uint8)
                            pad_[by0_ - ey0_:by1_ - ey0_, bx0_ - ex0_:bx1_ - ex0_] = blk_; nb_[ey0_:ey1_, ex0_:ex1_] = nd.maximum_filter(pad_, size=2 * g_ + 1) > 0
                        cy_, cx_ = np.nonzero(cand_); ov_ = np.bincount(lb_[cy_, cx_][nb_[cy_ >> 2, cx_ >> 2]], minlength=nl_ + 1)[1:]
                        drop_ = []; lo_all_ = None; d3w_ = d3v[192:][y0w_:y1w_, x0w_:x1w_]; q_ = lambda v_: ((v_ >> 4) & 0xF) | (((v_ >> 12) & 0xF) << 4) | (((v_ >> 20) & 0xF) << 8)   # 4-bit RGB key
                        hw_, ww_ = cand_.shape
                        for i_, sl_ in zip(range(1, nl_ + 1), nd.find_objects(lb_)):
                            if area_[i_ - 1] < 150 or ov_[i_ - 1] < 0.5 * area_[i_ - 1]: continue
                            if (sl_[0].start == 0 and y0w_ > 0) or (sl_[0].stop == hw_ and y1w_ < hb3_) or (sl_[1].start == 0 and x0w_ > 0) or (sl_[1].stop == ww_ and x1w_ < wb3_): continue
                            y0_, y1_, x0_, x1_ = max(0, sl_[0].start - R3_), sl_[0].stop + R3_, max(0, sl_[1].start - R3_), sl_[1].stop + R3_
                            c3k_ = np.unique(q_(d3w_[y0_:y1_, x0_:x1_][m3w_[y0_:y1_, x0_:x1_]].astype(np.int64)))
                            cs_ = q_(obw_[sl_][lb_[sl_] == i_].astype(np.int64))
                            if np.isin(cs_, c3k_).mean() >= float(os.environ.get('SR_STANDIN_COL', '0.4')):
                                if lo_all_ is None: lo_all_ = self.dense(self.lower[0], 0, 'obj') if self.lower and 0 in self.lower else None   # Addendum 127: a stand-in exists only on the main
                                if lo_all_ is not None:                                                   # workers' engine B; a real sprite (Super boost aura next to the player's
                                    yy1_, xx1_ = np.nonzero(lb_[sl_] == i_); yy1_ = yy1_ + sl_[0].start + y0w_; xx1_ = xx1_ + sl_[1].start + x0w_ - self.ox   # 3D) is drawn by the
                                    k1_ = (xx1_ >= 0) & (xx1_ < 256) & (yy1_ < 192)                       # lower workers' engine A too: kept (centre lower worker; its 256 columns)
                                    if k1_.sum() >= 50 and np.count_nonzero(lo_all_[yy1_[k1_], xx1_[k1_]]) >= float(os.environ.get('SR_STANDIN_LOW', '0.3')) * k1_.sum(): continue
                                drop_.append(i_)
                        if drop_:
                            lt_ = np.zeros(nl_ + 1, bool); lt_[drop_] = True; mk_ = lt_[lb_]
                            if os.environ.get('SR_STANDINDUMP') and getattr(self, 'cur_f', -1) == int(os.environ['SR_STANDINDUMP']):
                                from PIL import Image; c_ = lambda v_: np.stack([v_ & 255, (v_ >> 8) & 255, (v_ >> 16) & 255], -1).astype(np.uint8)
                                Image.fromarray(np.concatenate([c_(np.where(mk_, obw_, 0)), c_(d3w_)], 0)).save(os.environ.get('SR_STANDINDUMP_OUT', 'standin.png'))
                            obw_[mk_] = 0
                            if os.environ.get('SR_STANDINLOG'): print('STANDIN', getattr(self, 'cur_f', -1), len(drop_), int(area_[np.array(drop_) - 1].sum()), file=sys.stderr)
        _sect('pj-standin')
        if lowobj_:                                                            # engine-A-only sprites (effects, decor clouds) in the half engine A does not draw in the main workers (Addendum 35); after the HUD/bank
            # removal (Addendum 58), so sprites the cloud bank hid in the main workers (Rush Dash flame) are filled from the lower workers
            if f_lo is not None: lo_ = f_lo.result(); objv = np.where(objv == 0, lo_, objv)
            else:                                                              # Addendum 115: placed after the main sprites, only where they left the view empty
                sk_ = {D_ for D_, r_ in self.lower.items() if D_ in passes and D_ != 0 and ((r_['hdr'][19] >> 1) & 1) == 1 - ((passes[D_]['hdr'][19] >> 1) & 1)
                       and np.array_equal(r_[(0, 'obj')], passes[D_][(1, 'obj')])} if os.environ.get('SR_LOSKIP') else set()   # a lower worker whose engine-A sprites
                if len(sk_) < len(self.lower):                                 # are exactly its main worker's engine-B list adds nothing new
                    lo_ = self.place_view(self.lower, 'obj', (0,), passes, need=(objv == 0), skip=sk_)
                    if os.environ.get('SR_LODUPLOG'):                          # debug (Addendum 122): lower-worker sprite pixels filled right next to a main sprite of the same colour
                        add_ = (objv == 0) & (lo_ != 0); near_ = nd.binary_dilation(objv != 0, iterations=6) & add_
                        if near_.sum() > 30:
                            ys_, xs_ = np.nonzero(near_); print('LODUP', getattr(self, 'cur_f', -1), int(near_.sum()), int(add_.sum()), int(ys_.min()), int(ys_.max()), int(xs_.min()), int(xs_.max()), file=sys.stderr)
                    objv = np.where(objv == 0, lo_, objv)
        _sect('pj-lowobj')
        hh_ = locals().get('hud_holes_')
        if self.lower and hh_ is not None and len(hh_[0]) and not os.environ.get('SR_NO_LOWER_OBJ') and not os.environ.get('SR_NO_HUDFILL'):
            # Addendum 87: the HUD's DS position (centre of the view, top half) was cut out of the world sprites: anything passing behind it got an
            # invisible HUD-shaped hole. The lower workers draw the top half on engine B with the HUD hidden: fill the holes from there.
            hy_, cc_ = hh_; ok_ = (cc_ >= 0) & (cc_ < W) & (hy_ < H); hy_, cc_ = hy_[ok_], cc_[ok_]; hole_ = objv[hy_, cc_] == 0
            if hole_.any():
                hb_ = (int(hy_[hole_].min()), int(hy_[hole_].max()) + 1, int(cc_[hole_].min()), int(cc_[hole_].max()) + 1)
                lo1h_ = self.place_view(self.lower, 'obj', (1,), fixed_ref=passes, box=hb_); fill_ = lo1h_[hy_[hole_], cc_[hole_]]
                fill_ = np.where((fill_ & 0x40000000) != 0, 0, fill_)                  # never a HUD-marked pixel
                objv[hy_[hole_], cc_[hole_]] = fill_
                if os.environ.get('SR_HUDFILLLOG'): print('HUDFILL', getattr(self, 'cur_f', -1), int(hole_.sum()), int((fill_ != 0).sum()), file=sys.stderr)
        _sect('pj-hudfill')
        if self.lower and huds[0][2].any() and not os.environ.get('SR_NO_LOWER_OBJ'):   # Addendum 58: sprites the screen-fixed cloud bank covered on engine A
            hy_, hx_ = _nz_or(huds[0][2], None); cc_ = ox + hx_; ok_ = (cc_ >= 0) & (cc_ < W) & (hy_ < H); hy_, cc_ = hy_[ok_], cc_[ok_]   # (Blaze's Rush Dash flame)
            hole_ = objv[hy_, cc_] == 0                                       # are drawn bank-free by the lower workers' engine B (same view half)
            if hole_.any():
                lo1_ = self.place_view(self.lower, 'obj', (1,), fixed_ref=passes); objv[hy_[hole_], cc_[hole_]] = lo1_[hy_[hole_], cc_[hole_]]
        _sect('pj-bank')
        ahs_ = (passes[0]['hdr'][19] >> 1) & 1 if 0 in passes else 0
        if os.environ.get('SR_SYNCLOG') and len(passes) > 1:                    # Addendum 78: worker desync check (player X/Y differ between the passes = collision divergence)
            pp_ = {(int(r['hdr'][20]), int(r['hdr'][21])) for r in list(passes.values()) + list((self.lower or {}).values())}; self._sync = getattr(self, '_sync', [0, 0]); self._sync[0] += 1; self._sync[1] += len(pp_) > 1   # (Addendum 126: the lower workers too)
            if len(pp_) > 1 and self._sync[1] <= 3: print('DESYNC', self._sync[0], sorted(pp_), [(D_, int(r_['hdr'][1]), int(r_['hdr'][2]) >> 8, int(r_['hdr'][3]) >> 8, int(r_['hdr'][20]) >> 8, int(r_['hdr'][21]) >> 8) for D_, r_ in sorted(passes.items())], file=sys.stderr)
        et5_ = 0 if h[5] & 0x8000 else 1   # Addendum 111: the engine on the top screen uses the top camera (h[3]), the other the bottom one (h[4])
        if GAME == 'A3Y' and not os.environ.get('SR_NO_WATERLINE') and not os.environ.get('SR_STRIP_TOPCAM'):   # Addendum 118: camera record 1 = engine A, 2 = engine B (as the backdrop
            strip_rows_ = ((0, int(h[3] / 256.0) - vy), (1, int(h[4] / 256.0) - vy))                          # and compose): the m98 'top screen' rule swapped them when B was on top
            for e_, r0_ in ((0, 192 * ahs_), (1, 192 * (1 - ahs_))):            # (Coral Cave: surface lines drawn across the water); the strip's own copy at its view place goes
                if len(huds[e_]) > 3 and huds[e_][3].any():
                    sy_, sx_ = np.nonzero(huds[e_][3]); vr_ = r0_ + sy_; cc_ = ox + sx_; ok_ = (vr_ < H) & (cc_ >= 0) & (cc_ < W)
                    vr_, cc_, vv_ = vr_[ok_], cc_[ok_], huds[e_][1][sy_[ok_], sx_[ok_]]; m_ = objv[vr_, cc_] == vv_; objv[vr_[m_], cc_[m_]] = 0
        elif GAME == 'BXS' and getattr(self, '_col_entstrip', False): strip_rows_ = ()   # m261: the list's own row is the water line (see above)
        elif GAME == 'BXS' and not os.environ.get('SR_COL_NOSTRIP'):           # Addendum 121: Colors: engine 0 = camera h[3], engine 1 = h[4]; the strip's own copy at its
            strip_rows_ = ((0, int(h[3] / 256.0) - vy), (1, int(h[4] / 256.0) - vy))   # worker-half place in the view goes (as Rush Adventure)
            for e_, r0_ in ((0, 192 * ahs_), (1, 192 * (1 - ahs_))):
                if len(huds[e_]) > 3 and huds[e_][3].any():
                    sy_, sx_ = np.nonzero(huds[e_][3]); vr_ = r0_ + sy_; cc_ = ox + sx_; ok_ = (vr_ < H) & (cc_ >= 0) & (cc_ < W)
                    vr_, cc_, vv_ = vr_[ok_], cc_[ok_], huds[e_][1][sy_[ok_], sx_[ok_]]; m_ = objv[vr_, cc_] == vv_; objv[vr_[m_], cc_[m_]] = 0
        else: strip_rows_ = ((et5_, int(h[3] / 256.0) - vy), (1 - et5_, int(h[4] / 256.0) - vy)) if GAME == 'A3Y' and not os.environ.get('SR_NO_WATERLINE') else ((0, 192 * ahs_), (1, 192 * (1 - ahs_)))   # Addendum 100: SRA water surface
        if GAME == 'ASC' and A.name[:2] != 'z2' and not os.environ.get('SR_R1_STRIPS_ALL'): strip_rows_ = ()   # m170 (user: Altitude Limit zip line extending forever, a thin line across the view where Sonic crosses the DS screens' join): full-width strips are Water Palace's water surface only
        if os.environ.get('SR_ENTSTRIPLOG'): print('ENTSTRIP', getattr(self, 'cur_f', -1), getattr(self, '_col_entstrip', None), len(strip_rows_), file=sys.stderr)
        for e, r0 in strip_rows_:                                              # strip at its world row (DS row + that engine's camera), not where the engine's half sits in the view
            if len(huds[e]) > 3 and huds[e][3].any():                          # Addendum 59/60: full-width strips repeated across the view at their own row
                sy_, sx_ = np.nonzero(huds[e][3]); vv_ = huds[e][1][sy_, sx_]; vr_ = r0 + sy_; ok_ = (vr_ < H) & (vr_ >= 0); sy_, sx_, vv_, vr_ = sy_[ok_], sx_[ok_], vv_[ok_], vr_[ok_]
                tin_ = lambda r: 0 <= r < H and bool(tintrow[r].any())
                if len(vr_) and GAME == 'ASC' and A.name[:2] == 'z2' and (tin_(vr_.min() - 4) or not tin_(vr_.max() + 4)):   # Addendum 65: a real surface has dry rows above and water below; otherwise the game re-drew it
                    rows_ = np.unique(vr_); blk_ = objv[rows_]; vals_ = np.unique(vv_)   # wrapped onto the other screen; drop it (Addendum 60)
                    objv[rows_] = np.where(np.isin(blk_, vals_), 0, blk_); continue
                for k_ in range(-(ox // 256) - 1, (W - ox) // 256 + 1):
                    cc = ox + sx_ + 256 * k_; ok = (cc >= 0) & (cc < W); sel = objv[vr_[ok], cc[ok]] == 0; objv[vr_[ok][sel], cc[ok][sel]] = vv_[ok][sel]
        _sect('pj-strips')
        for e in (0, 1):                                                      # screen-wide decoration: repeated across the view width, same distance from the view's top/bottom edge
            dm = huds[e][2]
            if dm.any():
                dv_ = np.where(dm, huds[e][1], 0).astype(np.uint32)
                bad_ = dm & ((((huds[e][1] >> 30) & 1) == 1) | huds[e][0])           # m144 (user: invisible HUD shapes in the cloud bank): HUD pixels the bank
                if bad_.any() and not os.environ.get('SR_DECOR_KEEPHUD'):           #  picked up (lives icon over the bank) were repeated across the view and,
                    by_, bx_ = np.nonzero(bad_); fil_ = np.zeros(len(by_), np.uint32); got_ = np.zeros(len(by_), bool)   #  the bank being semi-transparent, showed as faint
                    for sh_ in (128, 64, 192, 32, 96, 160, 224):                    #  ghosts: take the bank from the nearest clean column a fixed step away
                        sx_ = (bx_ + sh_) % 256; okb_ = ~got_ & dm[by_, sx_] & ~bad_[by_, sx_]; fil_[okb_] = huds[e][1][by_[okb_], sx_[okb_]]; got_ |= okb_
                    dv_[by_, bx_] = fil_
                if (e, 'objnh') in (passes.get(0) or {}) and not os.environ.get('SR_DECOR_MIRROR'):   # m144: what the DS shows under the HUD (the HUD-free capture):
                    nh_ = self.dref(passes[0], e, 'objnh'); bv_ = np.unique(dv_[dm & ~bad_]) if 'bad_' in locals() else np.unique(dv_[dm])   #  the bank's own pixels there
                    un_ = (huds[e][0] | (dm & (((huds[e][1] >> 30) & 1) == 1))) & np.isin(nh_, bv_)
                    if un_.any(): dv_[un_] = nh_[un_]; dm = dm | un_
                hz = HUD_ZONES & ~dm & (huds[e][0] | (huds[e][1] != 0))               # pixels under the HUD: take the cloud from the mirrored columns 64..127
                if hz.any():
                    yy_, xx_ = np.nonzero(hz); src = 127 - np.minimum(xx_, 63); dv_[yy_, xx_] = np.where(dm[yy_, src], huds[e][1][yy_, src], 0)
                base_ = H - 192                                                   # Addendum 50: bank fixed to the view's bottom edge, as on the DS screen (no vertical repeats: they left seams)
                rws_ = np.flatnonzero(dm.any(1))
                if len(rws_) and GAME == 'ASC' and not os.environ.get('SR_DECOR_ANYROW'):   # m200: only the band joined to the bank's lowest row (rows at the screen's top the bank
                    gp_ = np.flatnonzero(np.diff(rws_) > 4)                     #  mask picked up were pasted mid-view, over the level)
                    if len(gp_):
                        lo_ = int(rws_[gp_[-1] + 1]); dm = dm.copy(); dm[:lo_] = False
                        if os.environ.get('SR_BANKLOG'): print('BANKCUT', getattr(self, 'cur_f', -1), e, lo_, file=sys.stderr)
                        dv_ = np.where(dm, dv_, 0).astype(np.uint32)
                    rws_ = np.flatnonzero(dm.any(1))
                if len(rws_) and int(rws_.max()) < 150 and GAME == 'ASC' and not os.environ.get('SR_DECOR_ANYROW'):   # m200 (user: cloud layer across the middle of Altitude Limit,
                    if os.environ.get('SR_BANKLOG'): print('BANKSKIP', getattr(self, 'cur_f', -1), e, int(rws_.min()), int(rws_.max()), file=sys.stderr)   #  over objects): a bank not at its
                    continue                                                    #  screen's bottom (screens arranged apart) would land mid-view: not pasted
                if not os.environ.get('SR_DECOR_OLD'):                            # Addendum 124: tiled with dense ops (same pixels; the per-tile fancy indexing took ~1 ms)
                    y0d_ = max(0, -base_); y1d_ = min(192, H - base_)
                    if y1d_ > y0d_:
                        sh_ = (-ox) % 256; t_ = np.tile(np.roll(dv_[y0d_:y1d_], -sh_, axis=1), (1, -(-W // 256) + 1))[:, :W]   # view column c shows screen column (c - ox) mod 256
                        sub_ = objv[base_ + y0d_:base_ + y1d_]; np.copyto(sub_, t_, where=(sub_ == 0) & (t_ != 0))
                else:
                  dy_, dx_ = np.nonzero(dv_); vals = dv_[dy_, dx_]
                  vrow = base_ + dy_; okr = (vrow >= 0) & (vrow < H); vrow, dx_, vals = vrow[okr], dx_[okr], vals[okr]   # where that DS screen sits in the view (its camera), as on the DS
                  for k_ in range(-(ox // 256) - 1, (W - ox) // 256 + 1):
                    cc = ox + dx_ + 256 * k_; ok = (cc >= 0) & (cc < W)
                    sel = objv[vrow[ok], cc[ok]] == 0; objv[vrow[ok][sel], cc[ok][sel]] = vals[ok][sel]
        _sect('pj-decor')
        wlv_ = locals().get('wl_')
        r0_ = passes.get(0) or next(iter(passes.values()))   # (m201: r0_ is reused above)
        if wlv_ is not None and 'lines' in r0_ and 'ahs_' in locals():                                # Addendum 100: sprites follow the DS palette switch at a DS scanline, which in a worker is a
            dW_ = palette_tint(A, r0_['bgpal'][wlv_[0]])                       # view row, not the water's world row. Re-tint sprite pixels by world row: tint those drawn
            if dW_:                                                            # above the worker's switch line but below the water, un-tint the reverse.
                ks_ = []
                for e_ in (0, 1):
                    hs_ = r0_['lines'][e_, :, 12]; ch_ = np.flatnonzero(hs_[1:] != hs_[:-1])
                    ks_.append(int(ch_[0]) + 1 if len(ch_) else (0 if palette_tint(A, r0_['bgpal'][e_]) else 192))
                R_ = np.arange(H); eR_ = np.where(R_ < 192, ahs_, 1 - ahs_); was_ = (R_ % 192) >= np.where(eR_ == 0, ks_[0], ks_[1])
                should_ = (vy + R_) >= wlv_[1]
                for rows_, sgn_ in ((should_ & ~was_, -1), (was_ & ~should_, 1)):
                    if not rows_.any(): continue
                    sub_ = objv[rows_]; m_ = (sub_ >> 31) == 1
                    if not m_.any(): continue
                    out_ = sub_ & np.uint32(0xFF000000)
                    for sh_, dd_ in zip((0, 8, 16), dW_):
                        c_ = ((sub_ >> sh_) & 255).astype(np.int32) >> 3; c_ = np.clip(c_ + sgn_ * dd_, 0, 31)
                        out_ |= (_EXP5[c_].astype(np.uint32) << sh_)
                    objv[rows_] = np.where(m_, out_, sub_)
        _sect('post-jobs')
        if GAME == 'ASC' and (int(h[30]) & 64) and objv is not None and not os.environ.get('SR_R1_TALLY1X'):   # m201 (user: Rush 1's act-clear tally was small in the
            om_ = (objv >> 31) == 1                                             #  16:9 view): while the tally shows (worker hdr[30] bit 6) its sprites (the only
            fw_ = (om_.sum(1) > 0.6 * W) | (om_[:, :8].any(1) & om_[:, -8:].any(1)); om_[fw_] = False                        #  (rows covered across the view: the frame bar at the top stays where it is)
            if om_.any():                                                       #  sprites then: panel, bonus lines, ACT CLEAR bar, rank) are drawn 2x, centred
                ys_, xs_ = np.nonzero(om_); y0_, y1_, x0_, x1_ = int(ys_.min()), int(ys_.max()) + 1, int(xs_.min()), int(xs_.max()) + 1
                sc_ = int(os.environ.get('SR_R1_TALLYSCALE', '2'))   # (m207: fixed; the box-dependent scale switched 2x / 1x between frames)
                if os.environ.get('SR_TALLYLOG'): print('TALLYBB', getattr(self, 'cur_f', -1), y0_, y1_, x0_, x1_, sc_, int(fw_.sum()), file=sys.stderr)
                if sc_ > 1:
                    blk_ = np.where(om_[y0_:y1_, x0_:x1_], objv[y0_:y1_, x0_:x1_], 0).repeat(sc_, 0).repeat(sc_, 1); nv_ = np.where(fw_[:, None], objv, 0).astype(objv.dtype)
                    if os.environ.get('SR_R1_TALLYBBOX'): ty_ = max(0, min(H - blk_.shape[0], (H - blk_.shape[0]) // 2)); tx_ = max(0, (W - blk_.shape[1]) // 2)
                    else: ty_ = H // 2 + sc_ * (y0_ - 96); tx_ = W // 2 + sc_ * (x0_ - (int(getattr(self, 'ox', 213)) + 128))   # m207 (user: the tally shook): scaled about the DS screen's
                    sy0_, sx0_ = max(0, -ty_), max(0, -tx_); ty_, tx_ = max(0, ty_), max(0, tx_); bk_ = blk_[sy0_:, sx0_:]   #  centre (a fixed transform), not re-centred on each frame's box
                    sl_ = nv_[ty_:ty_ + bk_.shape[0], tx_:tx_ + bk_.shape[1]]; bk_ = bk_[:sl_.shape[0], :sl_.shape[1]]; sl_[...] = np.where((bk_ >> 31) == 1, bk_, sl_); objv = nv_
        if os.environ.get('SR_BGDUMP'):
            from PIL import Image; Image.fromarray(np.concatenate([bd, np.where(m8[..., None], l8, 0).astype(np.uint8), np.where(m7[..., None], l7, 0).astype(np.uint8)], 0)).save(os.environ['SR_BGDUMP'])
        def paint_(d3v):
            if gv:                                                                # Addendum 56/57: backdrop sampling, water tint and layer mixing on the GPU
                canvas = gp.paint_view3(prio, bg, ry, x0row, tintrow, rc, sc, vx, vy, d3v, objv, mirror=mirror_, xk=int(round(XK * 256)), alt_rows=(_uw_rows(uw_) if uw_ else None), alt_pal=(_uw_pals(uw_) if uw_ else None)) if ter_gpu else gp.paint_view(prio, bg, ry, x0row, tintrow, rc, sc, l7r, m7, l8r, m8, d3v, objv, mirror=mirror_)
                if GPU_CHECK:
                    ref_ = paint_layers(H, W, prio, {'bg1': (bd, None), 'bg2': (l7, m7), 'bg3': (l8, m8)}, d3v, objv); GPU_DIFF.append(int((ref_ != canvas).any(2).sum()))
            elif gp is not None:
                canvas = gp.paint(prio, bd, l7, m7, l8, m8, d3v, objv)
                if GPU_CHECK:
                    ref_ = paint_layers(H, W, prio, {'bg1': (bd, None), 'bg2': (l7, m7), 'bg3': (l8, m8)}, d3v, objv); GPU_DIFF.append(int((ref_ != canvas).any(2).sum()))
            else: canvas = paint_layers(H, W, prio, {'bg1': (bd, None), 'bg2': (l7, m7), 'bg3': (l8, m8)}, d3v, objv)
            return canvas
        self._artfr = None; self._artout = None
        sb_ = getattr(self, '_sprblk', None)
        if getattr(self, '_art_want', False) and gv and ter_gpu and isinstance(sb_, dict) and sb_.get('f') == getattr(self, 'cur_f', -2):   # m293: Colors stages: the art-resolution renderer replaces the DS-shaped mix
            self._art_fading = self._fade_art(None, h, etop, vy, H, (H - ART_H) // 2) is not None
            try: self._artfr = self._art_frame(prio, bg, ry, x0row, tintrow, rc, sc, vx, vy, mirror_, uw_, A, d3v, sb_, huds, W, H)
            except Exception as ex_:
                import traceback; traceback.print_exc(); self._artfr = None
            if self._artfr is not None: r_ = self._art_finish(passes, h, etop, vy, n3st_, H, W, cx, vx, XK); self.realpos = (int(round((cx - vx) / XK)), int(cy) - vy); _sect('art', end=True); return r_
        canvas = paint_(d3v)
        if n3st_['on']:                                                       # Addendum 135: the same layer mix without 3D (colours under the 3D) and with an opaque
            n3paint_ = np.array(canvas, copy=True)                            #  probe 3D layer everywhere (pixels where it does not show have something in front)
            if os.environ.get('SR_N3_OLDPROBE'):
                n3und_ = np.array(paint_(np.zeros_like(d3v)), copy=True)
                pr_ = paint_(np.full_like(d3v, np.uint32(0x1F00FF00 | 0xF0)))
                n3front_ = ~((pr_[..., 0] == 0xF0) & (pr_[..., 1] == 0xFF) & (pr_[..., 2] == 0)); canvas = n3paint_.copy()   # (GPU paint may reuse its buffer)
            elif (gv or gp is not None) and hasattr(gp, 'under'):              # Addendum 139: one more draw on the textures already uploaded
                n3und_, vis_ = gp.under(); n3front_ = None if (_SRF is not None and _SRF.has_hmask and not os.environ.get('SR_N3_OLDMASK')) else ~vis_   # m165: RGBA under-picture; the mask is built in C
                art_ = None                                                    # m250 (user: Colors' 2D assets in full): terrain at its own art resolution
                if GAME == 'BXS' and XK != 1.0 and ter_gpu and NATIVE_SCALE > 1 and hasattr(gp, 'art_view') and N3MOD_.has_art() and not os.environ.get('SR_COL_ARTOFF'):
                    try: art_ = gp.art_view(prio, vx, vy, int(W * XK) + 2)
                    except Exception as ex_: print('art_view', repr(ex_), file=sys.stderr); art_ = None
                n3st_['art'] = art_
            else:                                                             # CPU painter: one pass without 3D, visibility tracked
                n3und_, vis_ = paint_layers_under(H, W, prio, {'bg1': (bd, None), 'bg2': (l7, m7), 'bg3': (l8, m8)}, objv); n3front_ = None if (_SRF is not None and _SRF.has_hmask and not os.environ.get('SR_N3_OLDMASK')) else ~vis_
            if os.environ.get('SR_N3_CHECK'):                                 # test: compare with the old probe method
                u2_ = np.array(paint_(np.zeros_like(d3v)), copy=True); pr_ = paint_(np.full_like(d3v, np.uint32(0x1F00FF00 | 0xF0)))
                f2_ = ~((pr_[..., 0] == 0xF0) & (pr_[..., 1] == 0xFF) & (pr_[..., 2] == 0)); canvas = n3paint_.copy()
                print('N3CHECK und_diff', int((u2_ != n3und_[..., :3]).any(2).sum()), 'front_diff', int((f2_ != (~vis_ if n3front_ is None else n3front_)).sum()), file=sys.stderr)
        _sect('paint')
        if os.environ.get('SR_D3CENTLOG'):
            ys_, xs_ = np.nonzero((((d3v >> 24) & 31) > 0)[:, W // 2 - 60:W // 2 + 60])
            print('D3C', getattr(self, 'cur_f', -1), int(passes[0]['hdr'][27]) if 0 in passes else -1, round(float(ys_.mean()), 1) if len(ys_) else -1, len(ys_), file=sys.stderr)
        if GAME == 'ASC' and not os.environ.get('SR_R1_OLDINTRO'):          # Addendum 121: Rush 1 act intro: the white card is a full-screen white 3D quad (with the black Sonic
            was_ = getattr(self, '_r1intro', 0); thr_ = (0.08 if was_ else 0.2) * H * W   # model in front) on the 3D screen only, so in the wide view it covered one screen-high band and the
            if was_ or np.count_nonzero(d3v & 0x1F000000) > thr_:            # stage showed above and below it. While that quad covers > 20 % of the view, every pixel without
                a3_ = (d3v >> 24) & 31; op3_ = a3_ > 0                        # 3D or a sprite takes the quad's white (Addendum 124: whiteness only when enough 3D exists)
                wh3_ = op3_ & ((d3v & 255) >= 240) & (((d3v >> 8) & 255) >= 240) & (((d3v >> 16) & 255) >= 240)
                nw_ = int(np.count_nonzero(wh3_))
            else: nw_ = 0
            self._r1intro = nw_ > thr_                                        # (next frame: centre pass 3D only, so the quad covers ~1/3 of the view)
            if was_ and not self._r1intro: self._r1post = 240                 # the card just ended: no white flash for the next 4 s
            if os.environ.get('SR_R1DBG'): print('R1', getattr(self, 'cur_f', -1), 'white3d', nw_, 'intro', self._r1intro, 'k', round(float(a3_[wh3_].mean()) / 31, 2) if nw_ else 0, 'post', getattr(self, '_r1post', 0), 'mb', self._mb, file=sys.stderr)
            if self._r1intro:                                             # (at the quad's opacity, so the fade-out to the stage stays smooth)
                k_ = float(a3_[wh3_].mean()) / 31.0
                self._r1k = k_
                if not canvas.flags.writeable: canvas = canvas.copy()
                fl_ = ~op3_ & ((objv >> 31) != 1)
                if k_ >= 0.99: canvas[fl_] = 255
                else: canvas[fl_] = (canvas[fl_].astype(np.float32) * (1 - k_) + 255 * k_).astype(np.uint8)
        if os.environ.get('SR_OBJHIST'):
            OBJH.append((((objv >> 31) == 1).sum(0), (((d3v >> 24) & 31) > 0).sum(0)))
        if os.environ.get('SR_OBJMASKLOG'):                                   # per-frame sprite mask (8x8 blocks) + view, for pop-in/flicker analysis (Addendum 36)
            om = ((objv >> 31) == 1) | (((d3v >> 24) & 31) > 0); bh_, bw_ = H // 8, W // 8
            blk = om[:bh_ * 8, :bw_ * 8].reshape(bh_, 8, bw_, 8).sum((1, 3)).astype(np.uint8)
            with open(os.environ['SR_OBJMASKLOG'], 'ab') as f_: f_.write(np.array([vx, vy, bh_, bw_], np.int32).tobytes() + blk.tobytes())
            with open(os.environ['SR_OBJMASKLOG'] + '.frames', 'a') as f_: f_.write('%d %d %d\n' % (getattr(self, 'cur_f', -1), vx, vy))   # Addendum 89: om record -> game frame
        if os.environ.get('SR_TVLOG'):                                        # terrain visibility per frame (Addendum 36): flicker finder
            tm = m7 | m8; hit = tm & (np.all(canvas == l7, -1) | np.all(canvas == l8, -1))
            with open(os.environ['SR_TVLOG'], 'a') as f_: f_.write('%d %d %d %s %d %d\n' % (vx, vy, int(tm.sum()), ','.join(str(prio[k]) for k in ('bg0', 'bg1', 'bg2', 'bg3')), int(hit.sum()), int(((d3v >> 24) & 31).astype(bool).sum())))
        if self.want_masks: self.lay = {'terrain': m7 | m8, 'obj': (objv >> 31) == 1, 'd3': ((d3v >> 24) & 31) > 0}   # --check only (Addendum 64)
        if os.environ.get('SR_OBJVDUMP'):
            from PIL import Image; o_ = objv.astype(np.uint32); Image.fromarray(np.stack([o_ & 255, (o_ >> 8) & 255, (o_ >> 16) & 255], -1).astype(np.uint8)).save(os.environ['SR_OBJVDUMP']); np.save(os.environ['SR_OBJVDUMP'] + '.npy', o_)
        if os.environ.get('SR_D3DUMP'):
            from PIL import Image; Image.fromarray(np.concatenate([(((d3v >> 24) & 31) > 0).astype(np.uint8) * 255, ((objv >> 31) == 1).astype(np.uint8) * 255], 0)).save(os.environ['SR_D3DUMP'])
        if self.want_masks: self.fgmask = (m7 | m8 | ((objv >> 31) == 1)) & ~self.lay['d3']                 # world-locked 2D pixels (terrain, sprites). Backdrop is parallax; 3D legitimately
                                                                                       # differs (perspective from a different camera position) and is reported separately (SR_LAYSTAT)
        view = canvas[:192, :256]
        if os.environ.get('SR_TALLYLOG'): print('TALLY', getattr(self, 'cur_f', -1), hex(int(h[30])), int(huds[0][0].sum()), int(huds[1][0].sum()), file=sys.stderr)
        if os.environ.get('SR_HUDSCAN'): self._hudscan(passes, huds, objv, H, W, ox, (int(round((cx - vx) / XK)), int(cy) - vy), etop)   # m226 scan: HUD masks / holes per frame
        hov_ = None
        for e in (1, 0):                                                      # HUD always top-left (drawn last), whichever screen the game put it on
            hm, hv = huds[e][0], huds[e][1]
            if e == 1: self.unsq_c0 = (W - int(round(W * 256 / 340))) // 2 if (GAME == 'BXS' and getattr(self, 'unsq', False)) else 0   # m149: "Unsqueezed" Colors view: the centre W*256/340 columns fill the window
            uc0_ = self.unsq_c0
            if GAME == 'BXS' and hm.any():                                    # Addendum 90: Colors HUD: rings top-left, time top-right, lives + boost gauge bottom-left of the view
                hy_, hx_ = np.nonzero(hm); vv_ = rgb_of(hv[hy_, hx_]); gy_, gx_ = hy_, hx_
                if not os.environ.get('SR_COL_HUDPIXSPLIT'):   # m211 (user: the multi-kill bonus still split depending on Sonic's height): each HUD piece (pixels within 3 px) moves as one, by its centre
                    lb_, nl_ = nd.label(nd.binary_dilation(hm, structure=_S3, iterations=2)); li_ = lb_[hy_, hx_]; cy_ = nd.mean(hy_.astype(np.float64), li_, np.arange(1, nl_ + 1)); cx_ = nd.mean(hx_.astype(np.float64), li_, np.arange(1, nl_ + 1)); gy_ = np.asarray(cy_)[li_ - 1].astype(np.int64); gx_ = np.asarray(cx_)[li_ - 1].astype(np.int64)
                    lc_ = np.zeros(nl_ + 1, bool); lc_[np.unique(li_[hx_ < 34])] = True; kp_ = lc_[li_]; gy_ = np.where(kp_, hy_, gy_); gx_ = np.where(kp_, hx_, gx_)   # (the left column - gauge, lives - keeps its per-pixel rule)
                if XK == 1.0:                                                   # m316: original ROM: the gauge (y 24-172) and the lives icon (from y 171 without a gauge, 176 with
                    l1_, n1_ = nd.label(hm[:, :34], structure=np.ones((3, 3), bool))   #  one) are told apart as connected pieces: a piece that starts above y 165 is the gauge
                    t1_ = np.full(n1_ + 1, 999); yy1_, xx1_ = np.nonzero(l1_); np.minimum.at(t1_, l1_[yy1_, xx1_], yy1_)
                    in1_ = hx_ < 34; gau_ = np.zeros(len(hy_), bool); gau_[in1_] = t1_[l1_[hy_[in1_], hx_[in1_]]] < 165
                else: gau_ = (gy_ < 169) & (gx_ < 26)
                ty_ = np.where((gy_ >= 96) & ~gau_, hy_ + (H - 192), hy_); tx_ = np.where((gy_ < 96) & (gx_ >= 128), hx_ + (W - 256) - uc0_, hx_ + uc0_); ty0_ = getattr(self, '_tuty0', {}).get(e) if getattr(self, '_nolr', False) else None; dl_ = ((hy_ >= ty0_) & ((hv[hy_, hx_] & 0x40000000) == 0)) if ty0_ is not None else np.zeros(len(hy_), bool); tx_ = np.where(dl_, hx_ + ox, tx_); ty_ = np.where(dl_, hy_ - (ty0_ or 0) + 2, ty_)   # (tutorials: the dialog stays centred at the view top) (Addendum 117: the boost gauge stays in one piece at the left edge, under the rings)
                if uc0_ and not os.environ.get('SR_COL_HUDSTRETCH'):           # m252 (user: the Colors HUD looks messy): Unsqueezed view - the HUD is not in the frame (it would be
                    hx2_ = np.where(dl_, tx_, np.where(tx_ >= W // 2, tx_ + uc0_, tx_ - uc0_))   # widened 340/256 with uneven pixel columns); it goes into an overlay
                    if hov_ is None: hov_ = np.zeros((H, W, 4), np.uint8)        # drawn after the crop and stretch, at the DS's own shape and margins
                    ok_ = (hx2_ >= 0) & (hx2_ < W); hov_[ty_[ok_], hx2_[ok_], :3] = vv_[ok_]; hov_[ty_[ok_], hx2_[ok_], 3] = 255
                else: canvas[ty_, tx_] = vv_
            elif hm.any() and getattr(self, '_nolr', False) and getattr(self, '_tuty0', {}).get(e) is not None:   # Addendum 118: Rush Adventure tutorial: Tails' dialog at the view top, centred
                ty0_ = self._tuty0[e]; hy_, hx_ = np.nonzero(hm); dl_ = (hy_ >= ty0_) & ((hv[hy_, hx_] & 0x40000000) == 0)
                view[hy_[~dl_], hx_[~dl_]] = rgb_of(hv[hy_[~dl_], hx_[~dl_]]); canvas[hy_[dl_] - ty0_ + 2, hx_[dl_] + ox] = rgb_of(hv[hy_[dl_], hx_[dl_]])
            elif hm.any() and GAME == 'ASC' and A.name[:3] in ('z81', 'z82') and H >= 384 and not os.environ.get('SR_R1_Z8LAPOLD') and _z8_lapscreen(hm):
                hy_, hx_ = np.nonzero(hm); canvas[hy_ + (H - 192), hx_] = rgb_of(hv[hy_, hx_])   # m228: Zone 8 race lap list (the screen without the HUD's core):
            else: view[hm] = rgb_of(hv[hm])                                     #  bottom-left of the view, as on the DS's other screen (it covered the gauge)
        self.realpos = (int(round((cx - vx) / XK)), int(cy) - vy)                           # canvas position of the real DS top screen (for --check)
        self._fade_vy = vy; r_ = self.fade(canvas, h, etop)
        if hov_ is not None: hov_[..., :3] = self.fade(hov_[..., :3], h, etop)   # m252: the HUD overlay fades with the frame
        self._fade_vy = None; _sect('tail', end=True)
        self.hires = None
        if n3st_['on']:                                                       # Addendum 135: the full-resolution frame (2D upscaled in whole steps, native 3D on top)
            fin_ = np.asarray(r_)
            if fin_.shape == n3paint_.shape:
                rec_on_ = n3st_.get('rec') is not None and n3st_.get('fn') is not None
                if rec_on_: N3MOD_.set_lut(n3st_['fn'].__name__, n3st_['fn'])
                if n3front_ is None:                                              # m165: one C pass (vis from the RGBA under-picture's alpha)
                    m_ = _SRF.hires_mask(fin_, n3paint_, vis_ if n3und_.ndim != 3 or n3und_.shape[2] != 4 else n3und_, n3st_['rec'] if rec_on_ else None, n3st_.get('drop'))
                else:
                    same_ = _rgb_same(fin_, n3paint_)                             # drawn after the layer mix (HUD, fades, intro card): stays 1x
                    m_ = (~n3front_ & same_).view(np.uint8)                       # (m133: channel xor, not .any(2): ~1.5 ms less)
                    if rec_on_: m_ |= (n3st_['rec'].astype(np.uint8) << 1)
                    if n3st_.get('drop') is not None: m_ |= (n3st_['drop'].astype(np.uint8) << 2)
                if n3st_.get('art') is not None and n3und_.ndim == 3 and n3und_.shape[2] == 4:   # m250: bit 3 = terrain on top of the mix without 3D and nothing drawn after the mix
                    m_ = m_ | ((((n3und_[..., 3] & 64) != 0) & _rgb_same(fin_, n3paint_)).view(np.uint8) << 3)
                    try: N3MOD_.set_art(n3st_['art'], int(round(XK * 256)))
                    except Exception as ex_: print('set_art', repr(ex_), file=sys.stderr)
                try:
                    if not (DGL['on'] and N3MOD_.shared()) and N3MOD_.has_async() and not os.environ.get('SR_OUT_HIRES'):   # m133: SDL path: read back one frame later (no stall)
                        self.hires = N3MOD_.hires_async(fin_, n3und_, m_, n3st_['shift'][0], n3st_['shift'][1], n3st_.get('rec') is not None, W, H, NATIVE_SCALE, getattr(self, '_ncomp', 0))
                    else: self.hires = N3MOD_.hires(fin_, n3und_, m_, n3st_['shift'][0], n3st_['shift'][1], n3st_.get('rec') is not None, W, H, NATIVE_SCALE, gpu_only=DGL['on'] and N3MOD_.shared())   # Addendum 140: stays on the GPU
                except Exception as e_: _n3fail(e_); self.hires = None
            _sect('native-hires')
        if os.environ.get('SR_GLITCHLOG'):                                    # debug (Addendum 124): a frame that disagrees with the previous one shifted by the camera move
            pg_ = getattr(self, '_glp', None); g_ = np.asarray(r_).astype(np.int16)
            if pg_ is not None and pg_[0].shape == g_.shape:
                dx_, dy_ = vx - pg_[1], vy - pg_[2]
                if abs(dx_) < 60 and abs(dy_) < 60:
                    a_ = g_[max(0, -dy_):H - max(0, dy_), max(0, -dx_):W - max(0, dx_)]; b_ = pg_[0][max(0, dy_):H - max(0, -dy_), max(0, dx_):W - max(0, -dx_)]
                    fr_ = float((np.abs(a_ - b_).max(2) > 60).mean())
                    if fr_ > float(os.environ.get('SR_GLITCH_T', '0.12')):
                        print('GLITCH', getattr(self, 'cur_f', -1), vx, vy, pg_[1], pg_[2], round(fr_, 3), A.name, h[26], file=sys.stderr)
                        from PIL import Image; Image.fromarray(np.concatenate([pg_[0], g_], 1).astype(np.uint8)).save(os.environ['SR_GLITCHLOG'] + '_%d.png' % getattr(self, 'cur_f', -1))
            self._glp = (g_, vx, vy)
        self._hires_src = r_ if self.hires is not None else None
        if os.environ.get('SR_HIRES_SAVE') and isinstance(self.hires, np.ndarray) and getattr(self, 'cur_f', -1) % int(os.environ.get('SR_HIRES_EVERY', '10')) == 0:   # debug (m193): the full-resolution picture
            from PIL import Image as _I; _h = self.hires; _I.fromarray(np.ascontiguousarray(N3MOD_.to_rgb(_h) if _h.shape[2] == 4 else _h[..., :3])).save(os.path.join(os.environ['SR_HIRES_SAVE'], 'h%05d.png' % getattr(self, 'cur_f', -1)))
        self._hudov = (r_, _hud_pieces(hov_)) if hov_ is not None else None   # m252: (frame, [(rgba, x, y)] in canvas px)
        if os.environ.get('SR_UNSQ_SHOT') and isinstance(self.hires, np.ndarray) and getattr(self, 'cur_f', -1) % int(os.environ.get('SR_HIRES_EVERY', '100')) == 0:   # debug (m252): the presented unsqueezed picture
            from PIL import Image as _I; _h = np.ascontiguousarray(self.hires[..., [2, 1, 0]] if self.hires.shape[2] == 4 else self.hires); _k = _h.shape[1] // W; _u = getattr(self, 'unsq_c0', 0) * _k
            _p = _I.fromarray(_h[:, _u:_h.shape[1] - _u]).resize((_h.shape[1], _h.shape[0]), _I.NEAREST)
            if os.environ.get('SR_UNSQ_SHOT_H'): _p = _p.resize((int(round(_p.size[0] * int(os.environ['SR_UNSQ_SHOT_H']) / _p.size[1])), int(os.environ['SR_UNSQ_SHOT_H'])), _I.NEAREST)   # (m291 test: a window height)
            if os.environ.get('SR_HUDPLLOG'): print('HUDPL', W, H, _p.size, [(q_[1], q_[2], q_[3], q_[0].shape) for q_ in _hud_place(self._hudov[1], 0, 0, _p.size[0], _p.size[1], W, H)] if self._hudov else None, file=sys.stderr)
            for pc_, x_, y_, n_ in (_hud_place(self._hudov[1], 0, 0, _p.size[0], _p.size[1], W, H) if self._hudov else ()): u_ = _hud_up(pc_, n_); _p.paste(_I.fromarray(u_), (x_, y_), _I.fromarray(u_[..., 3]))
            _p.save(os.path.join(os.environ['SR_UNSQ_SHOT'], 'u%05d.png' % getattr(self, 'cur_f', -1)))
        self._unsq_src = (r_, getattr(self, 'unsq_c0', 0))                    # m154: the crop belongs to this frame (the display reads it while the next compose runs)
        return r_
    def is_paused(self, passes):
        """The game shows a PAUSE banner sprite on the top screen; match its pixels (100% on pause frames, <= 66% on all others measured)."""
        if PAUSE_TPL is None: return False
        et = 0 if passes[0]['hdr'][5] & 0x8000 else 1
        obj = self.dense(passes[0], et, 'obj')[70:125, 80:180]; m = PAUSE_TPL[0] != 0
        if bool(((obj[m] & ~np.uint32(0x40000000)) == PAUSE_TPL[1][m]).mean() > 0.9): return True
        if 'rgb' in passes[0]:                                               # m163: the single emulator sends no (full) sprite capture in the arenas: match the banner
            pic_ = passes[0]['rgb'][et][70:125, 80:180].astype(np.int32)       #  against the DS screen picture (the banner's pixels are opaque sprite pixels)
            tc_ = PAUSE_TPL[1].astype(np.uint32); tr_ = np.stack([tc_ & 255, (tc_ >> 8) & 255, (tc_ >> 16) & 255], -1).astype(np.int32)
            if bool((np.abs(pic_[m] - tr_[m]).max(1) <= 16).mean() > 0.9): return True
            if GAME == 'ASC' and not os.environ.get('SR_PAUSE_OLD'): return self._pause_title(passes[0]['rgb'][et], m, tr_)
            return False
        return bool(((obj[m] & ~np.uint32(0x40000000)) == PAUSE_TPL[1][m]).mean() > 0.9)   # Addendum 65: ignore the HUD-palette mark bit (Addendum 63)
    def _pause_title(self, pic, m, tr_):
        """m232 (user: Rush 1 boss pause panel never shown): in story mode the game pauses with the PAUSE title over a CONTINUE / GO BACK
        menu, 24 px higher than the Level Select / time attack banner the template was cut from, so the banner never matched. The title box
        (template rows 20-31, columns 30-73: DS x 110-153) is now looked for at any height y 40-120 (story y 66, Level Select y 90). Cheap
        prefilter: the box's black corner, white inner corner and blue letter pixel down its left edge; full test only on those rows."""
        p_ = np.asarray(pic)
        c0_ = p_[40:121, 110].astype(np.int32); c1_ = p_[41:122, 111].astype(np.int32); c2_ = p_[42:123, 112].astype(np.int32)
        ys_ = np.nonzero((c0_.max(1) <= 16) & (c1_.min(1) >= 235) & (c2_[:, 2] >= 235) & (c2_[:, 0] <= 16))[0]
        if not len(ys_): return False
        sm_ = m[20:32, 30:74]; st_ = tr_[20:32, 30:74][sm_]
        for y_ in ys_[:4] + 40:
            w_ = p_[y_:y_ + 12, 110:154].astype(np.int32)
            if w_.shape[:2] == sm_.shape and bool((np.abs(w_[sm_] - st_).max(1) <= 16).mean() > 0.9): return True
        return False
    def sra_boss_sky(self, passes, W, H, ox, canvas):
        """SRA boss arenas: the sky is a 2D BG from bg/zNboss.bbg (1024-wide panorama), placed by matching the DS screen's sky rows against
        it (the game streams the BG map, so the scroll registers do not give it); rows 1:1 from the top.
        m184 (user perf log, Dino boss: one ~71 ms compose every 60 frames): the old search tried every horizontal place (512) at every
        vertical place (17 here, 65 / 81 in Blizzard Peaks / Pirates' Island) every 30th arena frame, and every horizontal place on all
        others (~4 ms). Now the match is tracked: each arena frame tries the current vertical place and one other in turn, each within
        +-32 px of the current horizontal place; the full search runs on the first frame and whenever the tracked match is poor
        (same threshold as before). SR_SKY_OLD=1: the old search; SR_SKYCMP=1 logs where the two disagree."""
        if os.environ.get('SR_SKY_OLD'): return self.sra_boss_sky_old(passes, W, H, ox, canvas)
        if os.environ.get('SR_SKYTIME'):
            t_ = time.perf_counter(); os.environ['SR_SKYTIME_IN'] = '1'; del os.environ['SR_SKYTIME']
            try: return self.sra_boss_sky(passes, W, H, ox, canvas)
            finally: os.environ['SR_SKYTIME'] = '1'; print('SKYT %d %.1f trk %s x %s y %s d %s' % (getattr(self, 'cur_f', -1), (time.perf_counter() - t_) * 1000, getattr(self, '_sky_trk', None), getattr(self, '_sky_x', None), getattr(self, '_sky_y', None), getattr(self, '_sky_dlast', None)), file=sys.stderr)
        r0 = passes[0]; tag = bytes(struct.pack('<2i', r0['hdr'][16], r0['hdr'][17])).split(b'.')[0].rstrip(b'\x00').decode('ascii', 'ignore')
        if getattr(self, '_sky_tag', None) != tag:
            self._sky_tag = tag; self._sky = None; self._sky_trk = None; self._sky_yi = 0
            self._sky_prog = None
            if hasattr(self, '_sky_b'): del self._sky_b
            if hasattr(self, '_sky_u'): del self._sky_u
            if hasattr(self, '_sky_dref'): del self._sky_dref
            try:
                if tag in _SKY_PRE: self._sky, self._sky_b = _SKY_PRE[tag].result()
                else: self._sky = v.decode_bbg(self.rom.read(f'bg/{tag}.bbg')).astype(np.int32)
            except Exception: self._sky = None
        sk = self._sky
        if sk is None or 'rgb' not in r0: return canvas
        if os.environ.get('SR_SKYCMP'): self._skycmp(passes, W, H, ox, canvas)
        ph_, pw_ = sk.shape[:2]
        ys = np.arange(4, 44, 4); xs = np.arange(0, 256, 4); rs = r0['rgb'][0][ys][:, xs].astype(np.int32); lim_ = 40 * rs.size   # (only the sampled pixels converted)
        yall_ = list(range(0, max(1, ph_ - 191), 4))
        def search_(ycands, xc, xs_=None, keep_=None):
            xs_ = xs if xs_ is None else xs_; rs_ = rs if xs_ is xs else rsub_(xs_)
            cols = (xs_[None, :] + xc[:, None]) % pw_; bd_ = None; out_ = []
            for y0 in ycands:
                diff = np.abs(sk[np.minimum(ys + y0, ph_ - 1)][:, cols].transpose(1, 0, 2, 3) - rs_[None]).sum(axis=(1, 2, 3))
                if keep_ is not None: out_.append((y0, diff))
                k = int(np.argmin(diff))
                if bd_ is None or diff[k] < bd_[0]: bd_ = (int(diff[k]), int(xc[k]) % pw_, y0)
            return (bd_, out_) if keep_ is not None else bd_
        def rsub_(xs_): return r0['rgb'][0][ys][:, xs_].astype(np.int32)
        def full_(ycands):                                                    # m225: progressive full search (user: hitch at the first frame of an
            if os.environ.get('SR_SKY_FULLOLD'): return search_(ycands, np.arange(0, pw_, 2))   #  arena: one 46-75 ms search). Coarse pass on
            if os.environ.get('SR_SKY_M224'):                                   #  the 8 px box-blurred panorama and screen rows (exact on all seven
                xs2_ = xs[::2]; xc_ = np.arange(0, pw_, 8); _, all_ = search_(ycands, xc_, xs2_, keep_=True)   #  panoramas in an offline test;
                cand_ = sorted(((int(d_[k_]), y0_, int(xc_[k_])) for y0_, d_ in all_ for k_ in np.argsort(d_)[:3]))[:8]   #  m224's 8 px pass
                bd_ = None                                                      #  missed on z5boss 15 / 25 and z2boss), spread over frames
                for _, y0_, x0_ in cand_:                                       #  (about 1 ms per vertical place, at most ~6 ms per frame),
                    r_ = search_((y0_,), x0_ + np.arange(-8, 10, 2))            #  then the best 24 places refined at full detail. Until it
                    if bd_ is None or r_[0] < bd_[0]: bd_ = r_                  #  finishes, the best place so far is used.
                return bd_
            pr_ = getattr(self, '_sky_prog', None)
            if pr_ is None:
                cur_ = getattr(self, '_sky_y', 0); q_ = sorted(ycands, key=lambda y_: (y_ != cur_, y_))   # the current height first
                pr_ = self._sky_prog = {'q': q_, 'c': []}
            if not hasattr(self, '_sky_b'):
                c_ = np.cumsum(np.concatenate([sk, sk[:, :8]], 1), 1, dtype=np.int32); self._sky_b = (c_[:, 8:] - c_[:, :-8]) >> 3
            skb_ = self._sky_b; row_ = r0['rgb'][0][ys].astype(np.int64); c_ = np.cumsum(np.concatenate([row_, row_[:, :8]], 1), 1)
            xsc_ = np.arange(0, 248, 8); rsb_ = ((c_[:, 8:] - c_[:, :-8]) // 8)[:, xsc_].astype(np.int32)
            xc_ = np.arange(0, pw_, 4); cols_ = (xsc_[None, :] + xc_[:, None]) % pw_; t0_ = time.perf_counter(); n_ = 0
            while pr_['q'] and (n_ < 2 or (time.perf_counter() - t0_) < 0.003):
                y0_ = pr_['q'].pop(0); n_ += 1
                d_ = np.abs(skb_[np.minimum(ys + y0_, ph_ - 1)][:, cols_].transpose(1, 0, 2, 3) - rsb_[None]).sum(axis=(1, 2, 3))
                pr_['c'].extend((int(d_[k_]), y0_, int(xc_[k_])) for k_ in (np.argpartition(d_, 3)[:3] if len(d_) > 3 else np.arange(len(d_))))   # m229: narrow panoramas (z6boss: 2 places)
            pr_['c'].sort(); done_ = not pr_['q']; bd_ = None
            rs3_ = []
            for _, y0_, x0_ in pr_['c'][:24 if done_ else 4]:
                r_ = search_((y0_,), x0_ + np.arange(-4, 6, 2)); rs3_.append(r_)
                if bd_ is None or r_[0] < bd_[0]: bd_ = r_
            if done_:                                                           # m229: the best 3 also +-4 / 8 px in y
                for r_ in sorted(rs3_)[:3]:
                    q_ = search_(tuple(y_ for y_ in (r_[2] - 8, r_[2] - 4, r_[2] + 4, r_[2] + 8) if y_ in yall_) or (r_[2],), r_[1] + np.arange(-4, 6, 2))
                    if q_ is not None and q_[0] < bd_[0]: bd_ = q_
            if done_: self._sky_prog = None
            return bd_
        sx0, sy0 = getattr(self, '_sky_x', 0), getattr(self, '_sky_y', 0)
        best = None
        mb_ = getattr(self, '_mb', None); flat_ = float(rs.reshape(-1, 3).std(0).max()) < 2.0
        fade_ = (mb_ is not None and mb_[1] >= 2 or flat_) and (hasattr(self, '_sky_x') or not os.environ.get('SR_SKY_M224')) and not os.environ.get('SR_SKY_M223')
        prog_ = getattr(self, '_sky_prog', None) is not None and not os.environ.get('SR_SKY_M224') and not os.environ.get('SR_SKY_FULLOLD')
        if fade_:
            pass                                                              # m224: fade / flat sky rows (death, retry, act end): keep the place (the
        elif prog_: best = full_(yall_)                                       #  match is meaningless there) (m225: also before the first place)
        elif getattr(self, '_sky_trk', False):                                #  match is meaningless there; it set off full searches every frame)
            k_ = -(-len(yall_) // 30); yc_ = [sy0]                             # enough other vertical places per frame to cover them all every 30 arena
            for _ in range(k_):                                                 #  frames (the old full re-check interval)
                self._sky_yi = (self._sky_yi + 1) % len(yall_)
                if yall_[self._sky_yi] not in yc_: yc_.append(yall_[self._sky_yi])
            best, all_ = search_(yc_, sx0 + np.arange(-32, 34, 2), keep_=True)
            if not os.environ.get('SR_SKY_M223'):                              # m224: ties (fog, plain sky) stay put: the current place is kept when it
                d0_ = int(all_[0][1][16])                                       #  matches about as well as the best one (it drifted 32 px per frame)
                if d0_ <= best[0] + max(rs.size // 2, best[0] // 40): best = (d0_, sx0 % pw_, sy0)
            dr_ = getattr(self, '_sky_dref', best[0])                          # lost: no match, or the match got much worse than while locked
            if best[0] >= lim_ or best[0] > max(4 * dr_, dr_ + 8 * rs.size): best = None   #  (a jump: the wrong place can still pass the limit)
        if best is None and not fade_ and not prog_:   # (m225: a progressive full search in progress continues above)
            fs_ = full_ if not os.environ.get('SR_SKY_M223') else (lambda yc: search_(yc, np.arange(0, pw_, 2)))
            cool_ = getattr(self, '_sky_cool', 0); self._sky_cool = max(0, cool_ - 1)
            if getattr(self, '_sky_trk', None) is None or not hasattr(self, '_sky_u'):   # first arena frame of the scene: one full search (load / fade)
                best = fs_(yall_); self._sky_u = 0
            elif self._sky_trk and cool_ == 0:                                  # tracking lost (the camera jumped): one full search now (rare: only
                best = fs_(yall_)                                               #  on a loss, never periodically); no match there: the slow rotation
                if best is not None and best[0] >= lim_ and not os.environ.get('SR_SKY_M223'): self._sky_cool = 30   # m224: and not again for 30 frames
            else:                                                               # no match yet (the Dino arena's sky never matches): one vertical place,
                self._sky_u += 1                                                #  all horizontal places, every 4th arena frame (~1 ms per frame on
                if self._sky_u % 4 == 0:                                        #  average, no spikes; the old code spent ~4 ms every frame and ~71 ms
                    self._sky_yi = (self._sky_yi + 1) % len(yall_); best = search_((yall_[self._sky_yi],), np.arange(0, pw_, 2))   #  every 60)
        self._sky_dlast = None if best is None else best[0]
        if best is not None and best[0] < lim_:
            self._sky_x, self._sky_y = best[1], best[2]; self._sky_trk = True
            self._sky_dref = best[0] if not hasattr(self, '_sky_dref') else min(best[0], self._sky_dref * 1.05 + 1)   # the locked match level (slowly forgetting)
        elif best is not None: self._sky_trk = False
        if os.environ.get('SR_SKYCMP'): print('SKYNEW', getattr(self, '_skyc', 0), getattr(self, '_sky_x', 0), getattr(self, '_sky_y', 0), 'd', (best[0] if best else -1), 'lim', lim_, 'trk', getattr(self, '_sky_trk', False), file=sys.stderr, flush=True)
        sx, sy = getattr(self, '_sky_x', 0), getattr(self, '_sky_y', 0)
        yy = np.minimum(np.arange(H) + sy, ph_ - 1); xx = (np.arange(W) - ox + sx) % pw_
        return sk[yy][:, xx].copy()
    def _skycmp(self, passes, W, H, ox, canvas):   # m184 (development): run the old search on a copy of its state and log disagreements
        st_ = {k_: getattr(self, k_, None) for k_ in ('_sky_x', '_sky_y', '_sky_n')}; o_ = getattr(self, '_skyo', None)
        if o_ is not None: self._sky_x, self._sky_y, self._sky_n = o_
        self.sra_boss_sky_old(passes, W, H, ox, canvas); self._skyo = (getattr(self, '_sky_x', 0), getattr(self, '_sky_y', 0), getattr(self, '_sky_n', 0))
        for k_, v_ in st_.items(): setattr(self, k_, v_) if v_ is not None else (delattr(self, k_) if hasattr(self, k_) else None)
        self._skyc = getattr(self, '_skyc', 0) + 1
        print('SKYCMP', self._skyc, 'old', self._skyo[0], self._skyo[1], file=sys.stderr, flush=True)
    def sra_boss_sky_old(self, passes, W, H, ox, canvas):
        """SRA boss arenas: the sky is a 2D BG from bg/zNboss.bbg (1024-wide panorama). Its horizontal position is found by matching the
        DS screen's sky rows against the panorama (the game streams the BG map, so the scroll registers do not give it); rows 1:1 from the top."""
        r0 = passes[0]; tag = bytes(struct.pack('<2i', r0['hdr'][16], r0['hdr'][17])).split(b'.')[0].rstrip(b'\x00').decode('ascii', 'ignore')
        if getattr(self, '_sky_tag', None) != tag:
            self._sky_tag = tag; self._sky = None
            try: self._sky = v.decode_bbg(self.rom.read(f'bg/{tag}.bbg')).astype(np.int32)
            except Exception: pass
        sk = self._sky
        if sk is None or 'rgb' not in r0: return canvas
        ph_, pw_ = sk.shape[:2]; real = r0['rgb'][0].astype(np.int32)
        ys = np.arange(4, 44, 4); xs = np.arange(0, 256, 4)
        rs = real[ys][:, xs]; best = (1e18, getattr(self, '_sky_x', 0))
        cand = np.arange(0, pw_, 2)
        cols = (xs[None, :] + cand[:, None]) % pw_                                   # (C, 64)
        sy = getattr(self, '_sky_y', 0); self._sky_n = getattr(self, '_sky_n', 0) + 1
        ycand = range(0, max(1, ph_ - 191), 4) if self._sky_n % 30 == 1 else (sy,)    # vertical position re-checked every 30 frames
        bestd = None
        for y0 in ycand:
            diff = np.abs(sk[np.minimum(ys + y0, ph_ - 1)][:, cols].transpose(1, 0, 2, 3) - rs[None]).sum(axis=(1, 2, 3))   # (C,)
            k = int(np.argmin(diff))
            if bestd is None or diff[k] < bestd: bestd, bx_, by_ = diff[k], int(cand[k]), y0
        if bestd < 40 * rs.size: self._sky_x, self._sky_y = bx_, by_
        sx, sy = getattr(self, '_sky_x', 0), getattr(self, '_sky_y', 0)
        yy = np.minimum(np.arange(H) + sy, ph_ - 1); xx = (np.arange(W) - ox + sx) % pw_
        return sk[yy][:, xx].copy()
    def compose_boss(self, passes):
        """Boss arena in true 16:9: only the 3D screen is shown. It is composed at native 192 rows and (W+1)//2 columns (341/342 for 16:9),
        then pixel-doubled to 384 rows. The bottom (status) screen is hidden; its boss panel is overlaid only while the game is paused."""
        if os.environ.get('SR_SYNCLOG') and len(passes) > 1:                    # Addendum 112: the desync check covers boss arenas too
            pp_ = {(int(r['hdr'][20]), int(r['hdr'][21])) for r in passes.values()}; self._sync = getattr(self, '_sync', [0, 0]); self._sync[0] += 1; self._sync[1] += len(pp_) > 1
            if len(pp_) > 1 and self._sync[1] <= 3: print('DESYNC boss', self._sync[0], sorted(pp_), file=sys.stderr)
        W0, H0, ox0 = self.W, self.H, self.ox; bw = (W0 + 1) // 2; self.W, self.H, self.ox = bw, 192, (bw - 256) // 2
        if GAME == 'A3Y' and not os.environ.get('SR_BOSSPH'):                 # Addendum 99: the arenas draw 3D for both screens in alternate frames; the action frame is
            a_ = passes[0].get((0, 'obj')); y_ = (a_[:, 0].astype(np.int64) >> 8) if a_ is not None and len(a_) else None   # the one whose engine A carries the
            hudn_ = int((((a_[:, 1].astype(np.uint32) & 0x40000000) != 0) & ((y_ < 24) | (y_ >= 168))).sum()) if y_ is not None else 0   # (Addendum 117: HUD pixels in the top / bottom
            ph_ = bool(passes[0]['hdr'][5] & 0x8000)                            # 24 rows only: the cannon's A prompt on the other screen flipped it). HUD. Some bosses move the fight (and the HUD) to the other screen (Coral Cave, ~40 s in):
            if hudn_ > 200: self._bossph = ph_                                   # follow the HUD's phase instead of a fixed one; frames without HUD keep the last known phase
            cf_ = int(passes[0]['hdr'][22]) & 3 if not os.environ.get('SR_NO_CANNON') else 0   # Addendum 117: boss cannon (z8boss): while Sonic is in it / flies at the boss
            self._cannon = 20 if cf_ else max(0, getattr(self, '_cannon', 0) - 1)               # (player flags, hdr[22]) show the other screen (the target), held 20 frames after
            want_ = getattr(self, '_bossph', not ph_) ^ (self._cannon > 0)
            if ph_ != want_ and getattr(self, '_boss_last', None) is not None:
                self.layout = 'boss'; self.bw = bw; self.W, self.H, self.ox = W0, H0, ox0; return self._boss_last
        elif GAME == 'ASC' and (int(passes[0]['hdr'][18]) & 0xFFFF) == 0x208 and not os.environ.get('SR_NO_RFBG'):   # Addendum 117: Rush 1 final boss: in the tunnel cut-scenes the
            ph_ = bool(passes[0]['hdr'][5] & 0x8000); lp_ = getattr(self, '_rfph', None); self._rfph = ph_   # game draws the 3D on both screens in alternate frames (POWCNT bit 15
            self._rfchg = (getattr(self, '_rfchg', 0) + 1) if lp_ is not None and ph_ != lp_ else 0        # toggles every frame): show one screen only, the one the next player uses
            self._rfst = getattr(self, '_rfst', 0) + 1 if self._rfchg == 0 else 0                          # (= the other screen than the last steady one: Sonic top / Blaze bottom;
            if self._rfst >= 30: self._rfsteady = ph_                                                     # no steady screen seen yet (state loaded in the cut-scene): top)
            if self._rfchg >= 2 or (self._rfchg == 1 and getattr(self, '_rfalt', False)):
                self._rfalt = True; want_ = (not self._rfsteady) if getattr(self, '_rfsteady', None) is not None else True
                if ph_ != want_ and getattr(self, '_boss_last', None) is not None:
                    self.layout = 'boss'; self.bw = bw; self.W, self.H, self.ox = W0, H0, ox0; return self._boss_last
            elif self._rfchg == 0: self._rfalt = False
        elif GAME in SRA_LIKE and bool(passes[0]['hdr'][5] & 0x8000) == (os.environ.get('SR_BOSSPH', '1') == '1') and getattr(self, '_boss_last', None) is not None:   # Addendum 83: SRA arenas draw 3D on both screens in
            self.W, self.H, self.ox = W0, H0, ox0; self.layout = 'boss'; self.bw = bw; return self._boss_last                # alternate frames (display capture); engine A on the bottom = the floor frame: keep the arena frame
        try:
            W, H, ox = self.W, self.H, self.ox; r0 = passes[0]; h = r0['hdr']
            rfin_ = GAME == 'ASC' and ((int(h[18]) & 0xFFFF) == 0x208 or bool(os.environ.get('SR_RF_FORCE'))) and all('rgb' in r_ for r_ in passes.values()) and not os.environ.get('SR_NO_RFBG')   # Addendum 117: Rush 1 final boss
            self._etop0 = GAME in SRA_LIKE or rfin_; etop = 0 if h[5] & 0x8000 or self._etop0 else 1   # (Rush 1 final boss: always engine A = the 3D screen; the game swaps screens in the tunnels)
            p3 = h[8] & 3; objv = self.place(passes, 'obj'); d3v = self.place(passes, 'd3')
            nb_ = NATIVE3D and 'w3d' in r0 and not os.environ.get('SR_NATIVE_NOBOSS') and not _n3fail(None)   # Addendum 136: boss arenas on the native 3D (centre worker's list, whole arena)
            bs_ = 2 * NATIVE_SCALE if (NATIVE_USE and NATIVE_SCALE > 1) else 1          # (the arena is 192 rows doubled to the 16:9 view: render at 2 S)
            if nb_:
                bas_ = NATIVE_USE and bs_ > 1 and not os.environ.get('SR_W3CMP') and not os.environ.get('SR_N3_SYNC')   # m132: no 1x readback in the arenas either
                sp_ = 0                                                       # m159: Rush 1 arenas: the Super lookup applied per polygon (player model IDs 32/33)
                if h[26] and not (h[31] & 1) and GAME == 'ASC' and h[28] != 1 and NATIVE_USE and not os.environ.get('SR_BOSS_SUPER_MASK') and hasattr(N3MOD_, 'set_super_ids'):   # m160: Sonic only (Blaze's model IDs differ: her arena colours use the m158 path)
                    try:
                        fn_ = blaze_recolor if h[28] == 1 else super_recolor; N3MOD_.set_lut(fn_.__name__ + ':poly', fn_, wide=False)
                        N3MOD_.set_super_ids(0, (1 << 0) | (1 << 1)); sp_ = 32; self._bpoly = True   # IDs 32, 33
                    except Exception: sp_ = 0
                if not sp_: self._bpoly = False
                try: nd3_ = N3MOD_.render(r0['w3d'], W, H, bs_, ox, 0, flags=(2 if bas_ else 0) | sp_)
                except Exception as e_: _n3fail(e_); nd3_ = d3v
                if nd3_ is None: nd3_ = d3v
                if os.environ.get('SR_W3CMP'):
                    os.makedirs(os.environ['SR_W3CMP'], exist_ok=True); np.savez_compressed(os.path.join(os.environ['SR_W3CMP'], 'b%05d.npz' % getattr(self, 'cur_f', 0)), ds=d3v, nat=nd3_, hdr=np.array(h))
                if NATIVE_USE: d3v = nd3_
            bhi_ = nb_ and NATIVE_USE and bs_ > 1; d3pre_ = d3v.copy() if bhi_ else None; brec_ = None
            if h[26] and getattr(self, '_bpoly', False) and NATIVE_USE:            # m159: already recoloured per polygon by the renderer (1x and 4x): no mask
                pass
            elif h[26] and not (h[31] & 1):                                   # (m174: the Super model is drawn as it is)
                brec_ = blaze_recolor if h[28] == 1 else (super_recolor_tex if GAME in SRA_LIKE and not os.environ.get('SR_SUPER_OLDRAMP') else super_recolor)
                rc_ = brec_(d3v)
                if not os.environ.get('SR_BOSS_SUPER_PIECES'): d3v = rc_; self._brecm = None   # m158: back to the m156 behaviour (the m157 piece filter flickered)
                else:                                                         # m157 (user): the Super colours leaked onto skies / the boss / scenery (the whole
                    ch_ = (rc_ != d3v) & (((d3v >> 24) & 31) > 0)              #  3D layer was recoloured). Only player-sized pieces of changed 3D are kept.
                    keep_ = np.zeros_like(ch_)
                    if ch_.any():
                        lb_, nl_ = nd.label(ch_); mx_ = int(os.environ.get('SR_BOSS_SUPER_MAX', '64'))
                        for i_, sl_ in enumerate(nd.find_objects(lb_), 1):
                            if sl_ is None: continue
                            if (sl_[0].stop - sl_[0].start) <= mx_ and (sl_[1].stop - sl_[1].start) <= mx_: keep_[sl_] |= (lb_[sl_] == i_)
                        keep_ &= ch_
                    d3v = np.where(keep_, rc_, d3v); self._brecm = keep_
            hud, o0 = self.hud_split(passes)
            if GAME in SRA_LIKE: hud = np.zeros_like(hud)   # Addendum 83: SRA boss HUD (rings/time/lives/boss bar) stays where the DS draws it; side workers hide every priority-0 sprite
            hy, hx = np.nonzero(hud); objv[hy, ox + hx] = 0
            et_h_ = 0 if r0['hdr'][5] & 0x8000 or getattr(self, '_etop0', False) else 1
            if (et_h_, 'objnh') in r0 and len(hy): objv[hy, ox + hx] = self.dref(r0, et_h_, 'objnh')[hy, hx]   # m142: arenas too: what the HUD covered (no hole)
            def bpaint_(d3v):
                canvas = np.zeros((H, W, 3), np.int32)
                if GAME == 'A3Y': canvas = self.sra_boss_sky(passes, W, H, ox, canvas)   # Addendum 83: sky panorama (BG) behind the 3D arena
                if rfin_:                                                         # Addendum 117: Rush 1 final boss: space backdrop = each worker's engine-A picture (BG only, shifted by D)
                    ds_ = sorted(passes)
                    for k_, D_ in enumerate(ds_):
                        rA_ = passes[D_]['rgb'][0 if passes[D_]['hdr'][5] & 0x8000 else 1]
                        lo_ = 0 if k_ == 0 else ox + ds_[k_ - 1] + 253; hi_ = W if k_ == len(ds_) - 1 else ox + D_ + 253; c0_ = ox + D_
                        a_, b_ = max(lo_, 0, c0_), min(hi_, W, c0_ + 256)
                        if b_ > a_: canvas[:, a_:b_] = rA_[:, a_ - c0_:b_ - c0_]
                    if len(ds_) == 1 and not os.environ.get('SR_RF_NOPAN'): canvas = self.rf_panorama(passes[ds_[0]], canvas, ox, W)   # m141: one emulator: the rest of the width from the BG map
                if _SRF is not None and getattr(_SRF, 'has_bpaint', False) and not os.environ.get('SR_BOSS_PYPAINT'):   # m165: one C pass (same mix)
                    c_, u_, cv_ = _SRF.boss_paint(canvas, d3v, objv, p3, bhi_)
                    return (c_, (u_, cv_)) if bhi_ else c_
                und = canvas.copy() if bhi_ else None; cov = np.zeros((H, W), bool) if bhi_ else None   # Addendum 139: the picture without 3D and the
                for p in (3, 2, 1, 0):                                                                      #  'opaque 3D would show' mask in the same pass
                    if p3 == p:
                        a = (d3v >> 24) & 31; m = a > 0; rgb = rgb_of(d3v); af = a[..., None].astype(np.int32)
                        canvas = np.where(m[..., None], (af * rgb + (31 - af) * canvas) // 31, canvas)
                        if cov is not None: cov[...] = True
                    om = ((objv >> 31) == 1) & (((objv >> 24) & 3) == p)
                    if om.any():
                        so_ = rgb_of(objv)[om]; canvas[om] = so_
                        if und is not None: und[om] = so_; cov[om] = False
                if bhi_: return canvas.astype(np.uint8), (und.astype(np.uint8), cov)
                return canvas.astype(np.uint8)
            if bhi_:
                canvas, (bund_, bvis_) = bpaint_(d3v); bfront_ = ~bvis_; bpaint0_ = canvas.copy()
                if os.environ.get('SR_N3_CHECK'):
                    bhi_ = False; u2_ = bpaint_(np.zeros_like(d3v)); pr_ = bpaint_(np.full_like(d3v, np.uint32(0x1F00FFF0))); bhi_ = True
                    f2_ = ~((pr_[..., 0] == 0xF0) & (pr_[..., 1] == 0xFF) & (pr_[..., 2] == 0))
                    print('N3CHECK boss und_diff', int((u2_ != bund_).any(2).sum()), 'front_diff', int((f2_ != bfront_).sum()), file=sys.stderr)
            else: canvas = bpaint_(d3v)
            view = canvas[:192, :256]; view[hud] = rgb_of(o0[hud])   # m165: colours of the HUD pixels only                           # HUD left-anchored at the screen's left edge, like the stage frame
            canvas = self.fade(canvas, h, etop)
            self.paused = self.is_paused(passes) and not rfin_
            bhires_ = None
            if bhi_ and (not self.paused or not os.environ.get('SR_BPANEL_OLD')):   # Addendum 136: the full-resolution arena frame (m231: paused frames too; the
                                                                               #  boss panel is drawn over it by the window - paused 1x frames had no side 3D)
                m_ = (~bfront_ & _rgb_same(np.asarray(canvas), bpaint0_)).view(np.uint8)
                use_ = False
                if brec_ is not None:
                    bm_ = getattr(self, '_brecm', None); bm_ = (((d3v >> 24) & 31) > 0) if bm_ is None else bm_   # m157: the player-sized pieces only
                    N3MOD_.set_lut(brec_.__name__ + ':boss', brec_, wide=False); m_ |= (_dilate_box(bm_, 6).astype(np.uint8) << 1); use_ = True
                try: bhires_ = N3MOD_.hires(np.asarray(canvas, np.uint8), bund_, m_, 0, 0, use_, W, H, bs_, gpu_only=DGL['on'] and N3MOD_.shared())
                except Exception as e_: _n3fail(e_); bhires_ = None   # (Addendum 117: no boss panel in the Rush 1 final boss: its other screen is the VS banner)
        finally: self.W, self.H, self.ox = W0, H0, ox0; self._etop0 = False
        out = _up2(canvas)                                                    # m165: columns first (same array)
        self._bdd = getattr(self, '_bdd', 0) + 1
        if os.environ.get('SR_BOSSDUMP') and self._bdd == 300: from PIL import Image; Image.fromarray(out).save(os.environ['SR_BOSSDUMP']); print('BOSSDUMP', {D: [int(np.count_nonzero(self.dense(r, e, k))) for e in (0, 1) for k in ('d3', 'obj')] for D, r in passes.items()}, 'canvas', float(canvas.mean()), 'p3', int(h[8] & 3), [hex(int(x)) for x in np.unique(self.dense(passes[0], 0, 'd3'))[-4:]], [hex(int(x)) for x in np.unique(self.dense(passes[0], 0, 'obj'))[-4:]], 'etop', etop, file=sys.stderr)
        if self.paused:                                                                                # boss health panel on pause
            panel = r0['rgb'][1][44:142, 6:130]; ph, pw = panel.shape[:2]
            if os.environ.get('SR_BPANEL_DUMP'): from PIL import Image; Image.fromarray(np.asarray(r0['rgb'][1], np.uint8)).save(os.environ['SR_BPANEL_DUMP'])   # m231 debug
            yi = (np.arange(int(ph * 1.5)) * 2 // 3); xi = (np.arange(int(pw * 1.5)) * 2 // 3); big = panel[yi][:, xi]
            y0 = out.shape[0] - big.shape[0] - 12; x0 = out.shape[1] - big.shape[1] - 12; out[y0:y0 + big.shape[0], x0:x0 + big.shape[1]] = big
            bg_ = np.empty(big.shape[:2] + (4,), np.uint8); bg_[..., 0] = big[..., 2]; bg_[..., 1] = big[..., 1]; bg_[..., 2] = big[..., 0]; bg_[..., 3] = 255
            self._bpanel = (np.ascontiguousarray(big), x0, y0, out.shape[1], out.shape[0], bg_)   # m231: also drawn over the full-resolution frame (window; BGRA there)
        else: self._bpanel = None
        self.layout = 'boss'; self.bw = bw
        if GAME in SRA_LIKE or (GAME == 'ASC' and (int(h[18]) & 0xFFFF) == 0x208): self._boss_last = out
        self.hires = locals().get('bhires_'); self._hires_src = out if self.hires is not None else None   # Addendum 136 (alternate-phase frames return _boss_last: the last hi-res frame stays)
        if os.environ.get('SR_BOSSLN') and self._bdd % 60 == 0: L_ = passes[0]['lines']; print('BOSSLN', [ [int(L_[0, y, k]) for k in (0,1,2,3,4,5,6,7,13,14,15)] for y in (0, 60, 120, 180)], 'bg', [hex(int(h[8 + k]) & 0xffff) for k in range(4)], file=sys.stderr)
        return out


def stage_index(name):
    """flat stage index used by the game: (zone-1)*3 + (act-1); zone letter f = final zone (index 27 + act-1 is probed, see SR_IDX)."""
    if 'SR_IDX' in os.environ: return int(os.environ['SR_IDX'])
    z = name[1]; zz = 9 if z == 'f' else int(z); return (zz - 1) * 3 + int(name[2]) - 1

NAMES = {'A': 'A', 'B': 'B', 'x': 'X', 'y': 'Y', 'L': 'L', 'R': 'R', 'S': 'Start', 's': 'Select', 'U': 'Up', 'D': 'Down', 'l': 'Left', 'r': 'Right'}
def pad_test():
    """--pad-test: shows which DS buttons the keyboard and every connected pad produce. Esc quits."""
    import pygame; pygame.init(); scr = pygame.display.set_mode((560, 220)); pygame.display.set_caption('Sonic Rush pad test (Esc quits)')
    msgs = deque(maxlen=6); pads = inp.Pads(pygame, log=lambda m: (print(m), msgs.append(m))); font = pygame.font.Font(None, 24); clock = pygame.time.Clock()
    while True:
        for ev in pygame.event.get():
            pads.handle(ev)
            if ev.type == pygame.QUIT or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE): pygame.quit(); return
        held = pygame.key.get_pressed(); k = set(c for n, c in inp.KEYMAP.items() if held[pygame.key.key_code(n)]) | set(pads.poll())
        for e in pads.take_edges():
            if e == 'toggle': msgs.append('menu toggle (F2) pressed')
        scr.fill((20, 20, 40)); y = 10
        for line in ['pads: %d mapped, %d generic' % (len(pads.ctl), len(pads.joy)), 'DS buttons held: ' + (' '.join(NAMES[c] for c in sorted(k)) or '-'), ''] + list(msgs):
            scr.blit(font.render(line, True, (230, 230, 230)), (10, y)); y += 26
        pygame.display.flip(); clock.tick(60)

import concurrent.futures as _cf
_CEX = _cf.ThreadPoolExecutor(1)
class _SrFast:
    """Addendum 127: native helpers (wide/native/srfast.so|.dll, ctypes); None when missing (numpy code runs)."""
    def __init__(self, path):
        import ctypes; self.c = ctypes; self.L = ctypes.CDLL(path); P = ctypes.c_void_p; I = ctypes.c_int
        self.L.sr_place.argtypes = [P, P, I, P, P, P, P, P, P, I, I, I, I, I, I, I, I, P, P]; self.L.sr_place.restype = None
        self.L.sr_long_runs.argtypes = [P, I, I, I, P, P]; self.L.sr_long_runs.restype = I
        D_ = ctypes.c_double; self.L.sr_aura.argtypes = [P, P, P, I, I, D_, D_, D_, I, P]; self.L.sr_aura.restype = None
        try: self.L.sr_screen_masks.argtypes = [P, P, I, I, P, P]; self.L.sr_screen_masks.restype = I; self.has_masks = True
        except AttributeError: self.has_masks = False
        try: self.L.sr_hires_mask.argtypes = [P, P, P, I, I, P, P, I, P]; self.L.sr_hires_mask.restype = None; self.has_hmask = True
        except AttributeError: self.has_hmask = False
        try: self.L.sr_tile_boxes.argtypes = [P, I, I, P, I]; self.L.sr_tile_boxes.restype = I; self.has_tboxes = True
        except AttributeError: self.has_tboxes = False
        try: self.L.sr_match_score.argtypes = [P, P, I, I, P, P]; self.L.sr_match_score.restype = I; self.has_match = True
        except AttributeError: self.has_match = False
        try: self.L.sr_bright.argtypes = [P, I, I, P, I, I, I, I, I, I, P]; self.L.sr_bright.restype = None; self.has_bright = True
        except AttributeError: self.has_bright = False
        try: self.L.sr_boss_paint.argtypes = [P, P, P, I, I, P, P, P]; self.L.sr_boss_paint.restype = None; self.has_bpaint = True
        except AttributeError: self.has_bpaint = False
    def boss_paint(self, base, d3v, objv, p3, want_und):
        """m165: compose_boss' layer mix (see sr_boss_paint): (canvas uint8, und uint8 or None, cov bool or None)."""
        base = np.ascontiguousarray(base, dtype=np.int32); d3v = np.ascontiguousarray(d3v, dtype=np.uint32); objv = np.ascontiguousarray(objv, dtype=np.uint32)
        h, w = d3v.shape; c = np.empty((h, w, 3), np.uint8); u = np.empty((h, w, 3), np.uint8) if want_und else None; cv = np.empty((h, w), np.uint8) if want_und else None
        self.L.sr_boss_paint(base.ctypes.data, d3v.ctypes.data, objv.ctypes.data, h * w, int(p3), c.ctypes.data, self._p(u), self._p(cv), )
        return c, u, (cv.view(bool) if cv is not None else None)
    def match_score(self, n1, S):
        """m165: (opaque count, ok count, sampled count) of screen_hires' match test (see sr_match_score)."""
        n1 = np.ascontiguousarray(n1, dtype=np.uint32); S = np.ascontiguousarray(S, dtype=np.uint8); a_ = np.zeros(2, np.int32)
        c_ = self.L.sr_match_score(n1.ctypes.data, S.ctypes.data, n1.shape[0], n1.shape[1], a_.ctypes.data, a_.ctypes.data + 4); return int(c_), int(a_[0]), int(a_[1])
    def tile_boxes(self, m):
        """m165: [(y0, y1, x0, x1)] of the HUD mask's elements (see sr_tile_boxes), or None."""
        m = np.ascontiguousarray(m).view(np.uint8); o_ = np.empty(4 * 256, np.int32); n_ = self.L.sr_tile_boxes(m.ctypes.data, m.shape[0], m.shape[1], o_.ctypes.data, 256)
        return None if n_ < 0 or n_ >= 256 else [tuple(int(v) for v in o_[4 * k:4 * k + 4]) for k in range(n_)]
    def hires_mask(self, fin, pnt, vis, rec, drop):
        """m165: (H, W) uint8 mask for native3d.hires (see sr_hires_mask). vis: (H, W) bool or the painter's (H, W, 4) RGBA under-picture (alpha = visible)."""
        fin = np.ascontiguousarray(fin, np.uint8); pnt = np.ascontiguousarray(pnt, np.uint8); h, w = fin.shape[:2]
        if vis.ndim == 3: vb, vs, vt = np.ascontiguousarray(vis, np.uint8), 4, 127; vp = vb.ctypes.data + 3
        else: vb, vs, vt = np.ascontiguousarray(vis).view(np.uint8), 1, 0; vp = vb.ctypes.data
        r_ = None if rec is None else np.ascontiguousarray(rec).view(np.uint8); d_ = None if drop is None else np.ascontiguousarray(drop).view(np.uint8)
        out = np.empty((h, w), np.uint8); self.L.sr_hires_mask(fin.ctypes.data, pnt.ctypes.data, vp, vs, vt, self._p(r_), self._p(d_), h * w, out.ctypes.data); return out
    def screen_masks(self, n1, S):
        n1 = np.ascontiguousarray(n1, dtype=np.uint32); S = np.ascontiguousarray(S, dtype=np.uint8); h, w = n1.shape
        und = np.empty((h, w, 3), np.uint8); show = np.empty((h, w), np.uint8)
        return (und, show) if self.L.sr_screen_masks(n1.ctypes.data, S.ctypes.data, h, w, und.ctypes.data, show.ctypes.data) == 0 else None
    def _p(self, a): return None if a is None else a.ctypes.data
    def aura(self, so, pal, near, pcy, pcx, prad, newc):
        so = np.ascontiguousarray(so, dtype=np.uint8); pal = np.ascontiguousarray(pal, dtype=np.uint8); near = np.ascontiguousarray(near, dtype=np.uint8); out = np.empty(so.shape, np.uint8)
        self.L.sr_aura(so.ctypes.data, pal.ctypes.data, near.ctypes.data, so.shape[0], so.shape[1], self.c.c_double(pcy), self.c.c_double(pcx), self.c.c_double(prad), int(newc), out.ctypes.data); return out.view(bool)
    def place(self, idx, val, dimg, ref0, refm, reff, need, box, fl, r0, c0, xs0c, xs1c, nr, H, W, out, st):
        self.L.sr_place(self._p(idx), self._p(val), len(idx), self._p(dimg), self._p(ref0), self._p(refm), self._p(reff), self._p(need), self._p(box), fl, r0, c0, xs0c, xs1c, nr, H, W, self._p(out), self._p(st))
    def long_runs(self, img, n, rows):
        img = np.ascontiguousarray(img, dtype=np.uint32); out = np.empty(img.shape, np.uint8); r_ = None if rows is None else np.ascontiguousarray(rows, dtype=np.uint8)
        self.L.sr_long_runs(img.ctypes.data, img.shape[0], img.shape[1], n, self._p(r_), out.ctypes.data); return out.view(bool)
def _load_srfast():
    if os.environ.get('SR_NO_NATIVE'): return None
    d_ = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'native')
    for n_ in (('srfast.dll',) if sys.platform == 'win32' else ('srfast.so',)):
        if os.path.exists(os.path.join(d_, n_)):
            try: return _SrFast(os.path.join(d_, n_))
            except Exception as e_: print('native helpers not loaded:', e_, file=sys.stderr)
    return None
_SRF = _load_srfast()
PFW = deque(maxlen=60); PERFLOG = [None]; RESYNC = {'phase': 0}   # Addendum 125: F3 overlay per-frame times; F3 on also appends them to wide/perf_log.txt
_PCMA = []
class _Lazy:   # m165: a compose job run only if its result is asked for
    def __init__(self, fn, *a): self.fn, self.a, self.done, self.v = fn, a, False, None
    def result(self):
        if not self.done: self.v = self.fn(*self.a); self.done = True
        return self.v
class _Inline:   # SR_SERIAL_JOBS=1 (Addendum 118): compose jobs run inline (profiling)
    class _R:
        def __init__(self, v): self.v = v
        def result(self): return self.v
    def submit(self, fn, *a): return _Inline._R(fn(*a))
_PP = _cf.ThreadPoolExecutor(4) if os.environ.get('SR_PARALLEL_JOBS') else _Inline()   # Addendum 124: serial by default: the jobs are many small numpy calls holding the GIL; threads only contended (Altitude Limit replay 13.8 -> 12.6 ms)   # Addendum 64: parallel compose jobs
_GCS = {'last': None, 'n': 0}
def _gc_scene(scene):
    """m165: frame pacing. Python's full garbage collections walk every long-lived object (ROM tables, stage assets, caches) and
    stall the compose thread for several ms at random moments. Three frames into each new scene (the fade / load frames) the
    collector runs once and freezes what is alive then, so later automatic collections only see the objects made since.
    SR_GC_DEFAULT=1: Python's default behaviour."""
    if os.environ.get('SR_GC_DEFAULT'): return
    s_ = _GCS
    if scene != s_['last']: s_['last'] = scene; s_['n'] = 0; return
    s_['n'] += 1
    if s_['n'] == 3:
        import gc; t_ = time.perf_counter(); gc.unfreeze(); gc.collect(); gc.freeze()
        if os.environ.get('SR_GCLOG'): print('GC freeze', scene, '%.1f ms' % ((time.perf_counter() - t_) * 1000), gc.get_freeze_count(), file=sys.stderr)
_CPROF = [None, 0]
if os.environ.get('SR_GCTIME'):   # m183 (development): log every garbage collection over 2 ms (generation, ms, objects collected)
    import gc as _gc_dbg; _GCT = [0.0]
    def _gc_cb(ph_, inf_):
        if ph_ == 'start': _GCT[0] = time.perf_counter()
        elif (time.perf_counter() - _GCT[0]) > 0.002: print('GCTIME gen %d %.1f ms collected %d (tracked %d)' % (inf_['generation'], (time.perf_counter() - _GCT[0]) * 1000, inf_['collected'], len(_gc_dbg.get_objects())), file=sys.stderr, flush=True)
    _gc_dbg.callbacks.append(_gc_cb)
def _timed(fn, *x):
    if os.environ.get('SR_CPROF') and _CPROF[0] is None:   # m165 (development): cProfile of the compose thread, dumped at exit
        import cProfile, atexit; _CPROF[0] = cProfile.Profile(); atexit.register(lambda: _CPROF[0].dump_stats(os.environ['SR_CPROF']))
    if _CPROF[0] is not None and _CPROF[1] < int(os.environ.get('SR_CPROF_SKIP', '0')):
        _CPROF[1] += 1; t_ = time.time(); r_ = fn(*x); return r_, time.time() - t_
    if _CPROF[0] is not None: _CPROF[0].enable()
    t_ = time.time(); r_ = fn(*x); d_ = time.time() - t_
    if _CPROF[0] is not None: _CPROF[0].disable()
    return r_, d_
WLINELOG = open(os.environ['SR_WLINELOG'], 'a') if os.environ.get('SR_WLINELOG') else None
BDXLOG = open(os.environ['SR_BDXLOG'], 'a') if os.environ.get('SR_BDXLOG') else None
def SRA_BDZ(W):
    """m168: Rush Adventure backdrop zoom: the smallest whole factor that makes the 256-wide picture at least as wide as the view (683: 3), so it is
    never shown one and a half times or more across it. SR_SRA_BDZ=n forces it (1 = the m167 1:1 picture)."""
    z_ = os.environ.get('SR_SRA_BDZ')
    return int(z_) if z_ else max(1, -(-W // 256))
def SRA_BDDS():
    """Addendum 118: Rush Adventure backdrop as the DS shows it: 1x, each view row from the DS screen nearest to it (its per-line BG1 rows),
    continued past that screen inside its picture band. SR_SRA_BDZOOMED=1: the m80-m105 zoomed single-anchor picture."""
    return GAME == 'A3Y' and not os.environ.get('SR_SRA_BDZOOMED') or bool(os.environ.get('SR_SRA_BD2'))
def game_globals():
    """Per-game module settings (also used by the offline replay benchmark, Addendum 117)."""
    if GAME == 'BXS':                                                         # Addendum 90: Colors HUD zones (engine A, bottom screen): rings/time bar, lives + boost gauge bottom-left
        globals()['XK'] = 1.0                                                 # (until the worker reports the ROM's own stage scale, see main)
        _col_zones()
    if GAME == 'A3Y': globals()['LEVELS'] = list(range(len(SRA_STAGES)))
    if GAME == 'BXS': globals()['LEVELS'] = list(range(len(COL_STAGES))); globals()['STAGE_RE'] = r'z[0-9f][0-9t]?|m[0-9][0-9]|rz[0-9][0-9]' + ('|zt[0-9]' if os.environ.get('SR_COL_TUTWIDE', '1') != '0' else '')   # Addendum 117: tutorials in 16:9 by default (SR_COL_TUTWIDE=0: DS screens)
def _instrument_perf():
    """m183 (user perf logs: Rush Adventure Dino boss, one compose of ~73 ms every 60 frames, outside every logged section): while F3
    records (or SR_SECT=1), the perf log line also gets the time of these functions this frame ('f-<name>=ms') and of Python's garbage
    collections ('gc=ms'), so the next long frame names its cause. Off when F3 is off (one flag test per call)."""
    import functools, gc
    def wrap(owner, name, label):
        fn_ = getattr(owner, name, None)
        if fn_ is None or getattr(fn_, '_m183', False): return
        @functools.wraps(fn_)
        def w_(*a_, **k_):
            if not _SECT['on']: return fn_(*a_, **k_)
            t_ = time.perf_counter()
            try: return fn_(*a_, **k_)
            finally: k2_ = 'f-' + label; _SECT['acc'][k2_] = _SECT['acc'].get(k2_, 0.0) + time.perf_counter() - t_
        w_._m183 = True; setattr(owner, name, w_)
    for n_ in ('_compose', 'compose_boss', 'compose_view', 'place', 'place_view', 'hud_split', 'fade', 'is_paused', 'sra_boss_sky', 'dense', 'col_match_bg'):
        wrap(Compositor, n_, n_.strip('_'))
    for n_ in ('render', 'fetch', 'hires', 'present', 'overlay', 'set_lut', 'up_bgra'):
        wrap(N3MOD_, n_, 'n3.' + n_)
    g_ = globals()
    for n_ in ('screen_hires', '_join_screens', 'paint_layers'):
        if n_ in g_:
            f0_ = g_[n_]
            def mk_(f0_, n_):
                def w_(*a_, **k_):
                    if not _SECT['on']: return f0_(*a_, **k_)
                    t_ = time.perf_counter()
                    try: return f0_(*a_, **k_)
                    finally: k2_ = 'f-' + n_.strip('_'); _SECT['acc'][k2_] = _SECT['acc'].get(k2_, 0.0) + time.perf_counter() - t_
                return w_
            g_[n_] = mk_(f0_, n_)
    for k_ in ['gc0', 'gc1', 'gc2'] + ['f-' + n_.strip('_') for n_ in ('_compose', 'compose_boss', 'compose_view', 'place', 'place_view', 'hud_split', 'fade', 'is_paused', 'sra_boss_sky', 'dense', 'col_match_bg', 'screen_hires', '_join_screens', 'paint_layers')] + ['f-n3.' + n_ for n_ in ('render', 'fetch', 'hires', 'present', 'overlay', 'set_lut', 'up_bgra')]:
        _SECT['acc'].setdefault(k_, 0.0)   # m184: every key exists before the game runs (no dict growth while another thread iterates it)
    T_ = [0.0]
    def cb_(ph_, inf_):
        if not _SECT['on']: return
        if ph_ == 'start': T_[0] = time.perf_counter()
        else: _SECT['acc']['gc%d' % inf_['generation']] = _SECT['acc'].get('gc%d' % inf_['generation'], 0.0) + time.perf_counter() - T_[0]
    gc.callbacks.append(cb_)
def main():
    try: sys.setswitchinterval(float(os.environ.get('SR_GIL_SWITCH', '0.0005')))   # m151: compose thread gets the interpreter back within 0.5 ms after each native call (default 5 ms: ~9 ms of waiting per frame in the user's 4x logs)
    except Exception: pass
    ap = argparse.ArgumentParser(); ap.add_argument('rom'); ap.add_argument('--exe', default='melonDS/wideworker')
    ap.add_argument('--script'); ap.add_argument('--frames', type=int, default=0); ap.add_argument('--out'); ap.add_argument('--aspect', default='16:9', help='target aspect of stage view at 384 px height: 16:9 (default, 683 px), 21:9 (896), 32:9 (1365) ...'); ap.add_argument('--width', type=int, default=0, help='override the canvas width in px')
    ap.add_argument('--from', dest='start', type=int, default=0, help='first frame to save'); ap.add_argument('--every', type=int, default=2); ap.add_argument('--check', action='store_true')
    ap.add_argument('--scale', type=int, default=2); ap.add_argument('--stage', help='jump straight to a stage by poking zone/act during the menu->stage transition, e.g. z13 (boss), z22'); ap.add_argument('--intro', help='script played until --handoff, then keyboard'); ap.add_argument('--handoff', type=int, default=0)
    ap.add_argument('--camera', default='sonic', choices=['sonic', 'ds'], help='sonic: single-screen camera centred on Sonic (default); ds: old view (DS top camera, inter-screen gap)')
    ap.add_argument('--save', help='cartridge save file (default: ROM name with .sav, next to the ROM)')
    ap.add_argument('--no-save', action='store_true', help='do not load or write a save')
    ap.add_argument('--mute', action='store_true', help='no sound')
    ap.add_argument('--jump-at', default='', help='test: FRAME:INDEX requests Level Select entry INDEX (0-23) at FRAME')
    ap.add_argument('--save-state-at', dest='save_state_at', type=int, default=0, help='test: save state at this frame')
    ap.add_argument('--load-state-at', dest='load_state_at', type=int, default=0, help='test: load the F5 save state at this frame')
    ap.add_argument('--cheats', default='', help='comma list enabled from the start: super, emeralds, rings, boost, lives, time, bosswide (same as the F2 menu)')
    ap.add_argument('--no-pipeline', dest='pipeline', action='store_false', help='run workers and compositor strictly in turn (debug)')
    ap.add_argument('--no-d3fix', action='store_true', help='do not re-align the 3D layer (one frame older) to the 2D view')
    ap.add_argument('--pad-test', action='store_true', help='open a window, list gamepads and show the DS buttons each press maps to; no game')
    ap.add_argument('--vlag', type=int, default=None, help='frames between sending a view and seeing its sprites (display lag)')
    a = ap.parse_args()
    if a.pad_test: pad_test(); return
    if a.stage:   # flat stage index = (zone-1)*3 + (act-1), stored as zone byte 0 / act byte N at 0x022C457C/D; poked while the menu hands over to the stage
        idx = stage_index(a.stage)
        zz_ = 8 if a.stage[1] == 'f' else int(a.stage[1]) - 1                                       # zone byte = zone-1, act byte = act-1 (as the game stores them)
        val = int(os.environ['SR_POKEVAL'], 16) if 'SR_POKEVAL' in os.environ else (zz_ | ((int(a.stage[2]) - 1) << 8))
        os.environ['SR_POKES'] = ','.join(['%d:22c457c:%x' % (f, val) for f in range(803, 891, 2)] + ([os.environ['SR_POKES']] if os.environ.get('SR_POKES') else []))   # keep user pokes (Addendum 38)
    if not a.width: n_, d_ = (int(x) for x in a.aspect.split(':')); a.width = int(round(384 * n_ / d_))
    _instrument_perf()   # m183: per-function times and garbage collections in the F3 perf log
    if not os.environ.get('SR_SUPER_SFX') == '0': _sfx_prepare(os.path.dirname(os.path.abspath(a.rom)))   # m289
    rom = v.Rom(a.rom); comp = Compositor(rom, a.width); comp.want_masks = bool(a.check); globals()['GAME'] = rom.d[12:15].decode('ascii', 'ignore')
    game_globals()
    if not X2_MODE: globals()['X2_MODE'] = 'stage'   # Addendum 118: all games 2x in stages (Rush Adventure's wider object ranges desync at 1x; no extra cost measured)   # Addendum 109: Rush 1 always 2x (Huge Crisis desync; cheaper there too)
    if GAME == 'BXS': CHEATS[:] = [c_ for c_ in CHEATS if c_[1] != 'char'] + [('Widescreen bosses', 128)]   # Colors: Sonic only; m308: 'Widescreen bosses' back (arena screens drawn 16:9 wide, stacked)
    if GAME == 'A3Y': CHEATS[:] = CHEATS + [('Widescreen bosses (beta)', 128)]   # Addendum 117: Rush Adventure bosses on the two DS screens unless switched on
    comp.camera = a.camera; comp.vlag = a.vlag if a.vlag is not None else (2 if GAME == 'A3Y' else 1); comp.d3fix = not a.no_d3fix; comp.d3lag = int(os.environ.get('SR_D3LAG', '0' if GAME == 'BXS' else '1'))   # Addendum 90: Colors: sprites 1 frame, 3D same frame as the view; comp.d3cam = bool(os.environ.get('SR_D3CAM'))
    play_audio = not a.script and not a.mute
    audio_out = None
    if play_audio:
        try:
            import pygame; audio_out = AudioOut(); os.environ['SR_AUDIO_RATE'] = str(audio_out.rate); print('audio: %d Hz' % audio_out.rate)
        except Exception as ex: print('audio disabled:', ex); play_audio = False
    os.environ.setdefault('SR_CAPLINE', '1')
    if os.environ['SR_CAPLINE'] == '0': del os.environ['SR_CAPLINE']   # SR_CAPLINE=0: no line effects (A/B tests)
    # per-scanline BG scroll tables from the workers (backdrop waves, Addendum 35)
    os.environ['SR_INTRO'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'intro.txt')   # menu inputs replayed by the workers for Level Select
    save = None if a.no_save else (a.save or (None if a.script else os.path.splitext(a.rom)[0] + '.sav'))   # cartridge save next to the ROM by default (not in scripted test runs)
    senv = (lambda write: ({'SR_SAVE': os.path.abspath(save), **({'SR_SAVE_WRITE': '1'} if write else {})} if save else {}))
    if save: print('save file:', os.path.abspath(save))
    ss_x = 128
    os.environ.setdefault('SR_STATE_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'states')); os.makedirs(os.environ['SR_STATE_DIR'], exist_ok=True); state_req = 0   # F5/F9 save states (Addendum 38)
    cenv = dict(kv.split('=', 1) for kv in os.environ.get('SR_CENTRE_ENV', '').split(';') if '=' in kv)   # test: extra env for the centre worker only
    os.environ.setdefault('SR_RESYNC_FILE', os.path.join(os.environ.get('SR_STATE_DIR', '.'), 'resync_%d.mst' % os.getpid()))   # Addendum 126
    if SOLO and GAME not in ('ASC', 'A3Y', 'BXS'): globals()['SOLO'] = False; print('single-emulator mode: not yet for this game; using six emulators', flush=True)
    if SOLO: print('single-emulator engine: one worker, sprites from its single pass, native 3D', flush=True)
    ws = {D: wl.Worker(a.exe, a.rom, D, full=(D == 0), audio=(D == 0 and play_audio), extra_env={**senv(D == 0), **(cenv if D == 0 else {}), **({'SR_W3D_EXPORT': '1'} if (D == 0 and NATIVE3D) else {}), **({'SR_P2': '1', 'SR_P2_EXPORT': '1', 'SR_P2_OX': os.environ.get('SR_P2_OX', str(comp.ox)), 'SR_P2_W': os.environ.get('SR_P2_W', str(comp.W + 21))} if SOLO else {}), **({'SR_CAP_NOHUD': '1'} if (D == 0 and not os.environ.get('SR_NO_NOHUD')) else {})}) for D in ([0] if SOLO else comp.pass_offsets())}
    viewlog = open(os.environ['SR_VIEWLOG'], 'w') if os.environ.get('SR_VIEWLOG') else None
    wlow = {D: wl.Worker(a.exe, a.rom, D, extra_env={'SR_A_HALF': '1', **senv(False)}) for D in comp.pass_offsets()} if (a.camera == 'sonic' and not SOLO) else {}   # 3D of the view's lower half
    ref = wl.Worker(a.exe, a.rom, 0, full=True, extra_env=senv(False)) if a.check and a.camera == 'sonic' and not os.environ.get('SR_CHECK_SELF') else None   # (SR_CHECK_SELF: compare with the same worker's own DS screen)   # real DS frames (game camera) for --check
    script = wl.Script(a.script) if a.script else None; intro = wl.Script(a.intro) if a.intro else None
    screen = None; keys_down = set(); clock = None; gfx_open = False; gfx_sel = 0; gfx = {'menus': 'side'}
    if not a.script or os.environ.get('SR_WIN_SCRIPT'):   # (m231 debug: SR_WIN_SCRIPT=1 opens the window with a script)
        pass
        import pygame; pygame.init()
        LW = max(a.width, (a.width + 1) // 2 * 2, 684)               # logical window; SDL scales it on the GPU (SCALED), not the CPU
        gfx = load_settings(); gfx_prev = 'borderless'
        GFX_LANG[0] = _lang_rom(a.rom) or _rom_region(a.rom) in ('E', 'P') or bool(os.environ.get('SR_LANG_ROW'))   # m315: Language row for US / European ROMs
        globals()['GPU_WANT'] = gfx.get('gpu', True) and os.environ.get('SR_GPU', '1') != '0'
        screen = apply_display((LW, 384), gfx); clock = pygame.time.Clock(); gfx_open = False; gfx_sel = 0
        show_fps = False; fps_t = deque(maxlen=60); fps_font = pygame.font.Font(None, 18); last_img = None
        geom = (0, 0, 1.0); last_w = 256
        pads = inp.Pads(pygame)                                   # gamepads: mapped + generic joysticks, hot-plug (m25)
    if a.out: os.makedirs(a.out, exist_ok=True)
    from collections import Counter; seen = Counter(); blank = 0; lst = {}; pend = None; last = None
    cheat_flags = (1 if 'rings' in a.cheats else 0) | (2 if 'boost' in a.cheats else 0) | (4 if 'lives' in a.cheats else 0) | (8 if 'super' in a.cheats else 0) | (16 if 'emeralds' in a.cheats else 0) | (128 if 'bosswide' in a.cheats else 0) | (32 if 'time' in a.cheats else 0); menu_open = False; menu_sel = 0; last_surf = None; lsel_i = 0; lchar = 0; jump_req = None
    if GAME == 'BXS' and gfx.get('col_wideboss', True) and not os.environ.get('SR_WIDEBOSS_OFF') and 'nobosswide' not in a.cheats: cheat_flags |= 128   # m308: Colors 'Widescreen bosses' on by default, remembered in settings.json (col_wideboss)
    fb_n = 0; fb_on = False
    f = 0; t0 = time.time(); worst = []; scores = []; saved = 0; stats = {'comp': 0.0, 'wait': 0.0}
    try:
        pflip = [False]; pend_draw = [None]
        def _draw(img):                                                       # Addendum 114: drawn right before the flip, while the next compose runs
            nonlocal last_surf, geom, last_w
            import pygame; t5 = time.time()
            h_, w_ = img.shape[:2]; oy_ = 0; k_ = 1.0
            def _fps_overlay():   # m184: the F3 overlay / perf log never stops the game
                try: _fps_overlay0()
                except Exception as e_:
                    if not getattr(main, '_fpserr', False): main._fpserr = True; print('F3 overlay error (ignored):', e_, flush=True)
            def _fps_overlay0():
                if show_fps and len(fps_t) > 1:
                    pa_ = np.array(PFW) if len(PFW) else np.zeros((1, 5))
                    t_ = fps_font.render('%.1f fps | frame max %.0f | emu wait %.1f max %.0f | compose %.1f max %.0f | draw %.1f | flip %.1f ms (last 60) | %s' % ((len(fps_t) - 1) / (fps_t[-1] - fps_t[0]), pa_[:, 4].max(), pa_[:, 0].mean(), pa_[:, 0].max(), pa_[:, 1].mean(), pa_[:, 1].max(), pa_[:, 2].mean(), pa_[:, 3].mean(), ('direct GL' if DGL['on'] else ('SDL' + (' (direct: %s)' % DGL['why'] if DGL.get('why') else '')))), True, (255, 255, 0), (0, 0, 0))
                    if PERFLOG[0] is None:
                        try: PERFLOG[0] = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'perf_log.txt'), 'a'); PERFLOG[0].write(('# build %s (desktop ' + _hz_desc() + ', vsync ' + ('on' if gfx.get('vsync', True) else 'off') + ', pacing ' + ('vsync' if (gfx.get('vsync', True) and _hz60()) else ('tick60' if gfx.get('vsync', True) else 'deadline60')) + ') (presentation: %s, GIL switch %.4f s) | frame  ms: emu_wait compose draw flip frame_time  scene  n3=native 3D ms (part of compose) xS=scale  n3t=ctx/upload/verts/draws/final/readback ms | %s\n') % (BUILD, ('own' if DGL.get('own') else ('window' if DGL['on'] else 'sdl (direct window %s%s)' % ('on in settings' if (DGL.get('st') or {}).get('direct_gl', True) else 'off in settings', ('; ' + DGL['why']) if DGL.get('why') else ''))), sys.getswitchinterval(), (N3MOD_.status() if NATIVE3D else '')))
                        except Exception: PERFLOG[0] = False
                    n3t_ = N3MOD_.T[0]; n3d_ = (n3t_ - getattr(main, '_n3prev', 0.0)) * 1000; main._n3prev = n3t_   # Addendum 139: native 3D GPU calls (incl. readback) this frame
                    sc_ = _SECT['acc']; pv_ = getattr(main, '_secpv', {}); main._secpv = dict(sc_)   # m132: compose sections this frame (ms, those over 0.3)
                    secs_ = ' '.join('%s=%.1f' % (k_, (v_ - pv_.get(k_, 0.0)) * 1000) for k_, v_ in list(sc_.items()) if (v_ - pv_.get(k_, 0.0)) > 0.0003)   # m184: snapshot (the compose thread adds keys: m183 crashed with 'dictionary changed size')
                    tm_ = list(getattr(N3MOD_, 'TM', [[0.0] * 6])[0]); tp_ = getattr(main, '_tmprev', tm_); main._tmprev = tm_   # m150: native 3D phases (ctx/upload/verts/draws/final/read)
                    n3t_s = 'n3t=' + '/'.join('%.1f' % (a_ - b_) for a_, b_ in zip(tm_, tp_))
                    if PERFLOG[0]: PERFLOG[0].write('%d %.1f %.1f %.1f %.1f %.1f %s n3=%.1f x%d %s %s | %s\n' % ((f,) + PFW[-1] + (getattr(comp, 'last', ('?', '?'))[0], n3d_, NATIVE_SCALE if NATIVE_USE else 0, 'direct' if DGL['on'] else 'sdl', n3t_s, secs_)))
                    r_ = screen.blit(t_, (screen.get_width() - t_.get_width() - 4, 4))
                    if DGL['on'] and DGL.get('ovr') is not None: DGL['ovr'].append(r_)   # m136: the overlay's drawn rectangles (no full-surface scan)
            if DGL['on']:                                                      # Addendum 140: direct OpenGL window: describe the frame, drawn at the flip
                LW_, LH_ = screen.get_size(); hiv_ = getattr(comp, 'hires', None) if (img is getattr(comp, '_hires_src', None)) else None
                bb_ = _boss_held(comp, w_, h_)
                ap_ = _art_pair(comp, img) if (w_ == 256 and h_ == 384 and bb_ is None) else None
                so_ = getattr(comp, '_solo', None) if (GAME in ('ASC', 'A3Y') and w_ == 256 and h_ == 384) else None
                if so_ is not None:                                                # m296: Rush 1 cut-scene with the skip panel: only the cut-scene's screen, 4:3, filling the window
                    k_ = min(LW_ / 256.0, LH_ / 192.0); pw_, ph_ = int(256 * k_), int(192 * k_); ox_, oy_ = (LW_ - pw_) // 2, (LH_ - ph_) // 2; r9_ = (ox_, oy_, pw_, ph_)
                    it_ = hiv_.items[so_] if isinstance(hiv_, N3MOD_.GPUScreens) else None
                    if isinstance(it_, N3MOD_.GPUFrame): DGL['desc'] = [('hik', r9_, (it_.shape[1], it_.shape[0]), it_.k)]
                    elif it_ is not None: DGL['desc'] = [('img', np.ascontiguousarray(it_), r9_)]
                    elif isinstance(hiv_, np.ndarray) and hiv_.ndim == 3: hh_ = hiv_.shape[0] // 2; DGL['desc'] = [('img', np.ascontiguousarray(hiv_[so_ * hh_:(so_ + 1) * hh_]), r9_)]
                    else: DGL['desc'] = [('img', np.ascontiguousarray(img[so_ * 192:(so_ + 1) * 192]), r9_)]
                    w_ = 256
                elif bb_ is not None and (getattr(comp, 'cur_f', 0) % 120 != 0 or _d3log('f%d draw held %s %s' % (comp.cur_f, bb_[1], [None if e9_ is None else ('k' if e9_['k'] >= 0 else ('hi' if e9_['hi'] is not None else '1x')) for e9_ in bb_[0]])) is None):   # m294: Colors boss arena: each screen's held picture (3D at full resolution,
                    e2_ = []; nn_ = getattr(comp, '_bhn', 0)                       #  2D 1:1 at art width), stacked, filling the window
                    bsd_ = bb_[1] != 'boss' and gfx.get('menus', 'side') == 'side'; lay9_ = bb_[1]; bb_ = bb_[0]   # (arenas stacked; the opening / title as the menus)
                    for i_ in (0, 1):
                        en_ = bb_[i_]
                        aw9_ = en_.get('w', _WW()) if en_ is not None else _WW()   # m308: wide arena screens
                        if en_ is not None and en_['k'] >= 0 and nn_ - en_['n'] < 5: e2_.append(('hiak', en_['k'], aw9_, 0, 0))
                        elif en_ is not None and en_['hi'] is not None: e2_.append(('img', en_['hi'], aw9_, 0, 0))
                        elif en_ is not None: e2_.append(('img', en_['rgb'], aw9_, 0, 0))
                        else: e2_.append(('img', np.ascontiguousarray(img[i_ * 192:(i_ + 1) * 192, :, :3]), 256, 0, 0))   # (a screen without art: as it is)
                    DGL['desc'] = [('scr2', e2_, LW_, bsd_)]
                    ox_, oy_, k_, w_ = _scr2_geom([e_[2] for e_ in e2_], bsd_)
                elif ap_ is not None:                                                # m294: Colors two-screen scene: art-width screens stacked at a whole-number scale
                    its_ = hiv_.items if isinstance(hiv_, N3MOD_.GPUScreens) else [None, None]; sq2_ = getattr(comp, '_sq2', (False, False)); e2_ = []
                    for i_ in (0, 1):
                        it_ = its_[i_] if i_ < len(its_) else None
                        if isinstance(it_, N3MOD_.GPUFrame) and (ap_[i_] is None or comp.layout == 'boss'): e2_.append(('hik', it_.k, 340 if sq2_[i_] else 256, it_.shape[1], it_.shape[0]))   # (boss arenas: the 3D screen at full resolution)
                        elif ap_[i_] is not None: e2_.append(('img', ap_[i_], 340, 0, 0))
                        else: e2_.append(('img', np.ascontiguousarray(img[i_ * 192:(i_ + 1) * 192, :, :3]), 256, 0, 0))
                    sd_ = gfx.get('menus', 'side') == 'side'; DGL['desc'] = [('scr2', e2_, LW_, sd_)]
                    ox_, oy_, k_, w_ = _scr2_geom([e_[2] for e_ in e2_], sd_)
                elif isinstance(hiv_, N3MOD_.GPUScreens) and w_ == 256 and h_ == 384:   # m157: the two screens straight from their frame textures
                    side_ = gfx.get('menus', 'side') == 'side'
                    sq2_ = getattr(comp, '_sq2', (False, False)); fq_ = [340.0 / 256 if q_ else 1.0 for q_ in sq2_]   # m292: a squeezed screen at its art aspect (340 x 192)
                    if side_ and any(sq2_):
                        tw_ = 256 * (fq_[0] + fq_[1]); k_ = min(LW_ / tw_, LH_ / 192); a_ = int(round(256 * fq_[0] * k_)); b_ = int(round(256 * fq_[1] * k_)); ph_ = int(192 * k_)
                        ox_, oy_ = (LW_ - a_ - b_) // 2, (LH_ - ph_) // 2; rs_ = [(ox_, oy_, a_, ph_), (ox_ + a_, oy_, b_, ph_)]; w_ = -512
                    elif side_: k_ = min(LW_ / 512, LH_ / 192); pw_, ph_ = int(512 * k_), int(192 * k_); ox_, oy_ = (LW_ - pw_) // 2, (LH_ - ph_) // 2; rs_ = [(ox_, oy_, pw_ // 2, ph_), (ox_ + pw_ // 2, oy_, pw_ - pw_ // 2, ph_)]; w_ = -512
                    elif any(sq2_):
                        k_ = min(LW_ / (256 * max(fq_)), LH_ / 384); dh_ = int(384 * k_); rs_ = []
                        for i_, f_ in enumerate(fq_): ww_ = int(round(256 * f_ * k_)); rs_.append(((LW_ - ww_) // 2, i_ * (dh_ // 2), ww_, dh_ // 2 if i_ == 0 else dh_ - dh_ // 2))
                        ox_, oy_ = rs_[0][0], 0
                    else: k_ = float(NATIVE_SCALE); dw_, dh_ = int(256 * k_), int(384 * k_); ox_, oy_ = (LW_ - dw_) // 2, 0; rs_ = [(ox_, 0, dw_, dh_ // 2), (ox_, dh_ // 2, dw_, dh_ - dh_ // 2)]
                    DGL['desc'] = [(('hik', r_, (it_.shape[1], it_.shape[0]), it_.k) if isinstance(it_, N3MOD_.GPUFrame) else ('img', np.ascontiguousarray(it_), r_)) for it_, r_ in zip(hiv_.items, rs_)]
                elif w_ == 256 and h_ == 384 and gfx.get('menus', 'side') == 'side':
                    if hiv_ is not None and not isinstance(hiv_, N3MOD_.GPUFrame): hh_ = hiv_.shape[0] // 2; pair = np.ascontiguousarray(np.concatenate([hiv_[:hh_], hiv_[hh_:]], 1))
                    else: pair = np.ascontiguousarray(np.concatenate([img[:192], img[192:]], 1))
                    sq2_ = getattr(comp, '_sq2', (False, False))
                    if any(sq2_):                                                  # m292: squeezed screens at their art aspect
                        fq_ = [340.0 / 256 if q_ else 1.0 for q_ in sq2_]; tw_ = 256 * (fq_[0] + fq_[1]); k_ = min(LW_ / tw_, LH_ / 192); a_ = int(round(256 * fq_[0] * k_)); b_ = int(round(256 * fq_[1] * k_)); ph_ = int(192 * k_)
                        ox_, oy_ = (LW_ - a_ - b_) // 2, (LH_ - ph_) // 2; hw_ = pair.shape[1] // 2
                        DGL['desc'] = [('img', np.ascontiguousarray(pair[:, :hw_]), (ox_, oy_, a_, ph_)), ('img', np.ascontiguousarray(pair[:, hw_:]), (ox_ + a_, oy_, b_, ph_))]; w_ = -512
                    else:
                        k_ = min(LW_ / 512, LH_ / 192); pw_, ph_ = int(512 * k_), int(192 * k_); ox_, oy_ = (LW_ - pw_) // 2, (LH_ - ph_) // 2
                        DGL['desc'] = [('img', pair, (ox_, oy_, pw_, ph_))]; w_ = -512
                elif getattr(comp, '_artout', None) is not None and comp._artout[0] is img:   # m292: Colors art frame: whole-number scale in window px
                    ao_ = comp._artout; arr_ = None if isinstance(ao_[2], str) else (ao_[2] if ao_[2] is not None else ao_[1])
                    DGL['desc'] = [('hia', (ART_W, ART_H), LW_, [(lambda fx_, fy_, fw_, fh_, P_=ao_[3]: _hud_place(P_, fx_, fy_, fw_, fh_, ART_W, ART_H))], arr_)]
                    ox_, oy_, k_ = 0, 0, 1.0
                else:
                    k_ = float(NATIVE_SCALE); dw_, dh_ = int(w_ * k_), int(h_ * k_); ox_ = (LW_ - dw_) // 2
                    us_ = getattr(comp, '_unsq_src', None); uc_ = us_[1] if (us_ is not None and us_[0] is img) else 0   # m149/m154: unsqueezed Colors view (crop of this frame)
                    if isinstance(hiv_, N3MOD_.GPUFrame): DGL['desc'] = [('hi', (ox_, 0, dw_, dh_), (hiv_.shape[1] - 2 * uc_ * hiv_.shape[1] // w_, hiv_.shape[0]), uc_ * hiv_.shape[1] // w_)]
                    elif hiv_ is not None: s_ = uc_ * hiv_.shape[1] // w_; DGL['desc'] = [('img', np.ascontiguousarray(hiv_[:, s_:hiv_.shape[1] - s_]) if uc_ else hiv_, (ox_, 0, dw_, dh_))]
                    else: DGL['desc'] = [('img', np.ascontiguousarray(img[:, uc_:w_ - uc_] if uc_ else img), (ox_, 0, dw_, dh_))]
                    ho_ = getattr(comp, '_hudov', None)                         # m252: Colors HUD over the unsqueezed frame, unstretched
                    if uc_ and ho_ is not None and ho_[0] is img:
                        if os.environ.get('SR_COL_HUDPX_OLD'):
                            for pc_, px_, py_ in ho_[1]: DGL['desc'].append(('ovl', _hud_up(pc_, k_), (ox_ + px_ * k_, py_ * k_, pc_.shape[1] * k_, pc_.shape[0] * k_)))
                        else: DGL['desc'].append(('hudw', (lambda fx_, fy_, fw_, fh_, P_=ho_[1], W_=w_, H_=h_: _hud_place(P_, fx_, fy_, fw_, fh_, W_, H_)), (ox_, 0, dw_, dh_)))   # m291: placed in window px at a whole-number scale (native3d.present)
                    bp_ = getattr(comp, '_bpanel', None)   # m231 (user: Rush 1 boss pause panel gone): the native-3D frame was made before the panel was pasted
                    if hiv_ is not None and bp_ is not None and not uc_ and bp_[3] == w_ and bp_[4] == h_ and not os.environ.get('SR_BPANEL_OLD'):
                        DGL['desc'].append(('img', bp_[5], (ox_ + bp_[1] * k_, bp_[2] * k_, bp_[0].shape[1] * k_, bp_[0].shape[0] * k_)))
                if os.environ.get('SR_DESCLOG'): print('DESC f%d paused %s layout %s hires %s img %s %s' % (f, getattr(comp, 'paused', None), comp.layout, type(hiv_).__name__, getattr(img, 'shape', None), [(d_[0], getattr(d_[1], 'shape', None) if d_[0] == 'img' else d_[1]) for d_ in DGL['desc']]), file=sys.stderr)   # m231 debug
                if os.environ.get('SR_DESCSHOT') and f == int(os.environ['SR_DESCSHOT']):   # m231 debug: the drawn list as one picture (logical px)
                    from PIL import Image; cv_ = Image.new('RGB', (LW_, LH_))
                    for d_ in DGL['desc']:
                        if d_[0] != 'img': continue
                        a_ = np.asarray(d_[1]); a_ = a_[..., [2, 1, 0]] if a_.shape[2] == 4 else a_; x_, y_, ww_, hh_ = [int(round(v_)) for v_ in d_[2]]
                        cv_.paste(Image.fromarray(np.ascontiguousarray(a_)).resize((ww_, hh_)), (x_, y_))
                    cv_.save('descshot.png')
                DGL['fill'] = getattr(comp, 'fill', (0, 0, 0)); last_surf = None
                for r_ in (DGL.get('ovr_prev') if DGL.get('ovr_prev') is not None else [None]): screen.fill((0, 0, 0, 0), r_)   # m136: clear only what was drawn last frame
                DGL['ovr'] = []
                fps_t.append(time.time())
                ps_ = (stats['wait'], stats['comp'], stats.get('draw', 0), stats.get('flip', 0)); pp_ = getattr(main, '_pprev', ps_); main._pprev = ps_
                PFW.append(tuple((a_ - b_) * 1000 for a_, b_ in zip(ps_, pp_)) + ((fps_t[-1] - fps_t[-2]) * 1000 if len(fps_t) > 1 else 0,))
                _fps_overlay(); stats['draw'] = stats.get('draw', 0) + time.time() - t5
                pflip[0] = True; geom = (ox_, oy_, k_); last_w = w_; return
            ao_ = getattr(comp, '_artout', None); g2_ = None
            if ao_ is not None and ao_[0] is img and w_ > 0:                   # m292: Colors art frame (SDL window): whole-number scale, nearest
                arr_ = ao_[2] if isinstance(ao_[2], np.ndarray) else ao_[1]; sw0_, sh0_ = screen.get_width(), screen.get_height()
                n_ = max(1, min(sw0_ // ART_W, sh0_ // ART_H)); fw_, fh_ = ART_W * n_, ART_H * n_; fx_, fy_ = (sw0_ - fw_) // 2, (sh0_ - fh_) // 2
                a_ = np.ascontiguousarray(arr_[..., :3]); surf = pygame.transform.scale(pygame.image.frombuffer(a_.tobytes(), (a_.shape[1], a_.shape[0]), 'RGB'), (fw_, fh_))
                ox_, oy_, k_ = fx_, fy_, float(n_); uc_ = 0; arthud_ = (ao_[3], fx_, fy_, fw_, fh_)
            elif (so2_ := (getattr(comp, '_solo', None) if (GAME in ('ASC', 'A3Y') and w_ == 256 and h_ == 384) else None)) is not None:   # m296: Rush 1 cut-scene with the skip panel (SDL window)
                sw0_, sh0_ = screen.get_width(), screen.get_height(); k_ = min(sw0_ / 256.0, sh0_ / 192.0); pw_, ph_ = int(256 * k_), int(192 * k_); screen.fill((0, 0, 0))
                hv2_ = getattr(comp, 'hires', None) if (img is getattr(comp, '_hires_src', None)) else None
                if isinstance(hv2_, np.ndarray) and hv2_.ndim == 3: hh_ = hv2_.shape[0] // 2; b9_ = hv2_[so2_ * hh_:(so2_ + 1) * hh_]; b9_ = N3MOD_.to_rgb(b9_) if b9_.shape[-1] == 4 else b9_
                else: b9_ = np.asarray(img)[so2_ * 192:(so2_ + 1) * 192, :, :3]
                b9_ = np.ascontiguousarray(b9_); ox_, oy_ = (sw0_ - pw_) // 2, (sh0_ - ph_) // 2
                screen.blit(pygame.transform.smoothscale(pygame.image.frombuffer(b9_.tobytes(), (b9_.shape[1], b9_.shape[0]), 'RGB'), (pw_, ph_)), (ox_, oy_))
                surf = None; uc_ = 0; w_ = 256
            elif (bb2_ := (None, _boss_held(comp, w_, h_)))[1] is not None:   # m294: Colors boss arena (SDL window)
                bsd_ = bb2_[1][1] != 'boss' and gfx.get('menus', 'side') == 'side'; lay9_ = bb2_[1][1]; bb2_ = (None, bb2_[1][0])
                ws9_ = [e9_.get('w', _WW()) if e9_ is not None else 256 for e9_ in bb2_[1]]
                sw0_, sh0_ = screen.get_width(), screen.get_height(); rs_ = N3MOD_.scr2_layout(ws9_, sw0_, sh0_, bsd_); screen.fill((0, 0, 0))
                cx_ = np.minimum((np.arange(340) * 256) // 340, 255)
                for i_ in (0, 1):
                    en_ = bb2_[1][i_]
                    if en_ is not None and en_['hi'] is not None: b9_ = np.ascontiguousarray(en_['hi'][..., [2, 1, 0]]); fm_ = (b9_.shape[1], b9_.shape[0])
                    elif en_ is not None: b9_ = en_['rgb']; fm_ = (b9_.shape[1], 192)
                    elif ws9_[i_] == 256: b9_ = np.ascontiguousarray(np.asarray(img)[i_ * 192:(i_ + 1) * 192, :, :3]); fm_ = (256, 192)
                    else: b9_ = np.ascontiguousarray(np.asarray(img)[i_ * 192:(i_ + 1) * 192, :, :3][:, cx_]); fm_ = (340, 192)
                    screen.blit(pygame.transform.scale(pygame.image.frombuffer(np.ascontiguousarray(b9_).tobytes(), fm_, 'RGB'), (rs_[i_][2], rs_[i_][3])), rs_[i_][:2])
                surf = None; ox_, oy_, k_ = rs_[1][0], rs_[1][1], rs_[1][3] / 192.0; uc_ = 0; w_ = -ws9_[1]; g2_ = (ox_, oy_, k_)
            elif (ap2_ := (_art_pair(comp, img) if (w_ == 256 and h_ == 384) else None)) is not None:   # m294: Colors two-screen scene: art-width screens stacked, whole-number scale
                ws_ = [340 if a9_ is not None else 256 for a9_ in ap2_]; sd_ = gfx.get('menus', 'side') == 'side'; sw0_, sh0_ = screen.get_width(), screen.get_height()
                rs_ = N3MOD_.scr2_layout(ws_, sw0_, sh0_, sd_); n_ = rs_[0][3] / 192.0; screen.fill((0, 0, 0))
                for i_, a9_ in enumerate(ap2_):
                    a9_ = np.ascontiguousarray(a9_ if a9_ is not None else np.asarray(img)[i_ * 192:(i_ + 1) * 192, :, :3])
                    screen.blit(pygame.transform.scale(pygame.image.frombuffer(a9_.tobytes(), (a9_.shape[1], 192), 'RGB'), (rs_[i_][2], rs_[i_][3])), rs_[i_][:2])
                surf = None; ox_, oy_, k_ = rs_[1][0], rs_[1][1], float(n_); uc_ = 0; w_ = -ws_[1]; g2_ = (ox_, oy_, k_)
            elif w_ == 256 and h_ == 384 and gfx.get('menus', 'side') == 'side':      # menus/cutscenes: the two DS screens side by side, scaled to the window width
                hi2_ = getattr(comp, 'hires', None) if (NATIVE3D and NATIVE_SCALE > 1 and img is getattr(comp, '_hires_src', None)) else None
                if hi2_ is not None:                                               # Addendum 137: the two screens at full resolution
                    hh_ = hi2_.shape[0] // 2; pair = np.ascontiguousarray(np.concatenate([hi2_[:hh_], hi2_[hh_:]], 1))
                else: pair = np.ascontiguousarray(np.concatenate([img[:192], img[192:]], 1))   # top screen left, bottom (touch) screen right
                sq2_ = getattr(comp, '_sq2', (False, False))
                if any(sq2_):                                                      # m292: squeezed screens at their art aspect
                    hw_ = pair.shape[1] // 2; ps_ = []
                    for i_, q_ in enumerate(sq2_):
                        hp_ = np.ascontiguousarray(pair[:, i_ * hw_:(i_ + 1) * hw_]); ps_.append(hp_ if not q_ else hp_[:, np.minimum((np.arange(int(round(hp_.shape[1] * 340 / 256))) * 256) // 340, hp_.shape[1] - 1)])
                    pair = np.ascontiguousarray(np.concatenate(ps_, 1))
                pw_, ph_ = pair.shape[1], pair.shape[0]
                ew_ = pw_ * 192.0 / ph_ if any(sq2_) else 512.0                       # the pair's width in 192-row units
                k_ = min(screen.get_width() / ew_, screen.get_height() / 192)
                surf = pygame.transform.scale(pygame.image.frombuffer(pair, (pw_, ph_), 'BGRA' if pair.shape[2] == 4 else 'RGB'), (int(ew_ * k_), int(192 * k_)))
                w_ = -512                                                          # tells the touch mapper this is the side-by-side layout
                ox_ = (screen.get_width() - surf.get_width()) // 2; oy_ = (screen.get_height() - surf.get_height()) // 2
            else:
                hi_ = getattr(comp, 'hires', None) if (NATIVE3D and NATIVE_SCALE > 1 and img is getattr(comp, '_hires_src', None)) else None
                if hi_ is not None:                                            # Addendum 135: the full-resolution frame (native 3D), drawn 1:1
                    surf = pygame.image.frombuffer(hi_, (hi_.shape[1], hi_.shape[0]), 'BGRA' if hi_.shape[2] == 4 else 'RGB'); k_ = float(NATIVE_SCALE)   # Addendum 139: no copy
                else:
                    surf = pygame.image.frombuffer(np.ascontiguousarray(img).tobytes(), (w_, h_), 'RGB'); m_ = NATIVE_SCALE if (NATIVE3D and NATIVE_SCALE > 1) else prescale(gfx)
                    if m_ > 1: surf = pygame.transform.scale(surf, (w_ * m_, h_ * m_)); k_ = float(m_)   # integer nearest prescale: sharp pixels, smooth GPU scaling
                us_ = getattr(comp, '_unsq_src', None); uc_ = us_[1] if (us_ is not None and us_[0] is img) else 0   # m149/m154: unsqueezed Colors view (crop of this frame)
                if uc_:
                    sw_, sh_ = surf.get_size(); s_ = uc_ * sw_ // w_
                    surf = pygame.transform.scale(surf.subsurface((s_, 0, sw_ - 2 * s_, sh_)), (sw_, sh_))   # (nearest: smoothscale of a 4K frame costs ~10 ms)
                ox_ = (screen.get_width() - surf.get_width()) // 2
            if surf is not None: screen.fill(getattr(comp, 'fill', (0, 0, 0))); screen.blit(surf, (ox_, oy_))
            last_surf = surf if surf is not None else screen.copy()
            if ao_ is not None and ao_[0] is img and w_ > 0:                   # m292: the art frame's HUD at its whole-number scale
                for pc_, x_, y_, k2_ in _hud_place(*arthud_[:1], *arthud_[1:], ART_W, ART_H):
                    u_ = _hud_up(pc_, k2_); screen.blit(pygame.image.frombuffer(u_.tobytes(), (u_.shape[1], u_.shape[0]), 'RGBA'), (x_, y_))
            ho_ = getattr(comp, '_hudov', None)                                 # m252: Colors HUD over the unsqueezed frame, unstretched (SDL window)
            if w_ > 0 and uc_ and ho_ is not None and ho_[0] is img:
                kk_ = surf.get_width() / float(w_)
                if os.environ.get('SR_COL_HUDPX_OLD'):
                    for pc_, px_, py_ in ho_[1]:
                        u_ = _hud_up(pc_, round(kk_)); ps_ = pygame.image.frombuffer(u_.tobytes(), (u_.shape[1], u_.shape[0]), 'RGBA')
                        if abs(kk_ - round(kk_)) > 1e-6: ps_ = pygame.transform.scale(ps_, (int(round(pc_.shape[1] * kk_)), int(round(pc_.shape[0] * kk_))))
                        screen.blit(ps_, (ox_ + int(round(px_ * kk_)), oy_ + int(round(py_ * kk_))))
                else:                                                           # m291: whole-number scale (see _hud_place); the SDL surface is scaled to the
                    for pc_, x_, y_, n_ in _hud_place(ho_[1], ox_, oy_, surf.get_width(), surf.get_height(), w_, h_):   #  window with the frame, so the scale is whole on
                        u_ = _hud_up(pc_, n_); screen.blit(pygame.image.frombuffer(u_.tobytes(), (u_.shape[1], u_.shape[0]), 'RGBA'), (x_, y_))   #  the logical surface
            bp_ = getattr(comp, '_bpanel', None)   # m231: the boss pause panel over the full-resolution frame (SDL window)
            if w_ > 0 and bp_ is not None and img is getattr(comp, '_hires_src', None) and getattr(comp, 'hires', None) is not None and bp_[3] == w_ and bp_[4] == h_ and not os.environ.get('SR_BPANEL_OLD'):
                kk_ = surf.get_width() / float(w_); ps_ = pygame.transform.scale(pygame.image.frombuffer(bp_[0].tobytes(), (bp_[0].shape[1], bp_[0].shape[0]), 'RGB'), (int(bp_[0].shape[1] * kk_), int(bp_[0].shape[0] * kk_)))
                screen.blit(ps_, (ox_ + int(bp_[1] * kk_), oy_ + int(bp_[2] * kk_)))
            fps_t.append(time.time())
            ps_ = (stats['wait'], stats['comp'], stats.get('draw', 0), stats.get('flip', 0)); pp_ = getattr(main, '_pprev', ps_); main._pprev = ps_   # Addendum 125: per-frame times
            PFW.append(tuple((a_ - b_) * 1000 for a_, b_ in zip(ps_, pp_)) + ((fps_t[-1] - fps_t[-2]) * 1000 if len(fps_t) > 1 else 0,))
            _fps_overlay()
            if os.environ.get('SR_SHOTAT') and f in {int(x) for x in os.environ['SR_SHOTAT'].split(',')}: pygame.image.save(screen, f'shot_{f:06d}.png')
            t6 = time.time(); stats['draw'] = stats.get('draw', 0) + t6 - t5
            pflip[0] = True; geom = g2_ or (ox_, oy_, k_); last_w = w_   # Addendum 61: presented at the next frame's compose (VSync paces the loop; no tick(60) on a 60 Hz desktop)
        while True:
            if a.frames and f >= a.frames: break
            touch = 0
            if f % 300 == 0 and screen is not None:                      # heartbeat: shows in the terminal where the game is (diagnosing freezes)
                print(f'frame {f}: scene {comp.layout} stage {comp.stage.name if comp.stage else "-"}', flush=True)
            if os.environ.get('SR_TOUCHLOG') and f % 30 == 0:   # debug (m315): touch geometry; DS point for given window points
                print('TOUCHG', f, 'geom', geom, 'w', last_w, 'lay', comp.layout, 'win', screen.get_size() if screen is not None else None, [(p_, hex(inp.mouse_to_touch(p_, geom, last_w, a.width))) for p_ in [tuple(int(v_) for v_ in q_.split(',')) for q_ in os.environ['SR_TOUCHLOG'].split(';') if ',' in q_]], file=sys.stderr, flush=True)
            if script: mask = script.mask(f); touch = script.touch()
            else:
                import pygame
                for ev in pygame.event.get():
                    pads.handle(ev)
                    if ev.type == pygame.QUIT: raise KeyboardInterrupt
                    if ev.type == pygame.KEYDOWN:
                        if ev.key == pygame.K_ESCAPE:
                            if gfx_open: gfx_open = False; continue
                            if menu_open: menu_open = False; continue
                            raise KeyboardInterrupt
                        if ev.key == pygame.K_F12: pygame.image.save(screen, f'shot_{f:06d}.png')
                        if ev.key == pygame.K_F3: show_fps = not show_fps; _SECT['on'] = show_fps or bool(os.environ.get('SR_SECT'))   # m132: section times in perf_log.txt
                        if ev.key in (pygame.K_F5, pygame.K_F9): state_req = (1 << 28) if ev.key == pygame.K_F5 else (1 << 29); print('save state' if ev.key == pygame.K_F5 else 'load state', 'requested')   # Addendum 38
                        if ev.key == pygame.K_F11:                                  # borderless fullscreen on/off
                            gfx['display'] = 'borderless' if gfx['display'] == 'windowed' else 'windowed'
                            screen = apply_display((LW, 384), gfx); save_settings(gfx); continue
                        if ev.key == pygame.K_F1: gfx_open = not gfx_open; menu_open = False; continue
                        if gfx_open:
                            if ev.key == pygame.K_ESCAPE: gfx_open = False
                            elif ev.key in (pygame.K_UP, pygame.K_DOWN): gfx_sel = (gfx_sel + (1 if ev.key == pygame.K_DOWN else -1)) % _gfx_n()
                            elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_RETURN, pygame.K_z, pygame.K_SPACE):
                                if gfx_sel == 0:
                                    i_ = GFX_MODES.index(gfx['display']); gfx['display'] = GFX_MODES[(i_ + 1) % len(GFX_MODES)]
                                elif gfx_sel == 1: gfx['vsync'] = not gfx['vsync']
                                if gfx_sel == 4: gfx['gpu'] = not gfx.get('gpu', True); globals()['GPU_WANT'] = gfx['gpu'] and os.environ.get('SR_GPU', '1') != '0'   # Addendum 57: live switch
                                elif gfx_sel == 3: gfx['filter'] = FILTERS[(FILTERS.index(gfx.get('filter', 'sharp')) + 1) % len(FILTERS)]; screen = apply_display((LW, 384), gfx)
                                elif gfx_sel == 2: gfx['menus'] = 'stacked' if gfx.get('menus', 'side') == 'side' else 'side'
                                elif gfx_sel == 6: gfx['direct_gl'] = not gfx.get('direct_gl', True)
                                elif gfx_sel == 5: n_ = int(gfx.get('native3d', 0) or 0); gfx['native3d'] = NATIVE_OPTS[(NATIVE_OPTS.index(n_) + (-1 if ev.key == pygame.K_LEFT else 1)) % len(NATIVE_OPTS)] if n_ in NATIVE_OPTS else 0
                                elif gfx_sel == 7 and GFX_LANG[0]: l_ = [k_ for k_, _ in LANGS]; c_ = _lang_of(gfx); gfx[LANG_KEY] = l_[((l_.index(c_) if c_ in l_ else 0) + (-1 if ev.key == pygame.K_LEFT else 1)) % len(l_)]
                                else: screen = apply_display((LW, 384), gfx)
                                save_settings(gfx)
                            continue
                        if ev.key == pygame.K_F2: menu_open = not menu_open
                        elif menu_open:
                            if ev.key == pygame.K_UP: menu_sel = (menu_sel - 1) % len(CHEATS)
                            elif ev.key == pygame.K_DOWN: menu_sel = (menu_sel + 1) % len(CHEATS)
                            elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_RETURN, pygame.K_z, pygame.K_SPACE) and CHEATS[menu_sel][1] == 'char': lchar ^= 1
                            elif ev.key in (pygame.K_LEFT, pygame.K_RIGHT) and CHEATS[menu_sel][1] == 'level': lsel_i = (lsel_i + (1 if ev.key == pygame.K_RIGHT else -1)) % len(LEVELS)
                            elif ev.key in (pygame.K_RETURN, pygame.K_z, pygame.K_SPACE) and CHEATS[menu_sel][1] == 'level': jump_req = lsel_i; menu_open = False
                            elif ev.key in (pygame.K_RETURN, pygame.K_z, pygame.K_SPACE) and isinstance(CHEATS[menu_sel][1], int): cheat_flags ^= CHEATS[menu_sel][1]; _wb_save(gfx, cheat_flags)
                held = pygame.key.get_pressed(); keys = set(code for name, code in inp.KEYMAP.items() if held[pygame.key.key_code(name)])
                keys |= set(pads.poll())
                for e_ in pads.take_edges():                             # F2 menu from the pad: Guide (or Back+Start) toggles, d-pad moves, A/B selects
                    if e_ == 'gfx': gfx_open = not gfx_open; menu_open = False; continue   # Addendum 93: F1 menu from the pad (Back + LB)
                    if gfx_open:                                           # F1 menu: d-pad up/down moves, left/right/A/B changes, Guide or Back+Start closes
                        if e_ == 'toggle': gfx_open = False
                        elif e_ in ('up', 'down'): gfx_sel = (gfx_sel + (1 if e_ == 'down' else -1)) % _gfx_n()
                        elif e_ in ('left', 'right', 'ok'):
                            if gfx_sel == 0: i_ = GFX_MODES.index(gfx['display']); gfx['display'] = GFX_MODES[(i_ + 1) % len(GFX_MODES)]; screen = apply_display((LW, 384), gfx)
                            elif gfx_sel == 1: gfx['vsync'] = not gfx['vsync']; screen = apply_display((LW, 384), gfx)
                            elif gfx_sel == 2: gfx['menus'] = 'stacked' if gfx.get('menus', 'side') == 'side' else 'side'
                            elif gfx_sel == 3: gfx['filter'] = FILTERS[(FILTERS.index(gfx.get('filter', 'sharp')) + 1) % len(FILTERS)]; screen = apply_display((LW, 384), gfx)
                            elif gfx_sel == 4: gfx['gpu'] = not gfx.get('gpu', True); globals()['GPU_WANT'] = gfx['gpu'] and os.environ.get('SR_GPU', '1') != '0'
                            elif gfx_sel == 6: gfx['direct_gl'] = not gfx.get('direct_gl', True)
                            elif gfx_sel == 5: n_ = int(gfx.get('native3d', 0) or 0); gfx['native3d'] = NATIVE_OPTS[(NATIVE_OPTS.index(n_) + (-1 if e_ == 'left' else 1)) % len(NATIVE_OPTS)] if n_ in NATIVE_OPTS else 0
                            elif gfx_sel == 7 and GFX_LANG[0]: l_ = [k_ for k_, _ in LANGS]; c_ = _lang_of(gfx); gfx[LANG_KEY] = l_[((l_.index(c_) if c_ in l_ else 0) + (-1 if e_ == 'left' else 1)) % len(l_)]
                            save_settings(gfx)
                        continue
                    if e_ == 'toggle': menu_open = not menu_open
                    elif not menu_open: pass
                    elif e_ == 'up': menu_sel = (menu_sel - 1) % len(CHEATS)
                    elif e_ == 'down': menu_sel = (menu_sel + 1) % len(CHEATS)
                    elif e_ in ('left', 'right', 'ok') and CHEATS[menu_sel][1] == 'char': lchar ^= 1
                    elif e_ in ('left', 'right') and CHEATS[menu_sel][1] == 'level': lsel_i = (lsel_i + (1 if e_ == 'right' else -1)) % len(LEVELS)
                    elif e_ == 'ok' and CHEATS[menu_sel][1] == 'level': jump_req = lsel_i; menu_open = False
                    elif e_ == 'ok' and isinstance(CHEATS[menu_sel][1], int): cheat_flags ^= CHEATS[menu_sel][1]; _wb_save(gfx, cheat_flags)
                mask = wl.mask_from_keys(''.join(keys))
                touch = inp.mouse_to_touch(_mouse_pos(), geom, last_w, a.width) if pygame.mouse.get_pressed()[0] and comp.layout != 'boss' else 0
                if getattr(comp, 'special', False) and not touch:              # special stage: left/right (keys, d-pad, stick) slide a held stylus (Addendum 39)
                    l_, r_ = not (mask & 32), not (mask & 16)
                    if l_ or r_: ss_x = max(8, min(247, ss_x + (6 if r_ else -6))); touch = 0x10000 | (150 << 8) | ss_x
                    else: ss_x = 128
                if intro is not None and f < a.handoff: mask = intro.mask(f)
            if (gfx_open or menu_open) and screen is not None: pflip[0] = False; pend_draw[0] = None
            if gfx_open and screen is not None:                        # graphics menu (F1): game frozen like the cheat menu
                import pygame
                _ui_clear(screen)
                if last_surf is not None and not DGL['on']: screen.blit(last_surf, ((screen.get_width() - last_surf.get_width()) // 2, 0))
                draw_gfx_menu(screen, gfx_sel, gfx); _flip(); clock.tick(30); continue
            if menu_open and screen is not None:                       # cheat menu: game frozen (no frames sent), overlay on the last picture
                import pygame
                if DGL['on']: _ui_clear(screen)
                elif last_surf is not None: screen.fill((0, 0, 0)); screen.blit(last_surf, ((screen.get_width() - last_surf.get_width()) // 2, 0))
                draw_cheat_menu(screen, menu_sel, cheat_flags, lsel_i, lchar); _flip(); clock.tick(30); continue
            for ja_ in (a.jump_at.split(',') if a.jump_at else ()):                 # FRAME:INDEX[:CHAR][,FRAME:INDEX[:CHAR]...]
                if f == int(ja_.split(':')[0]): jump_req = int(ja_.split(':')[1]); lchar = int(ja_.split(':')[2]) if ja_.count(':') > 1 else lchar
            t1 = time.time()
            if pend is not None: comp.prepare(pend[0])
            elif last is not None: comp.prepare(last[0])
            stats['prep'] = stats.get('prep', 0) + time.time() - t1; t1s = time.time()
            jr = 0
            if jump_req is not None:                                  # level select: every worker reboots and loads the act (about 5 s), then all continue in lockstep
                z_, a_ = LEVELS[jump_req] if GAME not in SRA_LIKE else (0, 0); jr = (((z_ | a_ << 4) + 1) << 16) if GAME not in SRA_LIKE else ((jump_req + 1) << 16); jr |= (lchar << 27); jr_sra = GAME == 'A3Y'; jr_lvl = jump_req; jump_req = None; comp.next_view = None; comp.views.clear(); comp.cams.clear(); comp.camA.clear()
                if screen is not None:
                    import pygame; f_ = pygame.font.Font(None, 48); screen.fill((0, 0, 0)); t_ = f_.render(('Next stage: ' + level_name(jr_lvl) + ' (enter any stage)') if jr_sra else ('Loading ' + level_name(jr_lvl if GAME == 'BXS' else LEVELS.index((z_, a_))) + '...'), True, (255, 215, 80))
                    screen.blit(t_, ((screen.get_width() - t_.get_width()) // 2, screen.get_height() // 2)); _flip()
                    if DGL['on']: screen.fill((0, 0, 0, 0))   # m296: the direct window's overlay surface is cleared again (the loading text stayed over the picture)
            nv = comp.next_view if comp.camera == 'sonic' else None; comp.views.append(nv)
            if viewlog is not None and pend is not None: hh_ = pend[0][0]['hdr']; viewlog.write('%d %s %d %d %d %d\n' % (f, '%d %d' % nv if nv else '- -', hh_[2] >> 8, hh_[3] >> 8, hh_[20] >> 8, hh_[21] >> 8))
            sreq = state_req | ((1 << 29) if (a.load_state_at and f == a.load_state_at) or (os.environ.get('SR_LOAD_AGAIN') and f == int(os.environ['SR_LOAD_AGAIN'])) else 0) | ((1 << 28) if a.save_state_at and f == a.save_state_at else 0); state_req = 0
            comp.cheats = cheat_flags
            if GAME == 'BXS' and (cheat_flags & 128) and (not NATIVE_USE or getattr(comp, '_wbfail', False)): cheat_flags &= ~128; comp.cheats = cheat_flags; print('Widescreen bosses: off for this session (the 3D renderer is not available)', flush=True)   # m309: never the unwidened 1x picture stretched
            x2b_ = 64 if (X2_MODE == 'on' or (X2_MODE in ('auto', 'stage') and X2S['left'] > 0)) else 0
            sv_ = getattr(comp, 'last', None) is not None and comp.last[1] == 'stage' and comp.layout == 'view' and nv is not None and not jr and not sreq
            NORGB[0] = NORGB[0] + 1 if sv_ else 0; nrb_ = 0x100 if NORGB[0] >= 30 and not os.environ.get('SR_FULLBG') else 0   # Addendum 117: the centre worker skips its picture
            NORGB[1] = NORGB[1] + 1 if getattr(comp, '_twoscr', False) and not jr and not sreq else 0; nrd_ = 0x200 if NORGB[1] >= 10 else 0
            NORGB[2] = NORGB[2] + 1 if comp.layout == 'boss' and not jr and not sreq else 0; nlo_ = 0x200 if NORGB[2] >= 10 else 0   # boss arenas (compose_boss) never use the lower workers   # Addendum 117: two-screen boss view: the other workers draw nothing
            rs_ = RESYNC; rsave_ = rs_['phase'] == 1 and not jr and not sreq; rload_ = rs_['phase'] == 2 and not jr and not sreq   # Addendum 126: worker resync
            if rsave_: rs_['phase'] = 2
            elif rload_: rs_['phase'] = 0; rs_['last'] = f; print('resync: reloaded %d worker(s) from the centre worker' % len(rs_['targets']), file=sys.stderr)
            elif rs_['phase'] and (jr or sreq): rs_['phase'] = 0
            for D, w in list(ws.items()) + list(wlow.items()): w.send(mask, (touch or 0) | (0x100000 if rsave_ and w is ws.get(0) else 0) | (0x200000 if rload_ and id(w) in rs_['targets'] else 0), None if nv is None else nv[0] + int(round((comp.ox + D) * XK)), None if nv is None else nv[1], cheat_flags | jr | sreq | x2b_ | (nrb_ if D == 0 and w.full else 0) | (0 if w.full else nrd_) | (nlo_ if w in wlow.values() else 0))   # world X of the pass's screen x = 0 (Colors: squeezed, Addendum 90)
            if ref is not None: ref.send(mask, touch, None, None, cheat_flags | jr | sreq | x2b_)
            stats['send'] = stats.get('send', 0) + time.time() - t1s
            def recv_all():
                ps = {D: w.recv() for D, w in ws.items()}; lw = {D: w.recv() for D, w in wlow.items()} or None
                rg = ref.recv()['rgb'] if ref is not None else None
                return ps, lw, rg
            if pend is None or not a.pipeline:              # sequential (first frame, or --no-pipeline)
                pend = recv_all(); comp.vofs = 0
                if not a.pipeline: cur = pend; pend = None
                else: f += 1; continue
            else: cur = pend; comp.vofs = 1                   # pipelined: compose frame f-1 while the workers run frame f
            last = cur; passes, comp.lower, refrgb = cur
            if refrgb is not None and os.environ.get('SR_SAVE_REF') and f >= a.start and (f - a.start) % a.every == 0:   # debug: the plain DS reference worker's screens
                from PIL import Image as _I; _I.fromarray(np.concatenate([refrgb[0], refrgb[1]], 0)).save('%s/ref%05d.png' % (os.environ['SR_SAVE_REF'], f))
            if 0 in passes and not os.environ.get('SR_NO_RESYNC') and RESYNC['phase'] == 0:   # Addendum 126 (user: Coral Cave ghosts - old animations in wrong places): a worker
                k0_ = tuple(int(x_) for x_ in passes[0]['hdr'][20:22]) + tuple(int(x_) for x_ in passes[0]['hdr'][2:4])   # whose game diverged from the centre one (player / camera differ)
                bad_ = [w_ for D_, r_ in list(passes.items()) + [('lo%d' % D_, r_) for D_, r_ in (comp.lower or {}).items()] for w_ in [ws.get(D_) if not isinstance(D_, str) else wlow.get(int(D_[2:]))]
                        if w_ is not None and w_ is not ws.get(0) and tuple(int(x_) for x_ in r_['hdr'][20:22]) + tuple(int(x_) for x_ in r_['hdr'][2:4]) != k0_]
                if bad_ and all(abs(v_) < (1 << 24) for v_ in k0_): RESYNC['n'] = RESYNC.get('n', 0) + 1
                else: RESYNC['n'] = 0
                if RESYNC['n'] >= 3 and f - RESYNC.get('last', -999) > 60:   # 3 frames in a row; at most once a second: reload them from the centre worker's state
                    RESYNC['phase'] = 1; RESYNC['targets'] = {id(w_) for w_ in bad_}; RESYNC['n'] = 0; RESYNC['count'] = RESYNC.get('count', 0) + 1
                    print('resync: %d worker(s) diverged at frame %d (centre %s)' % (len(bad_), f, k0_), [(w_.D, w_.full, tuple(int(x_) for x_ in r_['hdr'][20:22]) + tuple(int(x_) for x_ in r_['hdr'][2:4])) for w_ in bad_ for r_ in [next(rr_ for DD_, rr_ in list(passes.items()) + list((comp.lower or {}).items()) if (ws.get(DD_) is w_ or wlow.get(DD_) is w_))]], file=sys.stderr)
            if X2_MODE == 'stage':   # Addendum 111: Rush 1: 2x inside stages / bosses / special stages (all workers switch on the same frame, before play starts);
                _, bo_, in_ = comp.classify(passes[0]['hdr'], display=False)   # 1x through menus and level loads, so the load before an act runs at full frame rate
                if in_ or bo_ or getattr(comp, 'special', False): X2S['left'] = 1; X2S['out'] = 0
                else:
                    X2S['out'] = X2S.get('out', 0) + 1
                    if X2S['out'] >= 30: X2S['left'] = 0
                if os.environ.get('SR_X2LOG') and f % 30 == 0: print('X2', f, X2S['left'], file=sys.stderr)
            if X2_MODE == 'auto':   # all games (Addendum 105: Rush 1 with Super lagged too)                              # Addendum 102: adaptive 2x ARM9 clock (all workers switch on the same frame)
                ids_ = [int(r_['hdr'][29]) for r_ in list(passes.values()) + list((comp.lower or {}).values())]
                eq_ = min(((v_ & 0xFFFF) / 1000.0) * 2 - 1 if v_ & 0x10000 else (v_ & 0xFFFF) / 1000.0 for v_ in ids_)   # idle at the 1x clock (2x idle i -> 2i - 1)
                X2S['hist'].append(eq_); X2S['hist'] = X2S['hist'][-90:]
                cl_ = getattr(comp, 'last', None); st_ = cl_[0] if cl_ else None
                if eq_ < X2_ON and cl_ and cl_[1] == 'stage': X2S['left'] = 1; X2S['stage'] = st_   # on: stays on for the rest of this stage
                elif X2S['left'] > 0 and st_ != X2S.get('stage') and cl_ and cl_[1] != 'stage': X2S['left'] = 0   # off only outside a stage (switching down
                                                                                    # mid-stage left the workers' cycle remainders different: 1-frame desyncs)
                if os.environ.get('SR_X2LOG') and (f % 30 == 0 or eq_ < 0.25): print('X2', f, round(eq_, 3), X2S['left'], file=sys.stderr)
            if GAME in SUPER_SFX_GAMES and os.environ.get('SR_SUPER_SFX', '1') != '0':   # m262 (user): Rush 1's SE_Item (Rush Adventure: the same sequence, SE_Item_on;
                h26_ = bool(passes[0]['hdr'][26]) if 0 in passes and 'hdr' in passes[0] else False   #  not in Colors) when Super starts in a stage: the first Super frame
                stg_ = getattr(comp, 'last', None) is not None and comp.last[1] == 'stage'   #  after >= 10 frames without it (a state loaded in Super stays quiet)
                ss_ = SUPER_SFX_ST
                if h26_ and stg_ and ss_['off'] >= 10:
                    ss_['n'] += 1
                    if os.environ.get('SR_SUPER_SFXLOG'): print('SUPERSFX f%d' % f, file=sys.stderr, flush=True)
                    if audio_out is not None:
                        arr_ = _super_sfx(audio_out.rate)
                        if arr_ is not None: audio_out.play_sfx(arr_)
                ss_['off'] = 0 if (h26_ or not stg_) else ss_['off'] + 1
            if screen is not None and audio_out is not None and not menu_open: audio_out.push(passes[0].get('pcm', b''))
            if os.environ.get('SR_PCMLOG'):
                pc_ = np.frombuffer(passes[0].get('pcm', b''), np.int16); _PCMA.append(float(np.abs(pc_).mean()) if len(pc_) else 0.0)
                if f % 120 == 0: print('PCM f%d silent %.2f mean %.0f' % (f, np.mean(np.array(_PCMA) < 20), np.mean(_PCMA)), flush=True); _PCMA.clear()
            fdisp = f - 1 if a.pipeline else f
            t2 = time.time()
            realrgb = refrgb if ref is not None else passes[0].get('rgb')
            if ref is not None and realrgb is not None and os.environ.get('SR_DSDUMP') and fdisp in {int(x_) for x_ in os.environ['SR_DSDUMP'].split(',')}:   # m233 debug: the plain reference DS screens
                from PIL import Image as _I; _I.fromarray(np.concatenate([np.asarray(realrgb[0], np.uint8), np.asarray(realrgb[1], np.uint8)], 0)).save('/tmp/dsref_%d.png' % fdisp)
            if os.environ.get('SR_VDBG') and fdisp >= 1600 and fdisp % 4 == 0:
                o_ = passes[0][(0, 'obj')]; hh = passes[0]['hdr']
                if len(o_): yy, xx = o_[:, 0] // 256, o_[:, 0] % 256; k_ = (yy > 30) & (xx > 40); print(fdisp, 'sent', list(comp.views)[-4:], 'sonic', hh[20] // 256, hh[21] // 256, 'cam', hh[2] // 256, hh[3] // 256, 'objbox', (int(xx[k_].min()), int(yy[k_].min()), int(xx[k_].max()), int(yy[k_].max())) if k_.any() else None)
            comp.cur_f = fdisp
            if PASSREC is not None and PASSREC[1] <= fdisp < PASSREC[1] + PASSREC[2]:   # Addendum 117: record compose inputs for the offline replay benchmark (tools/replay.py)
                PASSREC[3].append({'f': fdisp, 'passes': passes, 'lower': comp.lower, 'views': list(comp.views), 'vofs': comp.vofs, 'cheats': comp.cheats})
                if len(PASSREC[3]) == PASSREC[2]:
                    import pickle; pickle.dump({'game': GAME, 'width': a.width, 'rom': a.rom, 'recs': PASSREC[3]}, open(PASSREC[0], 'wb'), protocol=4); print('PASSREC saved', PASSREC[0], file=sys.stderr)
            if GAME == 'BXS' and 0 in passes:                                 # m316 (GitHub issue 2): the stage scale of the ROM in use, from the worker (hdr[29] bit 31): the original
                xk_ = 1.0 if (int(passes[0]['hdr'][29]) >> 31) & 1 else 340.0 / 256.0   #  game draws its stages 1:1; 340 / 256 is a zoom-out patched ROM
                if xk_ != XK: globals()['XK'] = xk_; inp.COL_WW = _WW(); _col_zones(); comp._laycache = {}; comp.next_view = None; print('Colors stage scale: %s' % ('1:1 (original ROM)' if xk_ == 1.0 else '340 / 256 (zoom-out patched ROM)'), flush=True)
            comp.unsq = not os.environ.get("SR_SQ") and not (GAME == 'BXS' and XK == 1.0)   # m293 (user): "As on DS" dropped - Colors is drawn at its art resolution (SR_SQ=1: test only)   # m149 (m249: SR_SQ=1 forces "As on DS", tests; m251: Unsqueezed is the default again - the terrain art is drawn 1:1, loops are round there)
            fut_ = _CEX.submit(_timed, comp.compose, passes)                  # Addendum 61: compose on its own thread (keeps the GL context on one thread) while
            fw_ = 0.0
            if pend_draw[0] is not None and screen is not None and not os.environ.get('SR_DRAW_OLD'): _draw(pend_draw[0]); pend_draw[0] = None
            if pflip[0] and screen is not None:                         # the main thread presents the previous frame (VSync wait overlaps the compose)
                import pygame; t6 = time.time(); _flip(wait=False); fw_ = time.time() - t6 + DGL.pop('pt', 0.0); stats['flip'] = stats.get('flip', 0) + fw_; pflip[0] = False   # (m134: + the own-context present time)
                clock.tick() if (gfx.get('vsync', True) and _hz60() and not DGL.get('scr_novs')) else (clock.tick(60) if (gfx.get('vsync', True) and not DGL.get('scr_novs')) else (_pace60(), clock.tick()))   # m182: deadline pacing only with VSync off (m181 with VSync on: 46.9 fps, the two clocks fought)
            (img, ingame), ct_ = fut_.result(); seen[comp.last] += 1; _gc_scene(comp.last); t3 = time.time(); stats['comp'] += ct_   # compose time itself (not the overlapped VSync wait)
            if os.environ.get('SR_FTIME'): print('FT', getattr(comp, 'cur_f', -1), '%.1f' % (ct_ * 1000), comp.last, file=sys.stderr)   # m315 debug: compose ms per frame
            DGL['scr_novs'] = bool(DGL['on'] and getattr(comp, '_dsframe', False) and os.environ.get('SR_SCR_NOVSYNC'))   # m249 (user: tearing on the menus): VSync stays on there too (the menu 3D now stays on the GPU, see screen_hires_lay); SR_SCR_NOVSYNC=1: m187's menu VSync off   # m187 (user: hub 54.5 fps in the direct window, 59.8 on SDL; 60.0 with VSync off): these screens read 3D back every second frame, and in the renderer's own context a read after a VSync swap waits for the display refresh. Presented without VSync, paced by the 60 Hz schedule
            if os.environ.get('SR_COMPLOG'): print('COMPT', f, '%.1f' % (ct_ * 1000), comp.last, file=sys.stderr, flush=True)   # m183 (development): compose ms per frame
            r0f = passes.get(0, {})
            if os.environ.get('SR_SAVE_DS'):
                from PIL import Image
                for D_, r_ in passes.items():
                    if D_ != 0 and 'rgb' in r_: Image.fromarray(np.concatenate([r_['rgb'][0], r_['rgb'][1]], 0)).save('%s/ds%05d_%+d.png' % (os.environ['SR_SAVE_DS'], fdisp, D_))
            if os.environ.get('SR_SAVE_DS') and 'rgb' in r0f:                                   # debug (Addendum 133): the real DS screens (centre worker) of every frame
                from PIL import Image; Image.fromarray(np.concatenate([r0f['rgb'][0], r0f['rgb'][1]], 0)).save('%s/ds%05d.png' % (os.environ['SR_SAVE_DS'], fdisp))
            if os.environ.get('SR_FORCE_BLACK') and ingame: img = np.zeros_like(img)   # test hook for the safety net
            if ingame and 'rgb' in r0f and img.shape[1] != 256 and not (int(r0f['hdr'][30]) & 2):   # safety net (m35): widescreen picture black while the DS screens show something
                ds_ = r0f['rgb']                                                 # (special stages, unrecognised scenes): show the DS screens side by side instead
                dark = img[::8, ::8].mean() < 10 and ds_[:, ::8, ::8].mean() > 25
                fb_n = min(30, fb_n + 1) if dark else max(0, fb_n - 1)
                if fb_n >= 10: fb_on = True
                elif fb_n == 0: fb_on = False
                if fb_on: img = np.ascontiguousarray(np.concatenate([ds_[0], ds_[1]], 0)); ingame = False
                if FBLOG is not None: FBLOG.append(fb_on)
            if a.check and ingame and realrgb.std() < 3: blank += 1                     # blank/white/black real frame: not a meaningful match
            elif a.check and ingame:
                r = realrgb; ox = comp.ox
                hud = comp.hud_split(passes)[0]
                if comp.layout == 'view':          # moving camera: put the real DS screens on our canvas at (real camera - view) and compare the overlap
                    col, row = comp.realpos; H_, W_ = img.shape[:2]; good = tot = 0
                    for scr, dy in ((0, 0), (1, 272)):
                        y0 = row + dy; ys0, ys1 = max(0, -y0), min(192, H_ - y0); xs0, xs1 = max(0, -col), min(256, W_ - col)
                        if ys1 > ys0 and xs1 > xs0:
                            m_ = np.abs(img[y0 + ys0:y0 + ys1, col + xs0:col + xs1].astype(int) - r[scr][ys0:ys1, xs0:xs1].astype(int)).max(2) <= 8
                            keep = ~HUD_ZONES[ys0:ys1, xs0:xs1] & comp.fgmask[y0 + ys0:y0 + ys1, col + xs0:col + xs1]; good += (m_ & keep).sum(); tot += keep.sum()
                    y0 = row; ys0, ys1 = max(0, -y0), min(192, H_ - y0); xs0, xs1 = max(0, -col), min(256, W_ - col)
                    if os.environ.get('SR_LAYSTAT') and ys1 > ys0 and xs1 > xs0:
                        bad_ = np.abs(img[y0 + ys0:y0 + ys1, col + xs0:col + xs1].astype(int) - r[0][ys0:ys1, xs0:xs1].astype(int)).max(2) > 8
                        kk = ~HUD_ZONES[ys0:ys1, xs0:xs1]
                        for nm, L in comp.lay.items():
                            Lc = L[y0 + ys0:y0 + ys1, col + xs0:col + xs1] & kk; lst.setdefault(nm, [0, 0]); lst[nm][0] += (Lc & bad_).sum(); lst[nm][1] += Lc.sum()
                    if tot >= 2000: scores.append(good / tot); worst.append((scores[-1], fdisp))
                    if tot >= 2000 and good / tot < float(os.environ.get('SR_CHECK_TH', '0.98')) and os.environ.get('SR_CHECK_DUMP'):   # debug: our picture | the DS's own | difference
                        from PIL import Image as _I; y0 = row; ys0, ys1 = max(0, -y0), min(192, H_ - y0); xs0, xs1 = max(0, -col), min(256, W_ - col); ours_ = img[y0 + ys0:y0 + ys1, col + xs0:col + xs1]; ds_ = r[0][ys0:ys1, xs0:xs1]
                        if ours_.shape != ds_.shape: ours_ = ds_
                        dif_ = ((np.abs(ours_.astype(int) - ds_.astype(int)).max(2) > 8) * 255).astype(np.uint8)
                        if ds_.size: _I.fromarray(np.concatenate([ours_, ds_, np.repeat(dif_[:, :, None], 3, 2)], 1)).save(os.path.join(os.environ['SR_CHECK_DUMP'], 'c%05d_%03d.png' % (fdisp, int(good / tot * 1000))))
                    if os.environ.get('SR_ALIGN') and fdisp % 50 == 0:
                        res = []
                        for ddy in range(-4, 5):
                            for ddx in range(-4, 5):
                                y0 = row + ddy; x0 = col + ddx
                                if y0 < 0 or x0 < 0 or y0 + 192 > H_ or x0 + 256 > W_: continue
                                kk = comp.fgmask[y0:y0 + 192, x0:x0 + 256] & ~HUD_ZONES
                                mm = np.abs(img[y0:y0 + 192, x0:x0 + 256].astype(int) - r[0].astype(int)).max(2) <= 8
                                res.append(((mm & kk).sum() / max(1, kk.sum()), ddx, ddy))
                        res.sort(reverse=True); print('align', fdisp, res[:3], 'at 0,0:', [x for x in res if x[1] == 0 and x[2] == 0])
                    if a.out and fdisp >= a.start and (fdisp - a.start) % a.every == 0:
                        from PIL import Image
                        panels = []                                   # per DS screen, aligned exactly as the score: real | ours | red = scored mismatch, green = scored match
                        for scr_, dy_ in ((0, 0), (1, 272)):
                            y0_ = row + dy_; mine_ = np.zeros((192, 256, 3), np.uint8); fm_ = np.zeros((192, 256), bool)
                            ys0, ys1 = max(0, -y0_), min(192, H_ - y0_); xs0, xs1 = max(0, -col), min(256, W_ - col)
                            if ys1 > ys0 and xs1 > xs0:
                                mine_[ys0:ys1, xs0:xs1] = img[y0_ + ys0:y0_ + ys1, col + xs0:col + xs1]
                                fm_[ys0:ys1, xs0:xs1] = comp.fgmask[y0_ + ys0:y0_ + ys1, col + xs0:col + xs1] & ~HUD_ZONES[ys0:ys1, xs0:xs1]
                            bad_ = fm_ & (np.abs(mine_.astype(int) - r[scr_].astype(int)).max(2) > 8)
                            panels.append(np.concatenate([r[scr_], mine_, (bad_[..., None] * np.array([255, 0, 0]) + (fm_ & ~bad_)[..., None] * np.array([0, 90, 0])).astype(np.uint8)], 1))
                        Image.fromarray(np.concatenate([panels[0], np.full((4, 768, 3), 255, np.uint8), panels[1]], 0)).save(f'{a.out}/d{saved:05d}.png')
                        if os.environ.get('SR_REALDUMP'): Image.fromarray(np.concatenate([r[0], np.zeros((8, 256, 3), np.uint8), r[1]], 0)).save(f'{a.out}/r{saved:05d}.png')
                        open(f'{a.out}/pos.txt', 'a').write(f'{saved} f{fdisp} realpos {col},{row} view {comp.views[-1 - comp.vlag - comp.vofs]} cam {comp.cams[0]} sonic {passes[0]["hdr"][20]/256:.1f},{passes[0]["hdr"][21]/256:.1f} camx {passes[0]["hdr"][2]/256:.1f} camy {passes[0]["hdr"][3]/256:.1f},{passes[0]["hdr"][4]/256:.1f} etop {0 if passes[0]["hdr"][5] & 0x8000 else 1}\n')   # (Addendum 121: both screens' cameras)
                elif comp.layout == 'boss':          # 2x frame: sample every 2nd pixel; only the top screen exists; paused frames (panel overlay) are skipped
                    if comp.paused: scores.append(1.0); worst.append((1.0, fdisp))
                    else:
                        o_ = (comp.bw - 256) // 2; im = img[::2, ::2]
                        hc = np.zeros((192, comp.bw), bool); hc[:, :256] = hud                    # where our left-anchored HUD was drawn on the canvas
                        top = (np.abs(im[:192, o_:o_ + 256].astype(int) - r[0].astype(int)).max(2) <= 8) | hud | hc[:, o_:o_ + 256]
                        scores.append(top.mean()); worst.append((scores[-1], fdisp))
                else:
                    top = (np.abs(img[:192, ox:ox + 256].astype(int) - r[0].astype(int)).max(2) <= 8) | hud
                    bot = np.abs(img[272:384, ox:ox + 256].astype(int) - r[1][:112].astype(int)).max(2) <= 8
                    scores.append((top.mean() * 192 + bot.mean() * 112) / 304); worst.append((scores[-1], fdisp))
            if a.out and fdisp >= a.start and (fdisp - a.start) % a.every == 0:
                from PIL import Image; Image.fromarray(img).save(f'{a.out}/f{saved:05d}.png'); saved += 1
                if os.environ.get('SR_OUT_HIRES') and N3MOD_.to_rgb(getattr(comp, 'hires', None)) is not None:
                    try: Image.fromarray(np.asarray(N3MOD_.to_rgb(comp.hires), np.uint8)).save(f'{a.out}/h{saved - 1:05d}.png')
                    except Exception: pass   # (debug dump: a non-picture hires at boot)   # Addendum 135
                if a.check and ingame and comp.layout not in ('boss', 'view'):
                    r = realrgb; ox = comp.ox; mine = np.concatenate([img[:192, ox:ox + 256], img[272:384, ox:ox + 256]], 0); real = np.concatenate([r[0], r[1][:112]], 0)
                    df = (np.abs(mine.astype(int) - real.astype(int)).max(2) > 8)[..., None] * np.array([255, 0, 0], np.uint8)
                    Image.fromarray(np.concatenate([real, mine, df.astype(np.uint8)], 1)).save(f'{a.out}/d{saved - 1:05d}.png')
            if screen is not None: pend_draw[0] = img                      # Addendum 114: drawn at the flip, overlapping the next frame's compose
            if screen is not None and os.environ.get('SR_DRAW_OLD'): _draw(img); pend_draw[0] = None
            if a.pipeline:
                t4 = time.time(); pend = recv_all(); stats['wait'] += time.time() - t4
                if TIMELOG is not None: TIMELOG.write('%d %.1f %.1f %s\n' % (f, (time.time() - t4) * 1000, (t3 - t2) * 1000, comp.last[1]))   # per-frame timing (Addendum 44)
            f += 1
    except KeyboardInterrupt: pass
    finally:
        for w in list(ws.values()) + list(wlow.values()): w.close()
        if OBJH:
            o = np.array([x[0] for x in OBJH]).sum(0); W_ = len(o); bands = [(0, 100), (100, 213), (213, 341), (341, 469), (469, 583), (583, W_)]
            print('sprite pixels per column band (avg per column):', [(a_, b_, round(o[a_:b_].mean(), 1)) for a_, b_ in bands])
        if lst: print('bad/compared by layer:', {k: (int(v[0]), int(v[1]), round(v[0] / max(1, v[1]), 4)) for k, v in lst.items()})
    dt = time.time() - t0
    print('%d frames in %.1fs = %.1f fps  (worker wait %.0f ms/f, compose %.0f ms/f)' % (f, dt, f / dt, stats['wait'] / f * 1000, stats['comp'] / f * 1000) + '  prep %.1f send %.1f draw %.1f flip %.1f' % tuple(stats.get(k, 0) / f * 1000 for k in ('prep', 'send', 'draw', 'flip')))
    if FBLOG is not None: print(f'safety net: active on {sum(FBLOG)} of {len(FBLOG)} stage frames')
    if GPU_CHECK and GPU_DIFF: print(f'GPU check: {len(GPU_DIFF)} frames, frames with differences {sum(1 for d in GPU_DIFF if d)}, max differing pixels {max(GPU_DIFF)}')
    if AURALOG is not None: np.savetxt(os.environ['SR_AURALOG'], np.array(AURALOG or [(0,) * 3]), fmt='%d')   # Addendum 121
    if SEAMLOG is not None:
        np.savetxt(os.environ['SR_SEAMLOG'], np.array(SEAMLOG or [(0,) * 6]), fmt='%d'); print(f'seam audit: {len(SEAMLOG)} seam samples written')
    if BDLOG:
        d = np.abs(np.diff(np.array(BDLOG), axis=0)); big = int((d[:, :2].max(1) > 12).sum())
        print(f'backdrop: {len(BDLOG)} frames, row jumps > 12 px: {big}, max step {d.max(0).tolist()}')
    print('scenes seen:', {k[0].strip('\x00') + ':' + k[1]: n for k, n in seen.items() if k[0].startswith('z')}, ' blank real frames skipped:', blank)
    if os.environ.get('SR_SYNCLOG'): print('SYNC frames %d desync %d' % tuple(getattr(comp, '_sync', [0, 0])))
    if scores:
        print('fidelity vs real centre window: mean %.4f  min %.4f  (%d in-stage frames)' % (np.mean(scores), np.min(scores), len(scores)))
        bad=[f for sc,f in sorted(worst,key=lambda x:x[1]) if sc<0.99]; rng=[]
        for b in bad:
            if rng and b-rng[-1][1]<=3: rng[-1][1]=b
            else: rng.append([b,b])
        print('frames <0.99 in ranges:', rng[:14]); print('frames >= 0.99: %d of %d' % (sum(1 for x in scores if x >= 0.99), len(scores)))
if __name__ == '__main__': main()
