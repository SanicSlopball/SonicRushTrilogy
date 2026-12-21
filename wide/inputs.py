"""inputs.py - keyboard / gamepad / mouse-touch mapping for wideplay (pure functions where possible so they can be tested without hardware).
DS key letters (workerlib.BITS, = DS KEYINPUT bit order): A B s(elect) S(tart) r(ight, d-pad) l(eft, d-pad) U(p) D(own) R(shoulder) L(shoulder) x y.
(Fixed Oct 18: earlier versions had d-pad and shoulders swapped, and Start/Select swapped.)"""
# Keyboard: arrows = d-pad, Z=A, X=B, C=X, V=Y, Enter=Start, RShift=Select, A/S = L/R shoulders
KEYMAP = {'up': 'U', 'down': 'D', 'left': 'l', 'right': 'r', 'z': 'A', 'x': 'B', 'c': 'x', 'v': 'y', 'return': 'S', 'right shift': 's', 'a': 'L', 's': 'R'}
# Gamepad (SDL controller names, Xbox layout). Positional like the DS: east = A, south = B, north = X, west = Y.
PAD_BUTTONS = {'b': 'A', 'a': 'B', 'y': 'x', 'x': 'y', 'leftshoulder': 'L', 'rightshoulder': 'R', 'start': 'S', 'back': 's',
               'dpad_up': 'U', 'dpad_down': 'D', 'dpad_left': 'l', 'dpad_right': 'r'}
DEADZONE = 0.45

def pad_keys(buttons, lx=0.0, ly=0.0, ltrig=0.0, rtrig=0.0):
    """buttons: dict of SDL button name -> bool. Left stick (lx, ly in -1..1) acts as the d-pad; triggers also act as L/R shoulders."""
    k = {PAD_BUTTONS[n] for n, down in buttons.items() if down and n in PAD_BUTTONS}
    if lx < -DEADZONE: k.add('l')
    if lx > DEADZONE: k.add('r')
    if ly < -DEADZONE: k.add('U')
    if ly > DEADZONE: k.add('D')
    if ltrig > 0.5: k.add('L')
    if rtrig > 0.5: k.add('R')
    return ''.join(sorted(k))

