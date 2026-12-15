"""sr_wide.py - continuous single-screen 16:9 compositor for Sonic Rush (milestone M1b).
Verified facts (see ADDENDUM_9.md): BG3 = ROM layer 8 (behind), BG2 = ROM layer 7 (in front),
hardware view origin = floor(camera X/Y); two camera records, bottom screen Y = top Y + 272.
Continuous canvas: world rows [camY0, camY0+H); width W centred on the original 256 px view (extra width split left/right)."""
import sys, struct, argparse
import numpy as np
import sr_widescreen_viewer as v

CAM_REC = (0x0236AAD8, 0x0236AB3C)          # top-screen record, bottom-screen record (0x64 bytes each)

def camera_from_ram(ram):
    g = lambda a: struct.unpack_from('<i', ram, a - 0x02000000)[0] / 256.0
    return g(CAM_REC[0] + 4), g(CAM_REC[0] + 8), g(CAM_REC[1] + 8)   # x, y_top, y_bottom

def view_origin(cam_x, cam_y, width=683, height=384, orig_w=256):
    """Top-left world pixel of the continuous canvas. X: keep the original 256 px view centred (Sonic stays centred)."""
    return int(cam_x) - (width - orig_w) // 2, int(cam_y)

BG_X_DIV = 14.0                 # BG1 scroll X = camX / 14   (verified z11; record +0x2C)
BG_Y_TRAVEL = 48.0              # BG1 scroll Y = camY * 48 / (level_h_px - 192)  (fits z11 frames 1500/2000/2100; record +0x30)

def backdrop_scroll(st, cam_x, cam_y):
    return int(cam_x / BG_X_DIV), int(cam_y * BG_Y_TRAVEL / max(1, st.px_h - 192))

def render(st, cam_x, cam_y, width=683, height=384, layers=(8, 7), backdrop=True):
    x0, y0 = view_origin(cam_x, cam_y, width)
    if backdrop and st.bg is not None:
        bx, by = backdrop_scroll(st, cam_x, cam_y)
        bx -= (width - 256) // 2                                  # same centring as the terrain
        def bd(x, y, w, h, _bx=bx, _by=by, _bg=st.bg):
            bh, bw = _bg.shape[:2]
            return _bg[(np.arange(h) + _by) % bh][:, (np.arange(w) + _bx) % bw]   # BG1 wraps at 512 like the hardware text BG
        st.backdrop = bd
    return st.render(x0, y0, width, height, layers=layers, backdrop=backdrop)

def verify_against_emulator(st, ram, shot_raw, layer_masks):
    """Reproduce the stacked 256x384 DS frame from ROM layers and compare with an emulator BG-only dump.
    shot_raw: 384x256x4 framebuffer (BGR order); returns colour-exact share per screen."""
    x, y0, y1 = camera_from_ram(ram)
    emu = np.fromfile(shot_raw, np.uint8).reshape(384, 256, 4)[..., 2::-1].astype(int)
    out = {}
    for name, r0, cy in (('top', 0, y0), ('bottom', 192, y1)):
        img = render(st, x, cy - (0 if name == 'top' else 0), 256, 192, layer_masks, backdrop=True) if False else st.render(int(x), int(cy), 256, 192, layers=layer_masks, backdrop=False)
        em = emu[r0:r0 + 192]
        m = (img.sum(2) > 0) | (em.sum(2) > 0)
        ok = (np.abs(img.astype(int) - em).max(2) <= 8) & m
        out[name] = ok.sum() / max(1, m.sum())
    return out

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('rom'); ap.add_argument('--stage', default='z11'); ap.add_argument('--snap', required=True, help='mainram snapshot .bin')
    ap.add_argument('--width', type=int, default=683); ap.add_argument('--out', default='wide.png')
    a = ap.parse_args()
    rom = v.Rom(a.rom); st = v.Stage(rom, a.stage)
    ram = open(a.snap, 'rb').read()
    x, y0, y1 = camera_from_ram(ram)
    print('camera', x, y0, y1)
    v.save_png(render(st, x, y0, a.width), a.out)
