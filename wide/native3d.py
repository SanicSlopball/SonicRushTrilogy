"""native3d.py - Phase 1 native 3D (Addendum 135): parse the centre worker's 3D export and draw it with native/native3d (OpenGL).

Worker block (wideworker, SR_W3D_EXPORT=1; hdr[30] bit 2): Exp3DState (148 B), u32 n changed 4 KB blocks + (u32 index, 4096 B) each
(0-127 texture VRAM, 128-159 palette VRAM), u32 npolys + npolys * Exp3DPoly (124 B).
The VRAM copy is kept per process (blocks are only sent when they change). render() returns the 3D layer in the capture
format (uint32: alpha5 << 24 | b8 << 16 | g8 << 8 | r8) at view size * scale.
"""
import os, sys, struct, ctypes
import numpy as np, sys, time
T = [0.0]   # Addendum 139: seconds spent in render / hires (perf log)

STATE_SZ, POLY_SZ = 148, 124
_VRAM = np.zeros(640 * 1024, np.uint8)   # 512 KB texture + 128 KB palette (as the renderer's 1024 x 640 byte texture)
_VGEN = [0]                               # bumps when a block arrives (the renderer re-uploads)
_VC = [None]

def read_block(rd):
    st = rd(STATE_SZ)
    nd = struct.unpack('<I', rd(4))[0]
    for _ in range(nd):
        b = struct.unpack('<I', rd(4))[0]; d = rd(4096)
        if b < 160: _VRAM[b * 4096:(b + 1) * 4096] = np.frombuffer(d, np.uint8)
    if nd: _VGEN[0] += 1
    if nd or _VC[0] is None: _VC[0] = _VRAM.copy()
    n = struct.unpack('<I', rd(4))[0]; polys = rd(n * POLY_SZ) if n else b''
    return {'state': st, 'polys': polys, 'n': n, 'vgen': _VGEN[0], 'vram': _VC[0]}   # m138: a copy when blocks changed (the receiving thread runs while compose draws an older frame)

def state_fields(st):
    f = struct.unpack('<7Ii', st[:32]); return dict(zip(('dispcnt', 'alpharef', 'clear1', 'clear2', 'fogcolor', 'fogoffset', 'flush', 'shown3dy'), f))

_LIB = [None]; _CFG = [None]; _LAST = [None, None]
def lib():
    if _LIB[0] is None:
        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'native')
        name = 'native3d.dll' if sys.platform == 'win32' else 'native3d.so'
        L = ctypes.CDLL(os.path.join(d, name)); L.n3d_info.restype = ctypes.c_char_p
        L.n3d_init.argtypes = [ctypes.c_int] * 3
        try: L.n3d_present_hi_k.argtypes = [ctypes.c_int] * 11
        except AttributeError: pass
        try: L.n3d_render_fetch.argtypes = [ctypes.c_void_p]
        except AttributeError: pass
        L.n3d_render.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_int, ctypes.c_void_p]
        L.n3d_hires.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        L.n3d_set_lut.argtypes = [ctypes.c_void_p]
        try: L.n3d_set_art.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]   # m250
        except AttributeError: pass
        L.n3d_present_begin.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float]
        L.n3d_present_hi.argtypes = [ctypes.c_int] * 10
        L.n3d_present_img.argtypes = [ctypes.c_void_p] + [ctypes.c_int] * 10
        L.n3d_present_status.restype = ctypes.c_char_p
        try: L.n3d_present_own_begin.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_float, ctypes.c_int]
        except AttributeError: pass
        try: L.n3d_hires_async.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int] * 4; L.n3d_hires_async.restype = ctypes.c_void_p
        except AttributeError: pass
        _LIB[0] = L
    return _LIB[0]

def init(W, H, scale):
    L = lib()
    if _CFG[0] != (W, H, scale):
        r = L.n3d_init(W, H, scale)
        if r != 0: raise RuntimeError('native3d init failed (%d): %s' % (r, L.n3d_info().decode('utf-8', 'replace')))
        _CFG[0] = (W, H, scale); _LAST[0] = None; _LUTK[0] = None   # m166: a new renderer has an empty lookup texture
        print('native 3D on:', L.n3d_info().decode('utf-8', 'replace'), '%dx%d' % (W * scale, H * scale), flush=True)
    return L

