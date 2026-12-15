"""sr_play.py - compose widescreen gameplay frames from three oracle passes (full / 3D-only / OBJ-only).
Layer order (back to front): BG1 backdrop, BG3 (layer 8), BG0 3D models, BG2 (layer 7), OBJ sprites+HUD.
Entities (3D + OBJ) come from the emulator's own render, so they exist only inside the original 256 px window (centred) for now."""
import sys, struct, numpy as np
import sr_wide as w, sr_widescreen_viewer as v
FR = 6 + 2 * 256 * 192            # int32 words per record
def load(path):
    a = np.fromfile(path, np.int32)
    n = len(a) // FR; a = a[:n * FR].reshape(n, FR)
    hdr = a[:, :6]; pix = a[:, 6:].view(np.uint8).reshape(n, 2, 192, 256, 4)[..., 2::-1]   # BGRA -> RGB
    return hdr, pix
def cutout(scr):
    """Transparent = the most common colour of the isolated-layer frame (the engine backdrop colour)."""
    flat = scr.reshape(-1, 3); key = flat[:, 0].astype(np.int32) << 16 | flat[:, 1].astype(np.int32) << 8 | flat[:, 2]
    vals, cnt = np.unique(key, return_counts=True); k = vals[cnt.argmax()]
    return (key != k).reshape(scr.shape[:2])
def compose(st, cam, d3, ob, width=683, height=384):
    x, y0 = cam
    ox = (width - 256) // 2
    base = w.render(st, x, y0, width, height, layers=(8,), backdrop=True)
    fg = w.render(st, x, y0, width, height, layers=(7,), backdrop=False)          # over flat fill A
    fg2 = w.render(st, x, y0, width, height, layers=(7,), backdrop=False)
    fgA = st.render(*w.view_origin(x, y0, width), width, height, layers=(7,), backdrop=False, bg=(0, 0, 0), outside=(0, 0, 0))
    fgB = st.render(*w.view_origin(x, y0, width), width, height, layers=(7,), backdrop=False, bg=(255, 255, 255), outside=(255, 255, 255))
    fgm = (fgA != fgB).any(2) | ((fgA == fgB).all(2) & False)                        # pixel differs with the fill => transparent
    fgm = ~fgm
    fg = fgA
    out = base.copy()
    def place(layer):               # return full-canvas rgb + mask for an entity pair (top, bottom)
        rgb = np.zeros((height, width, 3), np.uint8); m = np.zeros((height, width), bool)
        for scr, r0 in ((0, 0), (1, 272)):
            rows = min(192, height - r0)
            if rows <= 0: continue
            img = layer[scr][:rows]; mk = cutout(layer[scr])[:rows]
            rgb[r0:r0 + rows, ox:ox + 256] = img; m[r0:r0 + rows, ox:ox + 256] = mk
        return rgb, m
    r3, m3 = place(d3); out[m3] = r3[m3]
    out[fgm] = fg[fgm]
    # HUD (heuristic until OAM is read directly): top-screen sprites in the top strip or the left column are anchored to the canvas' left edge
    hud = np.zeros((192, 256), bool); hud[:26, :] = True; hud[:, :34] = True; hud[150:, :64] = True
    om = cutout(ob[0]); hm = om & hud; wm = om & ~hud
    ob_world = [np.where(wm[..., None], ob[0], 0).astype(np.uint8), ob[1]]
    ro, mo = place(ob_world); out[mo] = ro[mo]
    hy, hx = np.nonzero(hm)
    keep = (hy < height)
    out[hy[keep], hx[keep]] = ob[0][hy[keep], hx[keep]]          # HUD drawn at its original x (left-anchored), y unchanged
    return out

CAM_LAG = 2     # displayed frame i was built from the camera read after frame i-2 (measured; headless reads RAM after RunFrame)
def cam_for(H, i): j = max(0, i - CAM_LAG); return H[j, 1] / 256.0, H[j, 2] / 256.0
