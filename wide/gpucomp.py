"""gpucomp.py - GPU version of wideplay.paint_layers (Addendum 56).

The per-pixel DS priority mixing (backdrop BG1, terrain BG2/BG3, 3D BG0 with 5-bit alpha, sprites by priority) and the
master-brightness fade run in a fragment shader in an offscreen OpenGL context; the finished frame is read back, so everything
after it (HUD, menus, checks, screenshots, the window) is unchanged. Pixel-identical to the CPU path (checked by gpu_selftest).
"""
import numpy as np
BLEND_REF = [(16, 0)]

_VS = """
#version 330
in vec2 p; void main() { gl_Position = vec4(p, 0.0, 1.0); }
"""
_FS = """
#version 330
uniform sampler2D bd;               // backdrop RGB (opaque)
uniform sampler2D l7;               // BG2 terrain RGBA (A = mask)
uniform sampler2D l8;               // BG3 terrain RGBA (A = mask)
uniform usampler2D d3;              // 3D: r, g, b, alpha (low 5 bits)
uniform usampler2D ob;              // sprites: objv as uploaded: r, g, b, top byte (bits 0-1 priority, bit 5 semi-transparent, bit 7 present)
uniform ivec4 prio;                 // priorities of bg0 (3D), bg1, bg2, bg3
uniform ivec2 fade;                 // master brightness: mode (0 none, 1 up, 2 down), factor 0..16
uniform ivec2 blend;                // EVA, EVB for semi-transparent sprites (flag bit 6)
uniform int H;
uniform int umode;                  // Addendum 139: 1 = the same mix without 3D, A = 1 where an opaque 3D pixel would show (native 3D)
out vec4 o;
void main() {
    ivec2 q = ivec2(gl_FragCoord.xy);   // m165: GL row r = picture row r, so the readback is top-down (no flip copy)
    ivec3 c = ivec3(0);
    ivec3 cb = ivec3(texelFetch(bd, q, 0).rgb * 255.0 + 0.5);
    vec4 t7 = texelFetch(l7, q, 0), t8 = texelFetch(l8, q, 0);
    uvec4 v3 = texelFetch(d3, q, 0), vo = texelFetch(ob, q, 0);
    int a3 = int(v3.a & 31u); bool hasO = (vo.a & 128u) != 0u; int po = int(vo.a & 3u);
    bool cov = false; bool tt = false;   // m250: tt = terrain (BG2 / BG3) is the top of the mix without 3D (Colors full-resolution terrain art)
    for (int p = 3; p >= 0; p--) {
        if (prio.w == p && t8.a > 0.5) { c = ivec3(t8.rgb * 255.0 + 0.5); cov = false; tt = true; }
        if (prio.z == p && t7.a > 0.5) { c = ivec3(t7.rgb * 255.0 + 0.5); cov = false; tt = true; }
        if (prio.y == p) { c = cb; cov = false; tt = false; }
        if (prio.x == p) { if (umode == 0) { if (a3 > 0) c = (a3 * ivec3(v3.rgb) + (31 - a3) * c) / 31; } else cov = true; }
        if (hasO && po == p) { c = ((vo.a & 32u) != 0u) ? min(ivec3(255), (blend.x * ivec3(vo.rgb) + blend.y * c) / 16) : ivec3(vo.rgb); cov = false; tt = false; }
    }
    if (fade.x == 1) c = c + ((255 - c) * fade.y) / 16; else if (fade.x == 2) c = c - (c * fade.y) / 16;
    o = vec4(vec3(c) / 255.0, ((cov ? 128.0 : 0.0) + (tt ? 64.0 : 0.0)) / 255.0);   // alpha: bit 7 = an opaque 3D pixel would show (Addendum 139), bit 6 = terrain on top
}
"""

_T = np.arange(256, dtype=np.uint32)
_OBLUT = ((_T & 3) | (((_T >> 5) & 1) << 6) | ((_T >> 7) << 7)).astype(np.uint8)   # objv top byte -> shader byte (priority, semi-transparent, present)
def _setu(prog, name, v):
    """m165: set a uniform the compiler kept (H is unused since the picture is drawn top-down)."""
    try: prog[name].value = v
    except KeyError: pass