def render(blk, W, H, scale, ox, r0, flags=0, out=None):
    """Draw one exported list at W*scale x H*scale (kept on the GPU for hires()). Returns the 1x layer (H x W, capture format; centre sample
    of each scale x scale block), or with flags bit 4 the full-resolution layer. ox: view column of DS screen x = 0 (centre worker);
    r0: view row of DS screen y = 0 (the band offset)."""
    t0_ = time.perf_counter(); L = init(W, H, scale)
    full = bool(flags & 16); noread = bool(flags & 2)   # m132: flags bit 1 = no readback (the layer stays on the GPU for hires(); returns None)
    if out is None and not noread: out = np.zeros((1, 1), np.uint32) if (flags & 64) else np.zeros((H * scale, W * scale) if full else (H, W), np.uint32)   # m164: async: no buffer yet
    v = blk['vram']; up = 1 if (_LAST[0] is not v or _LAST[1] != blk['vgen']) else 0
    _LAST[0], _LAST[1] = v, blk['vgen']
    vb = np.ascontiguousarray(v); pb = blk['polys']
    st = ctypes.create_string_buffer(blk['state'], STATE_SZ); pp = ctypes.create_string_buffer(pb, max(1, len(pb)))
    r = L.n3d_render(st, vb.ctypes.data, pp, blk['n'], float(ox), float(r0), flags | up, None if out is None else out.ctypes.data)
    LASTR[0] = (id(blk), W, H, scale, ox, r0)   # m141: what the GPU holds now (screen_hires reuses 1x renders)
    try:                                        # m150: per-phase times of this call (perf log 'n3t=')
        if hasattr(L, 'n3d_times'):
            tb_ = (ctypes.c_double * 6)(); L.n3d_times(tb_); TM[0] = [a + b for a, b in zip(TM[0], tb_)]
    except Exception: pass
    T[0] += time.perf_counter() - t0_
    if r < 0: raise RuntimeError('native3d render error %d' % r)
    return out

_LUTK = [None]
PEND = [None]   # m164: key of the render whose 1x readback is in flight (render(flags=64) ... fetch())
def fetch(W, H):
    """m164: the 1x layer of the last render(flags=64): waits for the GPU only now (the CPU work in between overlapped it)."""
    t0_ = time.perf_counter(); out = np.empty((H, W), np.uint32); r = lib().n3d_render_fetch(out.ctypes.data); PEND[0] = None
    T[0] += time.perf_counter() - t0_
    if r != 0: raise RuntimeError('native3d fetch error %d' % r)
    return out
def set_super_ids(lo, hi):
    """m159: polygon IDs (bit i of lo = ID i, of hi = ID 32 + i) recoloured with the lookup when render() gets flags bit 5."""
    L = lib()
    if hasattr(L, 'n3d_set_super_ids'): L.n3d_set_super_ids(ctypes.c_uint32(lo), ctypes.c_uint32(hi))
LASTR = [None]
TM = [[0.0] * 6]   # m150: accumulated ms per n3d_render phase: context, upload, vertices, draws, final, readback
_LUTC = {}
def set_lut_chan(key, table):
    """m315 (user: stutter on fades to white): a lookup whose colour function acts on each channel alone (master brightness): built from a
    256-entry table (uint8) by broadcasting, cached per key - no per-pixel colour function over 262,144 entries per brightness step."""
    if _LUTK[0] == key: return
    if _CFG[0] is None: return
    rgba = _LUTC.get(key)
    if rgba is None:
        x8 = np.arange(64, dtype=np.uint32); x8 = (x8 << 2) | (x8 >> 4); t_ = np.asarray(table, np.uint8)[x8]
        rgba = np.empty((64, 64, 64, 4), np.uint8)                       # index = b6 << 12 | g6 << 6 | r6
        rgba[..., 0] = t_[None, None, :]; rgba[..., 1] = t_[None, :, None]; rgba[..., 2] = t_[:, None, None]; rgba[..., 3] = 255
        if len(_LUTC) > 48: _LUTC.clear()
        _LUTC[key] = rgba
    lib().n3d_set_lut(np.ascontiguousarray(rgba).ctypes.data); _LUTK[0] = key

