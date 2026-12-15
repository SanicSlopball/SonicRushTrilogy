"""Sonic Rush Trilogy launcher: pick a game (keyboard, mouse or gamepad); its poster is shown on the right.
Starts wideplay.py with that game's ROM, save and its own save-state folder, then returns to this menu when the game closes."""
import os, sys, subprocess

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
GAMES = [  # (title, ROM file next to the exe, poster, state folder, status line)
    ('Sonic Rush', 'sr.nds', 'rush.jpg', 'states', 'Widescreen - full support'),
    ('Sonic Rush Adventure', 'sra.nds', 'rushadv.jpg', 'states_sra', 'Widescreen - full support'),
    ('Sonic Colors', 'scol.nds', 'colors.jpg', 'states_scol', 'Widescreen - full support'),
]
W, H = 1280, 720

def find_worker():
    for p in (os.path.join(ROOT, 'bin', 'wideworker.exe'), os.path.join(ROOT, 'melonDS', 'wideworker'), os.path.join(HERE, '..', 'melonDS', 'wideworker')):
        if os.path.exists(p): return os.path.abspath(p)
    return None

def launch(i):
    title, rom, _, sdir, _ = GAMES[i]; rp = os.path.join(ROOT, rom)
    env = dict(os.environ, SR_STATE_DIR=os.path.join(ROOT if sdir != 'states' else HERE, sdir)); os.makedirs(env['SR_STATE_DIR'], exist_ok=True)
    cmd = [sys.executable, os.path.join(HERE, 'wideplay.py'), rp, '--exe', find_worker()] + sys.argv[1:]
    return subprocess.call(cmd, cwd=ROOT, env=env)