def _obraw(objv):
    """m165: objv uploaded as it is (4 bytes per pixel); the shader reads the flag bits from its top byte."""
    return np.ascontiguousarray(objv, dtype=np.uint32).view(np.uint8)
def _read3(fbo, W, H):
    """m165: the painted picture, top-down, straight into a new array (no flip copy)."""
    out = np.empty((H, W, 3), np.uint8); fbo.read_into(out, components=3, alignment=1); return out
def _obpack(objv):
    """Addendum 115: same packing as before (o & 0xFFFFFF | LUT[o >> 24] << 24), on the top byte only (one copy + one byte lookup)."""
    o = np.array(objv, dtype=np.uint32, order='C', copy=True); b = o.reshape(o.shape[0], -1).view(np.uint8)[:, 3::4]
    np.take(_OBLUT, b, out=b); return o

class GPUPaint:
    def __init__(self, W, H, ctx=None):
        import moderngl
        import sys
        if ctx is not None: self.ctx = ctx                    # m292: a second canvas size in the same context (Colors art view)
        else:
          try: self.ctx = moderngl.create_standalone_context()
          except Exception:
            if sys.platform == 'win32': raise                 # Windows: WGL only (keep its error message)
            self.ctx = moderngl.create_standalone_context(backend='egl')   # Linux without X: EGL
        self.W, self.H = W, H; ctx = self.ctx
        self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        self.vbo = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], 'f4').tobytes())
        self.vao = ctx.vertex_array(self.prog, [(self.vbo, '2f', 'p')])
        mk = lambda comps, dt: ctx.texture((W, H), comps, dtype=dt)
        self.t = {'bd': mk(3, 'f1'), 'l7': mk(4, 'f1'), 'l8': mk(4, 'f1'), 'd3': mk(4, 'u1'), 'ob': mk(4, 'u1')}
        for k, tx in self.t.items(): tx.filter = (moderngl.NEAREST, moderngl.NEAREST)
        for u, k in enumerate(('bd', 'l7', 'l8', 'd3', 'ob')): self.prog[k].value = u
        _setu(self.prog, 'H', H)
        self.fbo = ctx.simple_framebuffer((W, H), components=4)   # Addendum 139: A carries the 'opaque 3D would show' flag (umode 1)
        self.renderer = ctx.info.get('GL_RENDERER', '?')

    def paint(self, prio, bd, l7, m7, l8, m8, d3v, objv, fade=(0, 0)):
        """Same inputs as paint_layers (bd opaque RGB, l7/l8 RGB + mask, packed d3v/objv) -> (H, W, 3) uint8."""
        W, H = self.W, self.H
        rgba = lambda rgb, m: np.ascontiguousarray(np.concatenate([rgb, (m.astype(np.uint8) * 255)[..., None]], 2))
        self.t['bd'].write(np.ascontiguousarray(bd)); self.t['l7'].write(rgba(l7, m7)); self.t['l8'].write(rgba(l8, m8))
        self.t['d3'].write(np.ascontiguousarray(d3v, dtype=np.uint32).view(np.uint8))
        self.t['ob'].write(_obraw(objv))
        for u, k in enumerate(('bd', 'l7', 'l8', 'd3', 'ob')): self.t[k].use(u)
        self.prog['prio'].value = (prio['bg0'], prio['bg1'], prio['bg2'], prio['bg3']); self.prog['fade'].value = tuple(int(x) for x in fade); self.prog['blend'].value = BLEND_REF[0]
        self.prog['umode'].value = 0; self._lastp = (self.prog, self.vao)
        self.fbo.use(); self.vao.render(mode=self.ctx.TRIANGLE_STRIP)
        return _read3(self.fbo, W, H)