def set_lut(key, fn, wide=True):
    """Upload the recolour lookup for fn (a per-pixel colour function on capture-format arrays), once per key."""
    if _LUTK[0] == key: return
    if _CFG[0] is None: return
    if os.environ.get('SR_LUTLOG'): print('LUTBUILD', key, 'was', _LUTK[0], file=sys.stderr, flush=True)   # m183 (development): each lookup rebuild (~70 ms)                                               # m166: no renderer yet: upload later (was marked done and never sent)
    i = np.arange(64 ** 3, dtype=np.uint32); r6, g6, b6 = i & 63, (i >> 6) & 63, (i >> 12) & 63
    x8 = lambda v: (v << 2) | (v >> 4)
    v = (np.uint32(31) << 24) | (x8(b6) << 16) | (x8(g6) << 8) | x8(r6)
    o = fn(v.reshape(512, 512), np.ones((512, 512), bool), wide=wide).reshape(-1)
    rgba = np.stack([o & 255, (o >> 8) & 255, (o >> 16) & 255, np.full_like(o, 255)], -1).astype(np.uint8)
    lib().n3d_set_lut(np.ascontiguousarray(rgba).ctypes.data); _LUTK[0] = key

class GPUFrame:
    """Addendum 140: a full-resolution frame left on the GPU (direct presentation): no pixels in Python."""
    def __init__(self, h, w): self.shape = (h, w, 4); self.k = -1
class GPUScreens:
    """m157: the two DS screens of a two-screen scene, each a GPUFrame (frame texture k) or a BGRA array (screens without native 3D)."""
    def __init__(self, items, h, w): self.items = items; self.shape = (h, w, 4)

def share_current():
    """Window thread, window GL context current: the renderer rebuilds its context sharing objects with it. True when registered."""
    try: return lib().n3d_share_current() == 0
    except Exception: return False
OWN = [False]   # m134: frames presented by the renderer's own context on the compose thread (Windows)
def shared(): return _LIB[0] is not None and (OWN[0] or _LIB[0].n3d_shared() == 1)
def own_ok():
    try: return hasattr(lib(), 'n3d_present_own_begin') and lib().n3d_present_own_ok() == 1
    except Exception: return False

def _und(L, und):
    """m165: the under-picture as passed to n3d_hires and the extra flag: RGBA (the GPU painter's readback) goes as it is (flag 2)
    when the library takes it, else as a contiguous RGB copy."""
    und = np.asarray(und)
    if und.ndim == 3 and und.shape[2] == 4:
        if hasattr(L, 'n3d_caps') and (L.n3d_caps() & 1): return np.ascontiguousarray(und, np.uint8), 2
        return np.ascontiguousarray(und[..., :3], np.uint8), 0
    return np.ascontiguousarray(und, np.uint8), 0
def hires(fin, und, mask, dx, dy, use_lut, W, H, scale, out=None, gpu_only=False):
    """The full-resolution frame (H*scale, W*scale, 4) BGRA from the compositor's 1x picture (fin), the same without 3D (und) and the per-pixel mask (see native3d.cpp)."""
    L = lib(); t0_ = time.perf_counter()
    if gpu_only: out = None
    elif out is None: out = np.empty((H * scale, W * scale, 4), np.uint8)   # Addendum 139: BGRA, top-down (the window's layout)
    f = np.ascontiguousarray(fin, np.uint8); u, uf = _und(L, und); m = np.ascontiguousarray(mask, np.uint8)
    r = L.n3d_hires(f.ctypes.data, u.ctypes.data, m.ctypes.data, int(dx), int(dy), (1 if use_lut else 0) | uf, None if out is None else out.ctypes.data)
    if out is None:
        out = GPUFrame(H * scale, W * scale)
        try: out.k = int(L.n3d_hi_latest()) if hasattr(L, 'n3d_hi_latest') else -1   # m157: which frame texture holds it
        except Exception: out.k = -1
    T[0] += time.perf_counter() - t0_
    if r < 0: raise RuntimeError('native3d hires error %d' % r)
    return out

