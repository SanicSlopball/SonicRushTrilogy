#!/usr/bin/env python3
"""
Sonic Rush widescreen stage viewer -- prototype 0.1
Part of the Sonic Rush widescreen port plan (Phase 1 / early Phase 5 experiment).

Reads a user-supplied ROM (nothing is distributed), decodes the stage tilemaps and
renders them to a logical canvas whose WIDTH is a parameter. Width 256 reproduces the
original horizontal view; 683 is the plan's 16:9 default (option B).

Interactive:  python sr_widescreen_viewer.py ROM.nds
Headless:     python sr_widescreen_viewer.py ROM.nds --png out.png --stage z11 --x 4000 --y 1200
              python sr_widescreen_viewer.py ROM.nds --compare out.png --stage z11 --x 4000 --y 1200
              python sr_widescreen_viewer.py ROM.nds --sheet sheet.png      (all 26 stages, overview)
              python sr_widescreen_viewer.py ROM.nds --report               (edge-exposure report)
"""
import sys, os, struct, hashlib, argparse
import numpy as np

EXPECTED_SHA1 = "bc617530bb9b6e4179f2e54d7816c38676812dde"
CELL = 64                      # pixels per map cell (decoded from data; see notes)
CANVAS_H = 384                 # two DS screens stacked
WIDTHS = [256, 640, 683, 768]  # presets: original, 16:9 crop, 16:9 full-height, extra

# ---------------------------------------------------------------- NDS container
class Rom:
    def __init__(self, path):
        self.d = open(path, 'rb').read()
        self.sha1 = hashlib.sha1(self.d).hexdigest()
        d = self.d
        self.fnt_off, self.fnt_size, self.fat_off, self.fat_size = struct.unpack_from('<4I', d, 0x40)
        self.files = self._walk()
    def _fat(self, i):
        return struct.unpack_from('<II', self.d, self.fat_off + 8 * i)
    def _walk(self):
        d, base, files = self.d, self.fnt_off, {}
        def walk(dirid, path):
            mo, first, _ = struct.unpack_from('<IHH', d, base + 8 * (dirid & 0xFFF))
            p, fid = base + mo, first
            while True:
                t = d[p]; p += 1
                if t == 0: break
                n = t & 0x7F; name = d[p:p + n].decode('latin1'); p += n
                if t & 0x80:
                    sub = struct.unpack_from('<H', d, p)[0]; p += 2
                    walk(sub, path + name + '/')
                else:
                    files[path + name] = fid; fid += 1
        walk(0xF000, '')
        return files
    def read(self, path):
        s, e = self._fat(self.files[path]); return self.d[s:e]

def lz10(b):
    if b[:1] != b'\x10': return b
    n = b[1] | b[2] << 8 | b[3] << 16; o = bytearray(); p = 4
    while len(o) < n:
        f = b[p]; p += 1
        for i in range(8):
            if len(o) >= n: break
            if f & (0x80 >> i):
                a, c = b[p], b[p + 1]; p += 2
                ln = (a >> 4) + 3; disp = ((a & 15) << 8 | c) + 1
                for _ in range(ln): o.append(o[-disp])
            else:
                o.append(b[p]); p += 1
    return bytes(o[:n])

def narc(b):
    assert b[:4] == b'NARC'
    p = 16; assert b[p:p + 4] == b'BTAF'
    sz, cnt = struct.unpack_from('<II', b, p + 4)
    ents = [struct.unpack_from('<II', b, p + 12 + 8 * i) for i in range(cnt)]; p += sz
    assert b[p:p + 4] == b'BTNF'; p += struct.unpack_from('<I', b, p + 4)[0]
    assert b[p:p + 4] == b'GMIF'; base = p + 8
    return [b[base + s:base + e] for s, e in ents]

# ---------------------------------------------------------------- stage decoding
def bgr555(p):
    p = p.astype(np.uint32)
    r = (p & 31) * 255 // 31; g = ((p >> 5) & 31) * 255 // 31; b = ((p >> 10) & 31) * 255 // 31
    return np.stack([r, g, b], -1).astype(np.uint8)