# ---- Step 2 (Addendum 57): backdrop sampling + water tint in the shader as well -------------------------------------------
_FS2 = _FS.replace("uniform sampler2D bd;               // backdrop RGB (opaque)", """uniform sampler2D bg;               // whole backdrop picture (bw x bh), uploaded once per stage
uniform isampler2D rows;            // per view row: ry (picture row), x0 (column offset), tint (5-bit kr | kg<<5 | kb<<10), unused
uniform int rc; uniform float sc; uniform int bw; uniform int mirror;""").replace(
"    ivec3 cb = ivec3(texelFetch(bd, q, 0).rgb * 255.0 + 0.5);\n    vec4 t7 = texelFetch(l7, q, 0), t8 = texelFetch(l8, q, 0);",
"""    ivec4 rw = texelFetch(rows, ivec2(q.y, 0), 0);
    int xs = rw.y + int(floor(float(q.x - rc) / sc));
    if (mirror == 1) { xs = ((xs % 512) + 512) % 512; if (xs >= 256) xs = 511 - xs; } else xs = ((xs % bw) + bw) % bw;
    ivec3 cb = ivec3(texelFetch(bg, ivec2(xs, rw.x), 0).rgb * 255.0 + 0.5);
    vec4 t7 = texelFetch(l7, q, 0), t8 = texelFetch(l8, q, 0);
    ivec3 k = ivec3(rw.z & 31, (rw.z >> 5) & 31, (rw.z >> 10) & 31);
    if (rw.z != 0) {                                                       // subtractive 5-bit tint, then the DS 5->8 bit expansion (_EXP5)
        ivec3 a = max(ivec3(0), (cb >> 3) - k); cb = (a << 3) | (a >> 2);
        ivec3 b7 = max(ivec3(0), (ivec3(t7.rgb * 255.0 + 0.5) >> 3) - k); t7.rgb = vec3((b7 << 3) | (b7 >> 2)) / 255.0;
        ivec3 b8 = max(ivec3(0), (ivec3(t8.rgb * 255.0 + 0.5) >> 3) - k); t8.rgb = vec3((b8 << 3) | (b8 >> 2)) / 255.0;
    }""")

def _init2(self):
    import moderngl
    ctx = self.ctx; W, H = self.W, self.H
    self.prog2 = ctx.program(vertex_shader=_VS, fragment_shader=_FS2)
    self.vao2 = ctx.vertex_array(self.prog2, [(self.vbo, '2f', 'p')])
    self.rowt = ctx.texture((H, 1), 4, dtype='i4'); self.rowt.filter = (moderngl.NEAREST, moderngl.NEAREST)
    for u, k in enumerate(('bg', 'l7', 'l8', 'd3', 'ob', 'rows')): self.prog2[k].value = u
    _setu(self.prog2, 'H', H); self.bgkey = None; self.bgt = None

def _bgw(self, bg, bw, bh):
    """m258: the backdrop picture changes every few frames with palette cycling: same size -> write into the texture (no new texture per change)."""
    import moderngl
    b_ = np.ascontiguousarray(bg)
    if b_.ndim == 3 and b_.shape[2] != 3: b_ = np.ascontiguousarray(b_[..., :3])
    if self.bgt is not None and self.bgt.size == (bw, bh) and getattr(self, '_bgdt', None) == b_.dtype: self.bgt.write(b_.tobytes())
    else:
        if self.bgt is not None:
            try: self.bgt.release()
            except Exception: pass
        self.bgt = self.ctx.texture((bw, bh), 3, b_.tobytes()); self.bgt.filter = (moderngl.NEAREST, moderngl.NEAREST); self._bgdt = b_.dtype
    self.bgkey = bg

def paint_view(self, prio, bg, ry, x0, tint, rc, sc, l7, m7, l8, m8, d3v, objv, mirror=None):
    """Like paint(), but the backdrop is sampled (and the water tint applied to backdrop and terrain) on the GPU.
    bg: (bh, bw, 3) picture; ry, x0: per-row picture row and column offset; tint: per-row (kr, kg, kb) 5-bit or 0."""
    import moderngl
    if not hasattr(self, 'prog2'): _init2(self)
    W, H = self.W, self.H; bh, bw = bg.shape[:2]
    if self.bgkey is not bg:
        _bgw(self, bg, bw, bh)
    t = np.zeros((H, 4), np.int32); t[:, 0] = ry; t[:, 1] = x0; t[:, 2] = tint[:, 0] | (tint[:, 1] << 5) | (tint[:, 2] << 10)
    self.rowt.write(t.tobytes())
    rgba = lambda rgb, m: np.ascontiguousarray(np.concatenate([rgb, (m.astype(np.uint8) * 255)[..., None]], 2))
    self.t['l7'].write(rgba(l7, m7)); self.t['l8'].write(rgba(l8, m8))
    self.t['d3'].write(np.ascontiguousarray(d3v, dtype=np.uint32).view(np.uint8))
    self.t['ob'].write(_obraw(objv))
    self.bgt.use(0); self.t['l7'].use(1); self.t['l8'].use(2); self.t['d3'].use(3); self.t['ob'].use(4); self.rowt.use(5)
    p = self.prog2; p['prio'].value = (prio['bg0'], prio['bg1'], prio['bg2'], prio['bg3']); p['fade'].value = (0, 0); p['blend'].value = BLEND_REF[0]
    p['rc'].value = int(rc); p['sc'].value = float(sc); p['bw'].value = int(bw); p['mirror'].value = int(bw <= 256 if mirror is None else mirror)
    p['umode'].value = 0; self._lastp = (p, self.vao2)
    self.fbo.use(); self.vao2.render(mode=self.ctx.TRIANGLE_STRIP)
    return _read3(self.fbo, W, H)