_ASER = [0]
def has_async(): return hasattr(lib(), 'n3d_hires_async') and not os.environ.get('SR_HI_SYNC')
def hires_async(fin, und, mask, dx, dy, use_lut, W, H, scale, serial):
    """m133: as hires(), but the frame is read back without waiting: returns the PREVIOUS call's frame (BGRA top-down, a view of mapped GPU
    memory valid until the next call) when that call had serial - 1, else None. One frame of display latency, no CPU/GPU stall."""
    L = lib(); t0_ = time.perf_counter()
    f = np.ascontiguousarray(fin, np.uint8); u, uf = _und(L, und); m = np.ascontiguousarray(mask, np.uint8)
    p = L.n3d_hires_async(f.ctypes.data, u.ctypes.data, m.ctypes.data, int(dx), int(dy), (1 if use_lut else 0) | uf, int(serial))
    T[0] += time.perf_counter() - t0_
    if not p: return None
    return np.ctypeslib.as_array(ctypes.cast(p, ctypes.POINTER(ctypes.c_uint8)), shape=(H * scale, W * scale, 4))

def has_art():
    try: return hasattr(lib(), 'n3d_set_art') and (lib().n3d_caps() & 4) != 0
    except Exception: return False
def set_art(rgba, xk=340):
    """m250: Colors terrain at its art resolution (H x Wa x 4, A = 255 opaque) for the next hires() call (mask bit 3 pixels). None: off."""
    L = lib()
    if rgba is None: L.n3d_set_art(None, 0, 0, 256); return
    a = np.ascontiguousarray(rgba, np.uint8); r = L.n3d_set_art(a.ctypes.data, int(a.shape[1]), int(a.shape[0]), int(xk))
    if r < 0: raise RuntimeError('native3d set_art error %d' % r)

def up_bgra(rgb, scale):
    """Addendum 139: a 1x RGB picture as a full-resolution BGRA frame (whole-step upscale), to fill parts without native 3D."""
    rgb = np.asarray(rgb, np.uint8); h, w = rgb.shape[:2]; o = np.empty((h, w, 4), np.uint8)
    o[..., 0] = rgb[..., 2]; o[..., 1] = rgb[..., 1]; o[..., 2] = rgb[..., 0]; o[..., 3] = 255
    return np.repeat(np.repeat(o, scale, 1), scale, 0)   # m165: columns first (same array, whole-row copies)

def to_rgb(img):
    """Full-resolution frame -> RGB for saving (BGRA frames are converted, RGB passed through; None for frames left on the GPU)."""
    if isinstance(img, (GPUFrame, GPUScreens)): return None
    img = np.asarray(img); return img[..., [2, 1, 0]] if img.ndim == 3 and img.shape[2] == 4 else img

def present(desc, fill, ui, dw, dh, linear, own=False, vsync=True, ov=None):
    """Addendum 140: window thread. desc: list of ('hi', (x, y, w, h), (sw, sh)) | ('img', array, (x, y, w, h)) in logical px; ui: the
    transparent overlay pygame Surface (logical size). Maps logical px to the window (dw x dh, centred, aspect kept) and draws."""
    import pygame
    L = lib(); LW, LH = ui.get_size(); sc = min(dw / LW, dh / LH); ox = (dw - LW * sc) / 2; oy = (dh - LH * sc) / 2
    mp = lambda r: (int(round(ox + r[0] * sc)), int(round(oy + r[1] * sc)), max(1, int(round(r[2] * sc))), max(1, int(round(r[3] * sc))))
    if own:                                                                # m134: compose thread, renderer's own context on the window; swaps at the end
        if L.n3d_present_own_begin(dw, dh, fill[0] / 255.0, fill[1] / 255.0, fill[2] / 255.0, 1 if vsync else 0) != 0: return None, (ox, oy, sc)
        try: return _present_items(L, desc, ui, dh, mp, linear, ov, dw), (ox, oy, sc)
        finally: L.n3d_present_own_end()
    if L.n3d_present_begin(0, dw, dh, fill[0] / 255.0, fill[1] / 255.0, fill[2] / 255.0) != 0: return None, (ox, oy, sc)   # m131: the window cannot draw
    r_ = _present_items(L, desc, ui, dh, mp, linear, None, dw)
    _glshot(dw, dh)
    return r_, (ox, oy, sc)