def bcomp(b):
    """DS BIOS compression header: 0x10 = LZ10, 0x00 = stored."""
    if b[0] == 0x10: return lz10(b)
    if b[0] == 0x00:
        n = b[1] | b[2] << 8 | b[3] << 16; return b[4:4 + n]
    raise ValueError(hex(b[0]))

def load_narc_any(raw):
    return narc(raw if raw[:4] == b'NARC' else lz10(raw))

def decode_bbg(b, want_idx=False):
    """BBG: 0x20 header (size, offsets of tiles/map/palette blocks, w,h in tiles),
    then 4bpp tiles, u16 tilemap (bits0-9 tile, 10/11 flip, 12-15 palette bank), BGR555 palette."""
    size, oa, ob, oc = struct.unpack_from('<4I', b, 4)
    w, h = struct.unpack_from('<2H', b, 0x18)
    if h == 0:                                                   # Sonic Rush Adventure / Colors layout: height u16 at 0x16, width u16 at 0x18
        w, h = struct.unpack_from('<H', b, 0x16)[0], struct.unpack_from('<H', b, 0x18)[0]   # Addendum 80: width at 0x16, height at 0x18 (Coral Cave: 256x512, was decoded as 512x256)
    t = np.frombuffer(bcomp(b[oa:ob]), np.uint8)
    n = len(t) // 32
    px = np.empty((n, 64), np.uint8); tt = t[:n * 32].reshape(n, 32)
    px[:, 0::2] = tt & 15; px[:, 1::2] = tt >> 4; px = px.reshape(n, 8, 8)
    m = np.frombuffer(bcomp(b[ob:oc]), '<u2')[:w * h].reshape(h, w).astype(np.int32)
    pal = bgr555(np.frombuffer(bcomp(b[oc:size]), '<u2'))
    ti = m & 0x3FF; ok = ti < n
    tiles = px[np.where(ok, ti, 0)]                              # (h,w,8,8)
    hf = ((m >> 10) & 1).astype(bool); vf = ((m >> 11) & 1).astype(bool)
    tiles = np.where(hf[..., None, None], tiles[..., ::-1], tiles)
    tiles = np.where(vf[..., None, None], tiles[..., ::-1, :], tiles)
    idx = np.minimum(tiles.astype(np.int32) + ((m >> 12) & 15)[..., None, None] * 16, len(pal) - 1)
    img = pal[idx]                                               # (h,w,8,8,3)
    img[~ok] = 0
    out = img.transpose(0, 2, 1, 3, 4).reshape(h * 8, w * 8, 3)
    if want_idx:                                                 # m258: palette index per pixel (live palette cycling); 0xFFFF = none
        ix = np.where(ok[..., None, None], idx, 0xFFFF).astype(np.uint16)
        return out, ix.transpose(0, 2, 1, 3).reshape(h * 8, w * 8)
    return out