GPUPaint.paint_view = paint_view


# ---- Step 3 (Addendum 64): terrain (BG2/BG3) built on the GPU from the stage's 64x64 cell atlas and cell maps ------------------
_FS3 = _FS2.replace("uniform int rc; uniform float sc; uniform int bw; uniform int mirror;", """uniform int rc; uniform float sc; uniform int bw; uniform int mirror;
uniform sampler2D atlas;            // all 64x64 cells, 32 per row; A = cell mask
uniform isampler2D map7; uniform isampler2D map8;   // cell id per 64x64 block of the level
uniform ivec2 vxy; uniform int ncells; uniform int xk;   // xk: world px per 256 screen px (256; Colors 340, Addendum 92)
uniform usampler2D aidx; uniform sampler2D upal;   // Addendum 120: palette index per atlas texel; live (underwater) palette, 256 x 1
vec4 terr(isampler2D mp, ivec2 q, int alt) {
    ivec2 w = vxy + ivec2((q.x * xk) >> 8, q.y); ivec2 ms = textureSize(mp, 0); int id = 0;
    if (w.x >= 0 && w.y >= 0) { ivec2 c = w / 64; if (c.x < ms.x && c.y < ms.y) id = texelFetch(mp, c, 0).r; }
    if (id < 0 || id >= ncells) id = 0;                               // as StageAssets.layer: out of the map / unknown id -> cell 0
    ivec2 a = ivec2((id % 32) * 64, (id / 32) * 64) + ivec2(((w.x % 64) + 64) % 64, ((w.y % 64) + 64) % 64);
    vec4 c = texelFetch(atlas, a, 0);
    if (alt >= 1 && c.a > 0.0) c.rgb = texelFetch(upal, ivec2(int(texelFetch(aidx, a, 0).r), alt - 1), 0).rgb;   // rows under water: live palette (Addendum 128: row 1 or 2 of upal)
    return c;
}""").replace("    vec4 t7 = texelFetch(l7, q, 0), t8 = texelFetch(l8, q, 0);", "    vec4 t7 = terr(map7, q, rw.w), t8 = terr(map8, q, rw.w);")
assert _FS3 != _FS2 and 'terr(map7, q, rw.w)' in _FS3

def _init3(self):
    import moderngl
    self.prog3 = self.ctx.program(vertex_shader=_VS, fragment_shader=_FS3)
    self.vao3 = self.ctx.vertex_array(self.prog3, [(self.vbo, '2f', 'p')])
    for u, k in enumerate(('bg', 'd3', 'ob', 'rows', 'atlas', 'map7', 'map8', 'aidx', 'upal')): self.prog3[k].value = u
    self.upal = self.ctx.texture((256, 2), 3); self.upal.filter = (moderngl.NEAREST, moderngl.NEAREST)
    _setu(self.prog3, 'H', self.H); self.terkey = None