_GLSHOT = [0]
def _glshot(dw, dh):
    """debug (SR_GLSHOT=n,m,...): read the window back after the n-th present (Linux test runs: Xvfb + EGL) -> glshot_NNNNN.png"""
    _GLSHOT[0] += 1
    if not os.environ.get('SR_GLSHOT') or _GLSHOT[0] not in {int(x) for x in os.environ['SR_GLSHOT'].split(',')}: return
    try:
        gl_ = ctypes.CDLL('libGL.so.1'); w_, h_ = int(dw), int(dh); buf_ = (ctypes.c_ubyte * (w_ * h_ * 3))()
        gl_.glPixelStorei(0x0D05, 1); gl_.glReadPixels(0, 0, w_, h_, 0x1907, 0x1401, buf_)
        a_ = np.frombuffer(buf_, np.uint8).reshape(h_, w_, 3)[::-1]
        from PIL import Image; Image.fromarray(np.ascontiguousarray(a_)).save('glshot_%05d.png' % _GLSHOT[0])
    except Exception as e_: print('glshot', e_, file=sys.stderr)
def _present_items(L, desc, ui, dh, mp, linear, ov=None, dw=None):
    import pygame
    ok = True
    for it in desc or ():
        if it[0] == 'hi':
            x, y, w, h = mp(it[1]); ok &= L.n3d_present_hi(dh, x, y, w, h, it[3] if len(it) > 3 else 0, 0, it[2][0], it[2][1], 1 if linear else 0) == 0   # m149: it[3] = source x (unsqueeze crop)
        elif it[0] == 'hik':                                               # m157: a given frame texture (two-screen scenes)
            x, y, w, h = mp(it[1]); ok &= L.n3d_present_hi_k(int(it[3]), dh, x, y, w, h, 0, 0, it[2][0], it[2][1], 1 if linear else 0) == 0
        elif it[0] == 'hia':                                               # m292: the Colors art frame (640 x 360 art px) at the largest whole-number scale, centred
            aw, ah = it[1]; dw = int(dw if dw is not None else it[2]); n = max(1, min(int(dw // aw), int(dh // ah))); w, h = aw * n, ah * n; x, y = (dw - w) // 2, (dh - h) // 2
            if len(it) > 4 and it[4] is not None:                         # (no GPU frame: the CPU picture, nearest)
                a = np.ascontiguousarray(it[4][..., :3]); L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 0, dh, x, y, w, h, 0, 0)
            else: ok &= _artlib().n3d_present_hia(dh, x, y, w, h, 0) == 0
            for item in (it[3] or ()):                                     # overlay pieces at that scale (the HUD): fn(fx, fy, fw, fh) -> [(rgba, x, y, n)]
                for pc, px, py, pn in item(x, y, w, h):
                    a = np.ascontiguousarray(pc); L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 2, dh, px, py, a.shape[1] * pn, a.shape[0] * pn, 0, 1)
        elif it[0] == 'scr2':                                              # m294: Colors two-screen scenes at art width, stacked, whole-number scale (window px)
            dw2 = int(dw if dw is not None else 0) or int(it[2])
            for e, (x, y, w, h) in zip(it[1], scr2_layout([e[2] for e in it[1]], dw2, dh, it[3] if len(it) > 3 else True)):
                kind, pay, aw, sw, sh = e[:5]
                if os.environ.get('SR_SCR2LOG') and _GLSHOT[0] % 50 == 0: print('SCR2', _GLSHOT[0], kind, (x, y, w, h), dw, dh, getattr(pay, 'shape', pay), file=sys.stderr)
                if kind == 'hik': ok &= L.n3d_present_hi_k(int(pay), dh, x, y, w, h, 0, 0, sw, sh, 1 if linear else 0) == 0
                elif kind == 'hiak': ok &= L.n3d_present_hia_k(int(pay), dh, x, y, w, h, 1 if linear else 0) == 0   # (boss screen: its art frame texture)
                else: a = np.ascontiguousarray(pay); L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 1 if a.shape[2] == 4 else 0, dh, x, y, w, h, 1 if linear else 0, 0)
                if len(e) > 5 and e[5] is not None:                       # (boss arenas: the 2D at art width over the 3D, nearest, alpha)
                    a = np.ascontiguousarray(e[5]); L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 2, dh, x, y, w, h, 0, 1)
        elif it[0] == 'hudw':                                              # m291: Colors HUD pieces at a whole-number scale in window px, nearest filtering
            for pc, x, y, n in it[1](*mp(it[2])):
                a = np.ascontiguousarray(pc); L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 2, dh, x, y, a.shape[1] * n, a.shape[0] * n, 0, 1)
        elif it[0] == 'ovl':                                               # m252: an RGBA piece drawn over the frame (Colors HUD in the Unsqueezed view)
            a = np.ascontiguousarray(it[1]); x, y, w, h = mp(it[2])
            L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], 2, dh, x, y, w, h, 1 if linear else 0, 1)
        else:
            a = np.ascontiguousarray(it[1]); x, y, w, h = mp(it[2]); fmt = 1 if a.shape[2] == 4 else 0
            L.n3d_present_img(a.ctypes.data, a.shape[1], a.shape[0], fmt, dh, x, y, w, h, 1 if linear else 0, 0)
    if ov is None: ov = overlay(ui)
    if ov:                                                                 # (() = nothing drawn)
        data, (rx, ry, rw, rh) = ov; buf = ctypes.create_string_buffer(data, len(data)); x, y, w, h = mp((rx, ry, rw, rh))
        L.n3d_present_img(buf, rw, rh, 2, dh, x, y, w, h, 1, 1)
    return ok