def main():
    import pygame
    pygame.init(); pygame.display.set_caption('Sonic Rush Trilogy')
    scr = pygame.display.set_mode((W, H), pygame.RESIZABLE | pygame.SCALED)
    pygame.joystick.init(); pads = [pygame.joystick.Joystick(k) for k in range(pygame.joystick.get_count())]
    # m283 (user): the trilogy logo in the corner and a menu style closer to the games (heavy italic type with dark-navy outlines,
    # slanted panels, the logo's yellow -> orange gradient for the selection, blue speed stripes). Font: Exo 2 (SIL OFL, wide/fonts).
    FD = os.path.join(HERE, 'fonts')
    def font_(name, size):
        try: return pygame.font.Font(os.path.join(FD, name), size)
        except Exception: return pygame.font.Font(None, int(size * 1.4))
    fG = font_('Exo2-BlackItalic.ttf', 46); fS = font_('Exo2-SemiBoldItalic.ttf', 22); fH = font_('Exo2-BoldItalic.ttf', 21); fK = font_('Exo2-BlackItalic.ttf', 18)
    NAVY = (10, 24, 92); GOLD = ((255, 226, 60), (255, 120, 20))
    def grad_(w, h, c0, c1):
        g = pygame.Surface((w, h), pygame.SRCALPHA)
        for y in range(h):
            t = y / max(1, h - 1); pygame.draw.line(g, tuple(int(c0[j] + (c1[j] - c0[j]) * t) for j in range(3)) + (255,), (0, y), (w, y))
        return g
    def text_(f, s, fill, outline=NAVY, ow=3, shadow=True):   # outlined text; fill = colour or (top, bottom) gradient
        m = f.render(s, True, (255, 255, 255)); w, h = m.get_width() + 2 * ow + 4, m.get_height() + 2 * ow + 4
        out = pygame.Surface((w, h), pygame.SRCALPHA); o = f.render(s, True, outline)
        if shadow:
            sh = f.render(s, True, (0, 0, 30)); sh.set_alpha(150)
            for dx in range(-ow, ow + 1):
                for dy in range(-ow, ow + 1):
                    if dx * dx + dy * dy <= ow * ow + 1: out.blit(sh, (ow + dx + 3, ow + dy + 4))
        for dx in range(-ow, ow + 1):
            for dy in range(-ow, ow + 1):
                if dx * dx + dy * dy <= ow * ow + 1: out.blit(o, (ow + dx, ow + dy))
        if isinstance(fill[0], tuple): g = grad_(m.get_width(), m.get_height(), fill[0], fill[1]); g.blit(m, (0, 0), special_flags=pygame.BLEND_RGBA_MULT); out.blit(g, (ow, ow))
        else: out.blit(f.render(s, True, fill), (ow, ow))
        return out
    def para_(w, h, sk):   # slanted panel points
        return [(sk, 0), (w, 0), (w - sk, h), (0, h)]
    def background_():
        bg = pygame.Surface((W, H))
        for y in range(H):   # deep blue, lighter toward the bottom
            t = y / H; pygame.draw.line(bg, (int(6 + 14 * t), int(18 + 40 * t), int(70 + 90 * t)), (0, y), (W, y))
        st = pygame.Surface((W, H), pygame.SRCALPHA)   # diagonal speed stripes (the logo's / Rush menus' slant)
        for k, (x0, wd, a) in enumerate([(-200, 260, 26), (180, 70, 18), (330, 30, 22), (760, 180, 16), (1010, 50, 22), (1120, 16, 30)]):
            pygame.draw.polygon(st, (90, 170, 255, a), [(x0 + 360, 0), (x0 + 360 + wd, 0), (x0 + wd, H), (x0, H)])
        bg.blit(st, (0, 0))
        band = pygame.Surface((W, 64), pygame.SRCALPHA)   # bottom bar, like the logo's stripes
        pygame.draw.polygon(band, (8, 20, 80, 235), [(0, 10), (W, 10), (W, 64), (0, 64)]); pygame.draw.line(band, (70, 160, 255, 255), (0, 10), (W, 10), 3)
        for x0, wd in ((W - 380, 120), (W - 240, 60), (W - 160, 24)): pygame.draw.polygon(band, (60, 150, 255, 200), [(x0 + 10, 0), (x0 + 10 + wd, 0), (x0 + wd, 10), (x0, 10)])
        bg.blit(band, (0, H - 64))
        try:
            lg = pygame.image.load(os.path.join(HERE, 'posters', 'logo.png')).convert_alpha(); lw = 430
            bg.blit(pygame.transform.smoothscale(lg, (lw, int(lg.get_height() * lw / lg.get_width()))), (34, 18))
        except Exception: bg.blit(text_(fG, 'Sonic Rush Trilogy', GOLD), (50, 60))
        return bg
    def load_posters():
        out = []
        for g in GAMES:
            try:
                im = pygame.image.load(os.path.join(HERE, 'posters', g[2])).convert(); s = min((H - 120) / im.get_height(), 560 / im.get_width())
                out.append(pygame.transform.smoothscale(im, (int(im.get_width() * s), int(im.get_height() * s))))
            except Exception: out.append(None)
        return out
    posters = load_posters()
    sel = 0; clock = pygame.time.Clock(); rows = []; msg = ''
    while True:
        have = [os.path.exists(os.path.join(ROOT, g[1])) for g in GAMES]
        go = None
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT: return
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_ESCAPE: return
                if ev.key in (pygame.K_UP, pygame.K_w): sel = (sel - 1) % len(GAMES)
                if ev.key in (pygame.K_DOWN, pygame.K_s): sel = (sel + 1) % len(GAMES)
                if ev.key in (pygame.K_RETURN, pygame.K_z, pygame.K_SPACE): go = sel
            if ev.type == pygame.MOUSEMOTION:
                for k, r in enumerate(rows):
                    if r.collidepoint(ev.pos): sel = k
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                for k, r in enumerate(rows):
                    if r.collidepoint(ev.pos): sel = k; go = k
            if ev.type == pygame.JOYHATMOTION and ev.value[1]: sel = (sel - ev.value[1]) % len(GAMES)
            if ev.type == pygame.JOYAXISMOTION and ev.axis == 1 and abs(ev.value) > 0.6:
                if getattr(main, '_ax', 0) == 0: sel = (sel + (1 if ev.value > 0 else -1)) % len(GAMES)
                main._ax = 1
            if ev.type == pygame.JOYAXISMOTION and ev.axis == 1 and abs(ev.value) < 0.3: main._ax = 0
            if ev.type == pygame.JOYBUTTONDOWN and ev.button == 0: go = sel
            if ev.type == pygame.JOYDEVICEADDED: pads.append(pygame.joystick.Joystick(ev.device_index))
        if go is not None:
            if not have[go]: msg = 'Put the ROM next to the exe as  %s' % GAMES[go][1]
            else:
                pygame.display.quit(); launch(go); pygame.display.init(); scr = pygame.display.set_mode((W, H), pygame.RESIZABLE | pygame.SCALED)
                posters = load_posters(); msg = ''
                continue
        # draw
        if getattr(main, '_bg', None) is None or main._bgs is not scr: main._bg = background_(); main._bgs = scr
        scr.blit(main._bg, (0, 0))
        rows = []; RX, RY, RW, RH, GAP, SK = 46, 262, 600, 96, 22, 26
        for k, g in enumerate(GAMES):
            y = RY + k * (RH + GAP); r = pygame.Rect(RX, y, RW, RH); rows.append(r)
            pn = pygame.Surface((RW + 12, RH + 12), pygame.SRCALPHA); pts = [(x + 6, yy + 6) for x, yy in para_(RW, RH, SK)]
            if k == sel:
                g_ = grad_(RW + 12, RH + 12, (40, 120, 255), (12, 50, 190)); mk = pygame.Surface((RW + 12, RH + 12), pygame.SRCALPHA); pygame.draw.polygon(mk, (255, 255, 255, 255), pts)
                g_.blit(mk, (0, 0), special_flags=pygame.BLEND_RGBA_MULT); pn.blit(g_, (0, 0))
                pygame.draw.polygon(pn, NAVY, pts, 7); pygame.draw.polygon(pn, (255, 196, 40), pts, 4)
                pygame.draw.polygon(pn, (255, 150, 30), [(pts[1][0] - 70, 6), (pts[1][0] - 40, 6), (pts[2][0] - 40, RH + 6), (pts[2][0] - 70, RH + 6)])   # accent slash
                pygame.draw.polygon(pn, (255, 220, 60), [(pts[1][0] - 30, 6), (pts[1][0] - 18, 6), (pts[2][0] - 18, RH + 6), (pts[2][0] - 30, RH + 6)])
            else:
                pygame.draw.polygon(pn, (6, 16, 60, 170), pts); pygame.draw.polygon(pn, (70, 140, 230, 200), pts, 2)
            scr.blit(pn, (RX - 6 + (14 if k == sel else 0), y - 6))
            ox_ = RX + (14 if k == sel else 0)
            fill_ = GOLD if k == sel else ((255, 255, 255) if have[k] else (150, 150, 170))
            scr.blit(text_(fG, g[0], fill_), (ox_ + 34, y + 4))
            st_ = g[4] if have[k] else 'ROM missing: %s' % g[1]
            scr.blit(text_(fS, st_, (200, 228, 255) if have[k] else (255, 160, 160), ow=2, shadow=False), (ox_ + 30, y + 58))
        hx = 40
        for key_, what_ in (('UP / DOWN', 'Select'), ('ENTER / A', 'Start'), ('ESC', 'Quit')):   # button hints in the bottom bar
            kt = text_(fK, key_, (255, 214, 60), ow=2, shadow=False); scr.blit(kt, (hx, H - 42)); hx += kt.get_width() + 6
            wt = text_(fH, what_, (230, 240, 255), ow=2, shadow=False); scr.blit(wt, (hx, H - 43)); hx += wt.get_width() + 34
        if msg: scr.blit(text_(fS, msg, (255, 170, 170), ow=2), (50, H - 104))
        p = posters[sel]
        if p:
            px_, py_ = W - 40 - p.get_width(), (H - 64 - p.get_height()) // 2
            pygame.draw.rect(scr, NAVY, (px_ - 7, py_ - 7, p.get_width() + 14, p.get_height() + 14), border_radius=6)
            pygame.draw.rect(scr, (255, 255, 255), (px_ - 4, py_ - 4, p.get_width() + 8, p.get_height() + 8), border_radius=4)
            scr.blit(p, (px_, py_))
        if os.environ.get('SR_LAUNCHER_SHOT'): pygame.image.save(scr, os.environ['SR_LAUNCHER_SHOT']); return
        pygame.display.flip(); clock.tick(60)

if __name__ == '__main__': main()