def set_terrain(self, key, cell_rgb, cell_mask, L7, L8, cell_idx=None):
    """Upload a stage's terrain once (key = the StageAssets object). cell_idx: palette index per texel (live-palette rows)."""
    import moderngl
    if not hasattr(self, 'prog3'): _init3(self)
    if self.terkey is key: return
    N = len(cell_rgb); rows = (N + 31) // 32
    at = np.zeros((rows * 64, 32 * 64, 4), np.uint8)
    for i in range(N):
        y, x = (i // 32) * 64, (i % 32) * 64; at[y:y + 64, x:x + 64, :3] = cell_rgb[i]; at[y:y + 64, x:x + 64, 3] = cell_mask[i] * 255
    self.atlas = self.ctx.texture((32 * 64, rows * 64), 4, at.tobytes()); self.atlas.filter = (moderngl.NEAREST, moderngl.NEAREST)
    ai = np.zeros((rows * 64, 32 * 64), np.uint8)
    if cell_idx is not None:
        for i in range(N): y, x = (i // 32) * 64, (i % 32) * 64; ai[y:y + 64, x:x + 64] = cell_idx[i]
    self.aidx = self.ctx.texture((32 * 64, rows * 64), 1, ai.tobytes(), dtype='u1'); self.aidx.filter = (moderngl.NEAREST, moderngl.NEAREST)
    mk = lambda L: self.ctx.texture((L.shape[1], L.shape[0]), 1, np.ascontiguousarray(L, np.int32).tobytes(), dtype='i4')
    self.m7, self.m8 = mk(L7), mk(L8)
    for t in (self.m7, self.m8): t.filter = (moderngl.NEAREST, moderngl.NEAREST)
    self.ncells = N; self.terkey = key

def paint_view3(self, prio, bg, ry, x0, tint, rc, sc, vx, vy, d3v, objv, mirror=None, xk=256, alt_rows=None, alt_pal=None, under_only=False):
    """paint_view with the terrain sampled from the uploaded cell atlas at world position (vx, vy) + pixel."""
    import moderngl
    if not hasattr(self, 'prog2'): _init2(self)
    W, H = self.W, self.H; bh, bw = bg.shape[:2]
    if self.bgkey is not bg:
        _bgw(self, bg, bw, bh)
    t = np.zeros((H, 4), np.int32); t[:, 0] = ry; t[:, 1] = x0; t[:, 2] = tint[:, 0] | (tint[:, 1] << 5) | (tint[:, 2] << 10)
    if alt_rows is not None and alt_pal is not None:
        t[:, 3] = alt_rows.astype(np.int32); ap_ = np.zeros((2, 256, 3), np.uint8); pl_ = alt_pal if isinstance(alt_pal, (list, tuple)) else [alt_pal]   # Addendum 128: 1 or 2 live palettes
        for k_, pp_ in enumerate(pl_[:2]): ap_[k_, :min(256, len(pp_))] = np.asarray(pp_, np.uint8)[:256]
        self.upal.write(ap_.tobytes())
    self.rowt.write(t.tobytes())
    self.t['d3'].write(np.ascontiguousarray(d3v, dtype=np.uint32).view(np.uint8))
    self.t['ob'].write(_obraw(objv))
    self.bgt.use(0); self.t['d3'].use(1); self.t['ob'].use(2); self.rowt.use(3); self.atlas.use(4); self.m7.use(5); self.m8.use(6); self.aidx.use(7); self.upal.use(8)
    p = self.prog3; p['prio'].value = (prio['bg0'], prio['bg1'], prio['bg2'], prio['bg3']); p['fade'].value = (0, 0); p['blend'].value = BLEND_REF[0]
    p['rc'].value = int(rc); p['sc'].value = float(sc); p['bw'].value = int(bw); p['mirror'].value = int(bw <= 256 if mirror is None else mirror)
    p['vxy'].value = (int(vx), int(vy)); p['ncells'].value = int(self.ncells); p['xk'].value = int(xk)
    self._lastp = (p, self.vao3)
    if under_only:                                                        # m293: one draw + one readback: the mix without 3D (RGBA, alpha = 3D shows here)
        p['umode'].value = 1; self.fbo.use(); self.vao3.render(mode=self.ctx.TRIANGLE_STRIP); p['umode'].value = 0
        a = np.empty((self.H, self.W, 4), np.uint8); self.fbo.read_into(a, components=4, alignment=1); return a
    p['umode'].value = 0
    self.fbo.use(); self.vao3.render(mode=self.ctx.TRIANGLE_STRIP)
    return _read3(self.fbo, W, H)
GPUPaint.set_terrain = set_terrain; GPUPaint.paint_view3 = paint_view3

def under(self):
    """Addendum 139: after a paint*, the same layer mix without 3D (m165: H x W x 4 RGBA, alpha = the flag below) and the mask of pixels where an opaque 3D pixel would show
    (H, W) bool, from the textures already uploaded: one more draw and readback instead of two full paints."""
    p, vao = self._lastp; p['umode'].value = 1
    self.fbo.use(); vao.render(mode=self.ctx.TRIANGLE_STRIP); p['umode'].value = 0
    a = np.empty((self.H, self.W, 4), np.uint8); self.fbo.read_into(a, components=4, alignment=1)   # m165: top-down RGBA, no flip / channel copy
    return a, a[..., 3] > 127
GPUPaint.under = under


# ---- m250: Colors terrain at its own art resolution ----------------------------------------------------------------------------
# Colors' BG2 / BG3 are affine with pa = 340 / 256: the DS shows 256 screen columns of a 340-column-wide piece of terrain art (one art
# column in four never reaches the screen). This pass draws only the terrain layers (same cells, same priorities, same underwater
# palettes and water tint) at one art column per pixel; the full-resolution compositor (native3d n3d_hires, mask bit 3) samples it
# at each output column wherever the 1x frame has terrain on top.
_FS3A = _FS3[:_FS3.index('out vec4 o;')] + """out vec4 o;
void main() {
    ivec2 q = ivec2(gl_FragCoord.xy);
    ivec4 rw = texelFetch(rows, ivec2(q.y, 0), 0);
    vec4 t7 = terr(map7, q, rw.w), t8 = terr(map8, q, rw.w);
    ivec3 k = ivec3(rw.z & 31, (rw.z >> 5) & 31, (rw.z >> 10) & 31);
    if (rw.z != 0) {
        ivec3 b7 = max(ivec3(0), (ivec3(t7.rgb * 255.0 + 0.5) >> 3) - k); t7.rgb = vec3((b7 << 3) | (b7 >> 2)) / 255.0;
        ivec3 b8 = max(ivec3(0), (ivec3(t8.rgb * 255.0 + 0.5) >> 3) - k); t8.rgb = vec3((b8 << 3) | (b8 >> 2)) / 255.0;
    }
    vec4 c = vec4(0.0);
    for (int p = 3; p >= 0; p--) {
        if (prio.w == p && t8.a > 0.5) c = vec4(t8.rgb, 1.0);
        if (prio.z == p && t7.a > 0.5) c = vec4(t7.rgb, 1.0);
    }
    o = c;
}
"""
def art_view(self, prio, vx, vy, Wa):
    """m250: after paint_view3 (same frame, textures already uploaded): BG2 / BG3 only, one art column per pixel from world (vx, vy),
    Wa x H, RGBA top-down (A = 255 where terrain is opaque)."""
    import moderngl
    if not hasattr(self, 'prog3a') or self._artW != Wa:
        if not hasattr(self, 'prog3a'):
            self.prog3a = self.ctx.program(vertex_shader=_VS, fragment_shader=_FS3A); self.vao3a = self.ctx.vertex_array(self.prog3a, [(self.vbo, '2f', 'p')])
            for u, k in enumerate(('bg', 'd3', 'ob', 'rows', 'atlas', 'map7', 'map8', 'aidx', 'upal')): _setu(self.prog3a, k, u)
        self.fboA = self.ctx.simple_framebuffer((Wa, self.H), components=4); self._artW = Wa
    p = self.prog3a; _setu(p, 'prio', (prio['bg0'], prio['bg1'], prio['bg2'], prio['bg3'])); _setu(p, 'vxy', (int(vx), int(vy))); _setu(p, 'ncells', int(self.ncells)); _setu(p, 'xk', 256)
    self.rowt.use(3); self.atlas.use(4); self.m7.use(5); self.m8.use(6); self.aidx.use(7); self.upal.use(8)
    self.fboA.use(); self.vao3a.render(mode=self.ctx.TRIANGLE_STRIP)
    a = np.empty((self.H, Wa, 4), np.uint8); self.fboA.read_into(a, components=4, alignment=1); self.fbo.use(); return a
GPUPaint.art_view = art_view