def scr2_layout(ws, dw, dh, side=True):
    """m294: the two DS screens of a Colors two-screen scene, ws[i] px wide (340 = a squeezed screen at its art width, 256 = as it is), side by
    side (top screen left) or stacked, adjacent and centred, at ONE scale for every scene: the largest at which two 340-wide screens fill dw x dh
    (user: menus touch the sides of the screen, pixels square, the size never changes with what is on screen). -> [(x, y, w, h)] window px."""
    dw, dh = float(dw), float(dh)
    if side:
        k = min(dw / float(max(512, ws[0] + ws[1])) if os.environ.get('SR_COL_MENU_UNSQ') else dw / 680.0, dh / 192.0); tw = (ws[0] + ws[1]) * k; x0 = (dw - tw) / 2.0; y0 = (dh - 192 * k) / 2.0   # m310: menus are 256-wide screens (the plain menus' scale)
        xs = [x0, x0 + ws[0] * k, x0 + tw]
        return [(int(round(xs[i])), int(round(y0)), int(round(xs[i + 1])) - int(round(xs[i])), int(round(y0 + 192 * k)) - int(round(y0))) for i in (0, 1)]
    k = min(dw / float(max(340, max(ws)) if not os.environ.get('SR_COL_MENU_UNSQ') else max(ws)), dh / 384.0); y0 = (dh - 384 * k) / 2.0; ys = [y0, y0 + 192 * k, y0 + 384 * k]   # m308: wide arena screens (684) fill a 16:9 window
    return [(int(round((dw - w * k) / 2.0)), int(round(ys[i])), int(round(w * k)), int(round(ys[i + 1])) - int(round(ys[i]))) for i, w in enumerate(ws)]