def parse_eve(d):
    """zXY_eve sub-file 0/1/2 (LZ10): u16 grid width, u16 grid height (256px cells), then width*height u32 offsets;
    each offset -> u16 count + count * u32 object (low16: x byte, y byte inside cell, in px; high16: object type)."""
    gw, gh = struct.unpack_from('<HH', d, 0); offs = struct.unpack_from(f'<{gw * gh}I', d, 4); out = []
    for i, o in enumerate(offs):
        for k in range(struct.unpack_from('<H', d, o)[0]):
            v = struct.unpack_from('<I', d, o + 2 + 4 * k)[0]
            out.append((v >> 16, (i % gw) * 256 + (v & 0xFF), (i // gw) * 256 + ((v >> 8) & 0xFF)))
    return out

_RING = None
def ring_sprite(rom):
    global _RING
    if _RING is None:
        try:
            import bac
            d = bac.parse(rom.read('act/ac_itm_ring.bac')); r = bac.decode_frame(d, bac.frame_list(d)[0]); _RING = r
        except Exception: _RING = False
    return _RING

def draw_objects(arr, st, x, y, w, h, variant=0, rom=None, labels=True):
    """Overlay eve objects. Type 15 is drawn as a ring (GUESS: most common type, lies on terrain); others as labelled markers."""
    from PIL import Image, ImageDraw
    im = Image.fromarray(arr); dr = ImageDraw.Draw(im); ring = ring_sprite(rom) if rom else None
    for t, px, py in st.objects[variant]:
        sx, sy = px - x, py - y
        if not (-32 <= sx < w + 32 and -32 <= sy < h + 32): continue
        if t == 15 and ring:
            spr, hot = ring; im.paste(Image.fromarray(spr), (sx - hot[0], sy - hot[1]), Image.fromarray(spr[..., 3]))
        else:
            dr.ellipse([sx - 3, sy - 3, sx + 3, sy + 3], outline=(255, 0, 255))
            if labels: dr.text((sx + 5, sy - 5), str(t), fill=(255, 255, 255))
    return np.asarray(im)

def stage_parts(rom, name):
    """(cells, tiles, palette, {7: layer, 8: layer}) raw bytes for a stage, in any of the three Dimps DS games.
    Sonic Rush: one zXY_map.narc with 9 subfiles (1 cells, 3 tiles, 6 palette, 7/8 layers).
    Sonic Rush Adventure / Sonic Colors: zXY_raw.narc (1 cells, 2 tiles) + zXY_map.narc (1 palette, 2/3 layers)."""
    m = [lz10(x) if x[:1] == b'\x10' else x for x in narc(rom.read(f'narc/{name}_map.narc'))]
    if len(m) >= 9: return m[1], m[3], m[6], {7: m[7], 8: m[8]}
    rn = f'narc/{name}_raw.narc'
    if rn not in rom.files:                                   # SRA: some acts share another act's tiles (same zone, first act that has them)
        alts = sorted(f for f in rom.files if f.startswith(f'narc/{name[:2]}') and f.endswith('_raw.narc'))
        if not alts: raise KeyError(rn)
        rn = alts[0]
    r = [lz10(x) if x[:1] == b'\x10' else x for x in narc(rom.read(rn))]
    return r[1], r[2], m[1], {7: m[2], 8: m[3]}

class Stage:
    """sub-files of zXY_map.narc (all LZ10): 1=cell table (470x64 u16), 3=1024 8bpp tiles,
    6=256-colour BGR555 palette, 7/8=layer maps (u16 w, u16 h, then h*w u16 cell ids)."""
    def __init__(self, rom, name):
        self.name = name
        cells_b, tiles_b, pal_b, lay_b = stage_parts(rom, name)
        self.cells = np.frombuffer(cells_b, '<u2').reshape(-1, 8, 8)
        tiles = np.frombuffer(tiles_b, np.uint8).reshape(1024, 8, 8)
        pal = bgr555(np.frombuffer(pal_b, '<u2'))
        rgba = np.zeros((1024, 8, 8, 4), np.uint8)
        rgba[..., :3] = pal[tiles]; rgba[..., 3] = (tiles != 0) * 255
        # four flip variants: index = (vflip<<1)|hflip
        self.tv = np.stack([rgba, rgba[:, :, ::-1], rgba[:, ::-1, :], rgba[:, ::-1, ::-1]])
        self.layers = {}
        for k in (7, 8):
            w, h = struct.unpack_from('<HH', lay_b[k], 0)
            self.layers[k] = np.frombuffer(lay_b[k], '<u2', offset=4, count=w * h).reshape(h, w)
        self.cw, self.ch = self.layers[7].shape[1], self.layers[7].shape[0]
        self.objects = [[], [], []]   # eve sub-files 0-2: list of (type, world_x, world_y); 3 variants (meaning unconfirmed)
        try:
            ev = load_narc_any(rom.read(f'narc/{name}_eve.narc'))
            for vi in range(min(3, len(ev))):
                self.objects[vi] = parse_eve(lz10(ev[vi]))
        except Exception as ex:
            pass  # object layouts differ in SRA/Colors (not decoded yet)
        if False:
            print('object load failed:', ex, file=sys.stderr)
        self.bg = None; self.bg_idx = None   # parallax backdrop: sub-file 3 of zXY_eve.narc (absent in boss arenas)
        try:
            eve = load_narc_any(rom.read(f'narc/{name}_eve.narc'))
            if len(eve) > 3 and eve[3][:4] == b'BBG\0': self.bg, self.bg_idx = decode_bbg(eve[3], True)
        except Exception as ex:
            pass
        bgn = f'bg/{name}.bbg' if f'bg/{name}.bbg' in rom.files else f'bg/{name[:2]}1.bbg'   # SRA tutorial (z1t) uses its zone's act-1 backdrop
        if self.bg is None and bgn in rom.files:     # SRA / Colors keep stage backdrops as separate bg/zXY.bbg files
            try:
                b = rom.read(bgn); b = lz10(b) if b[:1] == b'\x10' else b
                if b[:4] == b'BBG\0': self.bg, self.bg_idx = decode_bbg(b, True)
            except Exception: pass
        self.px_w, self.px_h = self.cw * CELL, self.ch * CELL
        self._cache = {}
    def cell_img(self, cid):
        im = self._cache.get(cid)
        if im is None:
            ref = self.cells[cid].astype(np.int32)
            flip = ((ref >> 11) & 1) << 1 | ((ref >> 10) & 1)
            t = self.tv[flip, ref & 0x3FF]                       # (8,8,8,8,4)
            im = t.transpose(0, 2, 1, 3, 4).reshape(CELL, CELL, 4)
            self._cache[cid] = im
        return im
    PARALLAX = (0.25, 0.25)   # GUESS: real scroll ratios not yet decoded
    def backdrop(self, x, y, w, h):
        bh, bw = self.bg.shape[:2]
        bx = int(x * self.PARALLAX[0]); by = int(y * self.PARALLAX[1])
        # vertical: map the level's travel onto the backdrop's spare height, clamped
        by = max(0, min(by, max(0, bh - h))) if bh > h else 0
        ys = (np.arange(h) + by) % bh; xs = (np.arange(w) + bx) % bw   # wraps horizontally
        return self.bg[ys][:, xs]
    def render(self, x, y, w, h, layers=(8, 7), bg=(34, 36, 58), outside=(0, 0, 0), backdrop=True):
        """Render the w*h window whose top-left is level pixel (x,y). Pixels beyond the
        level bounds are painted `outside` so exposed edges are visible."""
        if backdrop and self.bg is not None: out = self.backdrop(x, y, w, h).copy()
        else: out = np.empty((h, w, 3), np.uint8); out[:] = bg
        # mark out-of-map region
        xs = np.arange(x, x + w); ys = np.arange(y, y + h)
        ox = (xs < 0) | (xs >= self.px_w); oy = (ys < 0) | (ys >= self.px_h)
        for k in layers:
            m = self.layers[k]
            for cy in range(y // CELL, (y + h - 1) // CELL + 1):
                if not 0 <= cy < self.ch: continue
                for cx in range(x // CELL, (x + w - 1) // CELL + 1):
                    if not 0 <= cx < self.cw: continue
                    cid = int(m[cy, cx])
                    if cid == 0: continue
                    im = self.cell_img(cid)
                    px, py = cx * CELL - x, cy * CELL - y
                    sx0, sy0 = max(0, -px), max(0, -py)
                    sx1, sy1 = min(CELL, w - px), min(CELL, h - py)
                    blk = im[sy0:sy1, sx0:sx1]
                    dst = out[py + sy0:py + sy1, px + sx0:px + sx1]
                    a = blk[..., 3:4] > 0
                    dst[:] = np.where(a, blk[..., :3], dst)
        mask = oy[:, None] | ox[None, :]
        out[mask] = outside
        return out

def clamp_cam(st, x, y, w, h=CANVAS_H):
    return (int(max(0, min(x, max(0, st.px_w - w)))), int(max(0, min(y, max(0, st.px_h - h)))))

def stage_names(rom):
    return sorted(n[5:-9] for n in rom.files if n.startswith('narc/z') and n.endswith('_map.narc'))

# ---------------------------------------------------------------- headless outputs
def save_png(arr, path):
    from PIL import Image; Image.fromarray(arr).save(path)

def compare_image(st, x, y, wide):
    """Same camera centre; left = original 256 view, right = widened view."""
    cx = x + 128
    orig = st.render(cx - 128, y, 256, CANVAS_H)
    wx = cx - wide // 2
    wid = st.render(wx, y, wide, CANVAS_H)
    # dim the original-256 region inside the wide view so the added area is obvious
    tint = wid.astype(np.float32); l = (128 - 128 + wide // 2 - 128); r = l + 256
    tint[:, :l] *= 0.55; tint[:, r:] *= 0.55
    wid = tint.astype(np.uint8)
    gap = np.full((CANVAS_H, 12, 3), 255, np.uint8)
    pad = np.zeros((CANVAS_H, 0, 3), np.uint8)
    return np.concatenate([orig, gap, wid], 1)

def overview_sheet(rom, path, thumb_w=360):
    from PIL import Image
    names = stage_names(rom); tiles = []
    for n in names:
        st = Stage(rom, n)
        # render the whole level at 1/8 scale by sampling cells
        small = np.zeros((st.ch, st.cw, 3), np.uint8); small[:] = (34, 36, 58)
        for k in (8, 7):
            m = st.layers[k]
            for cy in range(st.ch):
                for cx in range(st.cw):
                    cid = int(m[cy, cx])
                    if cid:
                        c = st.cell_img(cid); op = c[..., 3] > 0
                        if op.any(): small[cy, cx] = c[..., :3][op].mean(0)
        sc = min(thumb_w / st.cw, 150 / st.ch)
        im = Image.fromarray(small).resize((max(8, int(st.cw * sc)), max(8, int(st.ch * sc))), Image.NEAREST)
        tiles.append((n, im))
    cols = 2; rows = (len(tiles) + 1) // 2; rh = max(i.size[1] for _, i in tiles) + 6
    sheet = Image.new('RGB', (cols * (thumb_w + 6), rows * rh), (15, 15, 15))
    for i, (n, im) in enumerate(tiles):
        sheet.paste(im, ((i % cols) * (thumb_w + 6), (i // cols) * rh))
    sheet.save(path)

def report(rom):
    print(f"{'stage':6} {'cells':>9} {'pixels':>13}  {'extra px vs 256':>15}  note")
    for n in stage_names(rom):
        st = Stage(rom, n)
        note = ''
        if st.px_w < 683: note = 'level narrower than 683px canvas -> boss/small arena: widen camera lock or pad'
        print(f"{n:6} {st.cw:4}x{st.ch:<4} {st.px_w:6}x{st.px_h:<6} {683-256:15}  {note}")

# ---------------------------------------------------------------- interactive viewer
def interactive(rom, start):
    import pygame
    pygame.init()
    names = stage_names(rom); si = names.index(start) if start in names else 0
    wi = 2; st = Stage(rom, names[si]); x = y = 0
    scale = 2
    def mk():
        return pygame.display.set_mode((WIDTHS[wi] * scale, CANVAS_H * scale), pygame.RESIZABLE)
    screen = mk(); clock = pygame.time.Clock(); font = pygame.font.SysFont(None, 22)
    show_orig = True; show_bg = True; show_obj = False; ov = 0; frames = 0
    while True:
        for e in pygame.event.get():
            if e.type == pygame.QUIT: return
            if e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE: return
                if e.key in (pygame.K_TAB, pygame.K_PAGEDOWN, pygame.K_PAGEUP):
                    si = (si + (-1 if e.key == pygame.K_PAGEUP else 1)) % len(names)
                    st = Stage(rom, names[si]); x = y = 0
                if e.key == pygame.K_w: wi = (wi + 1) % len(WIDTHS); screen = mk()
                if e.key == pygame.K_o: show_orig = not show_orig
                if e.key == pygame.K_b: show_bg = not show_bg
                if e.key == pygame.K_e: show_obj = not show_obj
                if e.key == pygame.K_n: ov = (ov + 1) % 3
                if e.key == pygame.K_F12:
                    p = f"sr_{names[si]}_{x}_{y}_{WIDTHS[wi]}.png"; save_png(st.render(x, y, WIDTHS[wi], CANVAS_H), p)
        k = pygame.key.get_pressed(); sp = 24 if k[pygame.K_LSHIFT] else 8
        x += (k[pygame.K_RIGHT] - k[pygame.K_LEFT]) * sp; y += (k[pygame.K_DOWN] - k[pygame.K_UP]) * sp
        w = WIDTHS[wi]; x, y = clamp_cam(st, x, y, w)
        base = st.render(x, y, w, CANVAS_H, backdrop=show_bg)
        if show_obj: base = draw_objects(base, st, x, y, w, CANVAS_H, ov, rom)
        arr = base.astype(np.float32)
        if show_orig and w > 256:
            l = (w - 256) // 2; arr[:, :l] *= 0.55; arr[:, l + 256:] *= 0.55
        surf = pygame.surfarray.make_surface(arr.astype(np.uint8).swapaxes(0, 1))
        if screen.get_size() != (w * scale, CANVAS_H * scale): pass
        screen.blit(pygame.transform.scale(surf, screen.get_size()), (0, 0))
        hud = f"{names[si]}  cam({x},{y})  canvas {w}x{CANVAS_H}   [arrows scroll, shift fast, W width, O dim-orig, B backdrop, E objects, N object set, Tab stage, F12 png]"
        screen.blit(font.render(hud, True, (255, 255, 0), (0, 0, 0)), (4, 4))
        pygame.display.flip(); clock.tick(60); frames += 1
        if os.environ.get('SR_MAX_FRAMES') and frames >= int(os.environ['SR_MAX_FRAMES']): return

def bac_dump(rom, outdir):
    import bac
    os.makedirs(outdir, exist_ok=True); n = bad = 0
    def emit(name, b):
        nonlocal n, bad
        try: s = bac.sheet(b, cols=14)
        except Exception: s = None
        if s is None: bad += 1; return
        from PIL import Image
        Image.fromarray(s).resize((s.shape[1] * 3, s.shape[0] * 3), Image.NEAREST).save(os.path.join(outdir, name.replace('/', '_') + '.png')); n += 1
    for p in rom.files:
        if p.endswith('.bac'): emit(p[:-4], rom.read(p))
        elif p.startswith('narc/') and (p.endswith('_act_lz7.narc') or p in ('narc/act_com_lz7.narc', 'narc/player_lz7.narc', 'narc/extra_act_lz7.narc')):
            try: subs = load_narc_any(rom.read(p))
            except Exception: continue
            for i, x in enumerate(subs):
                if x[:4] == b'BAC\n': emit(f'{p[5:-4]}_{i}', x)
    print(f'wrote {n} sprite sheets to {outdir} ({bad} had no decodable frames)')

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('rom'); ap.add_argument('--stage', default='z11')
    ap.add_argument('--x', type=int, default=0); ap.add_argument('--y', type=int, default=0)
    ap.add_argument('--width', type=int, default=683)
    ap.add_argument('--objects', type=int, choices=[0,1,2], help='overlay eve object variant 0/1/2 on --png')
    ap.add_argument('--png'); ap.add_argument('--compare'); ap.add_argument('--sheet')
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--bac-dump', metavar='DIR', help='write a PNG contact sheet of every sprite file (act/, act2/, stage and common archives)')
    a = ap.parse_args()
    rom = Rom(a.rom)
    if rom.sha1 != EXPECTED_SHA1:
        print(f"WARNING: unsupported ROM (sha1 {rom.sha1}); only Sonic Rush (USA) is mapped.", file=sys.stderr)
    if a.report: return report(rom)
    if a.bac_dump: return bac_dump(rom, a.bac_dump)
    if a.sheet: return overview_sheet(rom, a.sheet)
    if a.png or a.compare:
        st = Stage(rom, a.stage)
        if a.png:
            x, y = clamp_cam(st, a.x, a.y, a.width); arr = st.render(x, y, a.width, CANVAS_H)
            if a.objects is not None: arr = draw_objects(arr, st, x, y, a.width, CANVAS_H, a.objects, rom)
            save_png(arr, a.png)
        if a.compare:
            x, y = clamp_cam(st, a.x - (a.width - 256) // 2, a.y, a.width); save_png(compare_image(st, x + (a.width - 256)//2, y, a.width), a.compare)
        return
    interactive(rom, a.stage)

if __name__ == '__main__':
    main()
