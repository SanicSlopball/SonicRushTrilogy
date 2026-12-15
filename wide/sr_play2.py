"""sr_play2.py - like sr_play.compose, but 3D and OBJ come from three camera-offset passes (D=-256,0,+256),
so entities exist across the whole canvas, not only the centre 256 px. HUD is left-anchored from the centre pass."""
import numpy as np
import sr_wide as w, sr_play as p
def compose(st, cam, d3s, obs, width=683, height=384, offs=None):
    """d3s/obs: dict D->(top,bottom) frames for D in (-256,0,256)."""
    x, y0 = cam; ox = (width - 256) // 2
    base = w.render(st, x, y0, width, height, layers=(8,), backdrop=True)
    org = w.view_origin(x, y0, width)
    fgA = st.render(*org, width, height, layers=(7,), backdrop=False, bg=(0, 0, 0), outside=(0, 0, 0))
    fgB = st.render(*org, width, height, layers=(7,), backdrop=False, bg=(255, 255, 255), outside=(255, 255, 255))
    fgm = ~(fgA != fgB).any(2)
    # zones: canvas columns served by each pass, canvas x = screen x + D + ox
    zones = {-256: (0, ox), 0: (ox, ox + 256), 256: (ox + 256, width)}
    hud = np.zeros((192, 256), bool); hud[:26, :] = True; hud[:, :34] = True; hud[150:, :64] = True
    def place(layers, D, hudmask=None):
        rgb = np.zeros((height, width, 3), np.uint8); m = np.zeros((height, width), bool)
        lo, hi = zones[D]; off = (offs[D] if offs and offs[D] is not None else D) + ox
        if offs and offs[D] is None: return rgb, m
        for scr, r0 in ((0, 0), (1, 272)):
            rows = min(192, height - r0)
            if rows <= 0: continue
            img = layers[scr][:rows]; mk = p.cutout(layers[scr])[:rows]
            if hudmask is not None and scr == 0: mk = mk & ~hudmask[:rows]
            for sx in range(256):
                cx = sx + off
                if lo <= cx < hi and 0 <= cx < width:
                    rgb[r0:r0 + rows, cx] = img[:, sx]; m[r0:r0 + rows, cx] = mk[:, sx]
        return rgb, m
    out = base.copy()
    for D in (-256, 0, 256):
        r, m = place(d3s[D], D); out[m] = r[m]
    out[fgm] = fgA[fgm]
    for D in (-256, 0, 256):
        r, m = place(obs[D], D, hud); out[m] = r[m]
    om = p.cutout(obs[0][0]) & hud
    hy, hx = np.nonzero(om); k = hy < height
    out[hy[k], hx[k]] = obs[0][0][hy[k], hx[k]]
    return out