def art_latest():
    """m294: ring index of the art frame texture the last hires_art(gpu_only) made (-1 none)."""
    try:
        L = _artlib(); a = ctypes.c_int(0); b = ctypes.c_int(0); return int(L.n3d_art_size(ctypes.byref(a), ctypes.byref(b)))
    except Exception: return -1
def has_hia_k():
    try: L = lib(); return hasattr(L, 'n3d_present_hia_k') and (L.n3d_caps() & 16) != 0
    except Exception: return False

def overlay(ui, rects=None):
    """The overlay's drawn part: (RGBA bytes, (x, y, w, h)) or None (m134: taken on the window thread, drawn on the compose thread).
    rects (m136): the rectangles drawn this frame when known ([] = nothing): no scan of the whole (up to 2732x1536) surface."""
    import pygame
    if rects is not None:
        rects = [r for r in rects if r.w > 0 and r.h > 0]
        if not rects: return None
        r = rects[0].unionall(rects[1:]).clip(ui.get_rect())
        if r.w <= 0 or r.h <= 0: return None
        return pygame.image.tobytes(ui.subsurface(r), 'RGBA'), (r.x, r.y, r.w, r.h)
    r = ui.get_bounding_rect()
    if r.w <= 0 or r.h <= 0: return None
    return pygame.image.tobytes(ui.subsurface(r), 'RGBA'), (r.x, r.y, r.w, r.h)

def status():
    try: return lib().n3d_present_status().decode('utf-8', 'replace')
    except Exception as e: return 'status unavailable: %s' % e


# ---- m292: Colors art geometry ---------------------------------------------------------------------------------------------------
def has_artgeo():
    try: L = lib(); return hasattr(L, 'n3d_render_art') and (L.n3d_caps() & 8) != 0
    except Exception: return False
def _artlib():
    L = lib()
    if not getattr(L, '_artset', False):
        L.n3d_render_art.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_int, ctypes.c_float, ctypes.c_float, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        L.n3d_hires_art.argtypes = [ctypes.c_void_p] * 3 + [ctypes.c_int] * 6 + [ctypes.c_void_p]
        L.n3d_present_hia.argtypes = [ctypes.c_int] * 6
        if hasattr(L, 'n3d_present_hia_k'): L.n3d_present_hia_k.argtypes = [ctypes.c_int] * 7
        L._artset = True
    return L
def render_art(blk, ox, r0, xk, ax0, AW, AH, scale, flags=0):
    """The list last uploaded by render() (same VRAM) drawn again into the art targets: X * xk - ax0 (art columns), rows r0 as given."""
    L = _artlib(); t0_ = time.perf_counter()
    v = blk['vram']; up = 1 if (_LAST[0] is not v or _LAST[1] != blk['vgen']) else 0
    _LAST[0], _LAST[1] = v, blk['vgen']
    vb = np.ascontiguousarray(v); pb = blk['polys']
    st = ctypes.create_string_buffer(blk['state'], STATE_SZ); pp = ctypes.create_string_buffer(pb, max(1, len(pb)))
    r = L.n3d_render_art(st, vb.ctypes.data, pp, blk['n'], float(ox), float(r0), flags | up, float(xk), float(ax0), int(AW), int(AH), int(scale))
    LASTR[0] = None; T[0] += time.perf_counter() - t0_
    if r < 0: raise RuntimeError('native3d render_art error %d' % r)
def hires_art(fin, und, mask, use_lut, AW, AH, scale, gpu_only=True):
    L = _artlib(); t0_ = time.perf_counter()
    f = np.ascontiguousarray(fin, np.uint8); u, uf = _und(L, und); m = np.ascontiguousarray(mask, np.uint8)
    out = None if gpu_only else np.empty((AH * scale, AW * scale, 4), np.uint8)
    r = L.n3d_hires_art(f.ctypes.data, u.ctypes.data, m.ctypes.data, 0, 0, (1 if use_lut else 0) | uf, int(AW), int(AH), int(scale), None if out is None else out.ctypes.data)
    T[0] += time.perf_counter() - t0_
    if r < 0: raise RuntimeError('native3d hires_art error %d' % r)
    return out