COL_WW = 256   # m316: Colors: art columns the DS screen shows (256: the original game; 340: a zoom-out patched ROM)
def mouse_to_touch(pos, geom, frame_w, W):
    """Map a window mouse position to a DS touch word (0x10000 | y << 8 | x) or 0 if not over the touchscreen.
    geom = (offx, offy, k): where the frame sits in the window. frame_w == 256 means a menu frame (256 x 384, bottom screen = rows 192..383);
    otherwise a wide stage/boss frame whose centred bottom panel is canvas rows 272..383 starting at column (W - 256) // 2."""
    offx, offy, k = geom
    if k <= 0: return 0
    cx, cy = (pos[0] - offx) / k, (pos[1] - offy) / k
    if frame_w in (-340, -256):                                     # m294: Colors stacked art-width screens: geom is the bottom screen's corner
        sx, sy = cx * 256.0 / -frame_w, cy                            #  (340 art columns show the 256 DS columns)
    elif frame_w == -512: sx, sy = cx - 256, cy                     # menus side by side: bottom (touch) screen is the right half
    elif -768 <= frame_w < -340:                                    # m308: wide arena screens: the 340 DS-view columns centred
        sx, sy = (cx - (-frame_w - COL_WW) // 2) * 256.0 / COL_WW, cy   # (m315: after the -512 side-by-side case, which this range swallowed:
                                                                    #  touch on the right screen was off - Rush 1 special stage)
    elif frame_w == 256: sx, sy = cx, cy - 192
    else: sx, sy = cx - (W - 256) // 2, cy - 272
    if 0 <= sx < 256 and 0 <= sy < 192: return 0x10000 | (int(sy) << 8) | int(sx)
    return 0

# ---- Gamepad manager (m25) ------------------------------------------------------------------------------------------
# Handles: SDL GameController devices (Xbox, PlayStation, Switch Pro, most modern pads: named buttons, positional layout),
# plain joysticks SDL has no mapping for (generic/older pads: raw button numbers, GENERIC_BUTTONS below), hot-plug in both
# directions, and menu navigation edges for the F2 menu. Feed it every pygame event via handle(); read keys() each frame.
GENERIC_BUTTONS = {0: 'B', 1: 'A', 2: 'y', 3: 'x', 4: 'L', 5: 'R', 6: 's', 7: 'S'}   # common DirectInput/XInput raw order
MENU_PAD = 'guide'          # Guide/Home/PS button toggles the F2 menu; Back+Start together does too (pads without Guide)

PADLOG = None   # Addendum 93: logs/pads.log (pad connections, raw buttons held / newly pressed, menu edges)
def _padlog_open():
    global PADLOG
    try:
        import os; d = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs'); os.makedirs(d, exist_ok=True); PADLOG = open(os.path.join(d, 'pads.log'), 'w')
    except Exception: PADLOG = None

class Pads:
    def __init__(self, pygame, log=print):
        _padlog_open(); self.pg = pygame; self.ctl = {}; self.joy = {}; self.prev = set(); self.menu_edges = []
        self.log = lambda m: (log(m), PADLOG.write(m + '\n') if PADLOG else None, PADLOG.flush() if PADLOG else None)
        pygame.joystick.init()
        try:
            import pygame._sdl2.controller as pgc; pgc.init(); self.pgc = pgc
        except Exception as e:
            self.pgc = None; log('gamepad: SDL controller API unavailable (%s); using raw joystick mode' % e)
        for i in range(pygame.joystick.get_count()): self._add(i)
        if not self.ctl and not self.joy: log('gamepad: none detected (plug one in any time)')

    def _add(self, index):
        pg = self.pg
        try:
            if self.pgc is not None and self.pgc.is_controller(index):
                c = self.pgc.Controller(index); iid = c.as_joystick().get_instance_id()
                if iid not in self.ctl: self.ctl[iid] = c; self.log('gamepad: %s connected (mapped controller)' % c.name)
            else:
                j = pg.joystick.Joystick(index); iid = j.get_instance_id()
                if iid not in self.joy: self.joy[iid] = j; self.log('gamepad: %s connected (generic: %d buttons, %d axes, %d hats)' % (j.get_name(), j.get_numbuttons(), j.get_numaxes(), j.get_numhats()))
        except Exception as e: self.log('gamepad: could not open device %d: %s' % (index, e))

    def handle(self, ev):
        pg = self.pg
        if ev.type in (pg.JOYDEVICEADDED, getattr(pg, 'CONTROLLERDEVICEADDED', -1)): self._add(ev.device_index)
        elif ev.type in (pg.JOYDEVICEREMOVED, getattr(pg, 'CONTROLLERDEVICEREMOVED', -1)):
            iid = getattr(ev, 'instance_id', None)
            for d in (self.ctl, self.joy):
                if iid in d: self.log('gamepad: disconnected'); del d[iid]

    def _raw(self):
        """Set of pad 'names' held: SDL button names for mapped pads, plus synthetic stick/trigger names."""
        pg = self.pg; held = set(); dz = DEADZONE
        for c in list(self.ctl.values()):
            try:
                for n in list(PAD_BUTTONS) + ['guide']:
                    if c.get_button(getattr(pg, 'CONTROLLER_BUTTON_' + n.upper())): held.add(n)
                ax = lambda n: c.get_axis(getattr(pg, 'CONTROLLER_AXIS_' + n)) / 32767.0
                lx, ly = ax('LEFTX'), ax('LEFTY')
                if lx < -dz: held.add('dpad_left')
                if lx > dz: held.add('dpad_right')
                if ly < -dz: held.add('dpad_up')
                if ly > dz: held.add('dpad_down')
                if ax('TRIGGERLEFT') > 0.5: held.add('leftshoulder')
                if ax('TRIGGERRIGHT') > 0.5: held.add('rightshoulder')
            except Exception: pass
        for j in list(self.joy.values()):
            try:
                for b, k in GENERIC_BUTTONS.items():
                    if b < j.get_numbuttons() and j.get_button(b): held.add('raw:' + k)
                if j.get_numhats():
                    hx, hy = j.get_hat(0)
                    if hx < 0: held.add('dpad_left')
                    if hx > 0: held.add('dpad_right')
                    if hy > 0: held.add('dpad_up')
                    if hy < 0: held.add('dpad_down')
                if j.get_numaxes() >= 2:
                    lx, ly = j.get_axis(0), j.get_axis(1)
                    if lx < -dz: held.add('dpad_left')
                    if lx > dz: held.add('dpad_right')
                    if ly < -dz: held.add('dpad_up')
                    if ly > dz: held.add('dpad_down')
            except Exception: pass
        return held

    def poll(self):
        """Call once per frame. Returns the DS key letters held. Menu-toggle presses are queued in self.menu_edges."""
        held = self._raw(); new = held - self.prev; self.prev = held
        if MENU_PAD in new or ({'back', 'start'} <= held and ({'back', 'start'} & new)) or ({'raw:s', 'raw:S'} <= held and ({'raw:s', 'raw:S'} & new)):
            self.menu_edges.append('toggle')
        if ({'back', 'leftshoulder'} <= held and ({'back', 'leftshoulder'} & new)) or ({'raw:s', 'raw:L'} <= held and ({'raw:s', 'raw:L'} & new)):
            self.menu_edges.append('gfx')                                      # Addendum 93: Back + LB = F1 (graphics) menu
        for n, e in (('dpad_up', 'up'), ('dpad_down', 'down'), ('dpad_left', 'left'), ('dpad_right', 'right'), ('a', 'ok'), ('b', 'ok'), ('raw:B', 'ok'), ('raw:A', 'ok')):
            if n in new: self.menu_edges.append(e)
        keys = {PAD_BUTTONS[n] for n in held if n in PAD_BUTTONS} | {n[4:] for n in held if n.startswith('raw:')}
        if {'back', 'start'} <= held or {'raw:s', 'raw:S'} <= held: keys -= {'S', 's'}   # the menu combo must not also press Start
        if {'back', 'leftshoulder'} <= held or {'raw:s', 'raw:L'} <= held: keys -= {'s', 'L'}
        if new and PADLOG is not None: PADLOG.write('%.2f held %s new %s edges %s\n' % (__import__('time').time(), sorted(held), sorted(new), self.menu_edges)); PADLOG.flush()
        return ''.join(sorted(keys))

    def take_edges(self):
        e, self.menu_edges = self.menu_edges, []; return e
