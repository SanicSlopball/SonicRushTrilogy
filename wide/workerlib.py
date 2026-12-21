import os, sys
import atexit, shutil
"""workerlib.py - launch and talk to wideworker processes (one hooked emulator instance each)."""
import subprocess, struct, os, tempfile
BITS = {'A': 0, 'B': 1, 's': 2, 'S': 3, 'r': 4, 'l': 5, 'U': 6, 'D': 7, 'R': 8, 'L': 9, 'x': 10, 'y': 11}
def load_script(path):
    sc = {}
    for l in open(path):
        p = l.split(None, 1)
        if p: sc[int(p[0])] = p[1].strip() if len(p) > 1 else ''
    return sc
def mask_from_keys(keys):
    m = 0xFFF
    for c in keys:
        if c in BITS: m &= ~(1 << BITS[c])
    return m
class Script:
    def __init__(self, path): self.sc = load_script(path); self.ks = sorted(self.sc); self.cur = ''
    def mask(self, f):
        if f in self.sc: self.cur = self.sc[f]
        return mask_from_keys(self.cur.split('T')[0])
    def touch(self):   # 'T x,y' in a script line: stylus held at bottom-screen (x, y) (test scripts)
        if 'T' not in self.cur: return 0
        x, y = self.cur.split('T')[1].split(','); return 0x10000 | (int(y) << 8) | int(x)
LOGDIR = os.environ.get('SR_LOGDIR') or os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs')   # Addendum 119: SR_LOGDIR (parallel test runs)
os.makedirs(LOGDIR, exist_ok=True)
_SMGEN = set()   # m314: Super model folders already checked this run

class Worker:
    def __init__(self, exe, rom, D, full=False, extra_env=None, audio=False):
        v = D * 256
        self.tmp = tempfile.mkdtemp(prefix='srw_'); atexit.register(shutil.rmtree, self.tmp, True)
        with open(rom, 'rb') as f_: rush_ = f_.read(16)[12:15] == b'ASC'   # Addendum 67: Sonic Rush's own per-worker hooks only for Sonic Rush
        ra_ = [f'0x0206b898:3:{v},0x0206b914:3:{v},0x0233b340:12:{v}'] if rush_ else []
        if os.environ.get('SR_TRACE_REGADD'): ra_.append(os.environ['SR_TRACE_REGADD'])   # plus test hooks from the environment
        env = dict(os.environ, SR_TRACE_DIR=self.tmp, SR_CAPTURE='1', SR_TRACE_REGADD=','.join(ra_))
        env.pop('SR_ROM_JP', None)                                            # m316: the Japanese Sonic Colors (BXSJ): same program, addresses shifted (JA() in wideworker.cpp)
        try:
            with open(rom, 'rb') as f_: f_.seek(12); code_ = f_.read(4)
            if code_ == b'BXSJ': env['SR_ROM_JP'] = '1'
        except OSError: pass
        env['SR_CLIPX'] = str(D)   # 3D window shift in px (only acts in GPU3D; harmless where unused)
        if full: env['SR_FULLFRAME'] = '1'
        if audio: env['SR_AUDIO'] = '1'
        self.audio = audio
        if extra_env: env.update(extra_env)
        if 'SR_DUMP_FILE' in env and env.get('SR_DUMP_PER_WORKER'): env['SR_DUMP_FILE'] = f"{env['SR_DUMP_FILE']}_{D:+d}_{env.get('SR_A_HALF', '0')}.bin"
        if env.get('SR_KEEP_TRACE'): env['SR_TRACE_DIR'] = os.path.join(env['SR_KEEP_TRACE'], f'w{D:+d}_{env.get("SR_A_HALF", "0")}'); os.makedirs(env['SR_TRACE_DIR'], exist_ok=True)   # debug: keep each worker's trace dir
        Worker._n = getattr(Worker, '_n', 0) + 1; env['SR_STATE_TAG'] = str(Worker._n)   # save-state file per worker, in creation order (Addendum 38)
        if 'SR_OAMDUMP' in env: env['SR_OAMDUMP'] = f"{env['SR_OAMDUMP']}_{D:+d}_{env.get('SR_A_HALF', '0')}.bin"
        if 'SR_OAMLOG' in env: env['SR_OAMLOG'] = f"{env['SR_OAMLOG']}_{D:+d}_{env.get('SR_A_HALF', '0')}.txt"   # one log per worker (Addendum 36)
        if 'SR_OAMFULL' in env: env['SR_OAMFULL'] = f"{env['SR_OAMFULL']}_{D:+d}_{env.get('SR_A_HALF', '0')}.txt"
        env.setdefault('SR_SUPERMODEL_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'supermodels'))   # m174: Rush Adventure Super models (any working folder)
        if not env.get('SR_SUPERMODEL_NOGEN') and env['SR_SUPERMODEL_DIR'] not in _SMGEN:   # m314: the Super models are built from the player's
            _SMGEN.add(env['SR_SUPERMODEL_DIR'])                                            #  own ROM on the first start (none are shipped)
            try:
                h_ = os.path.dirname(os.path.abspath(__file__)); g_ = os.path.join(h_, 'supergen')
                if not os.path.isdir(g_): g_ = os.path.join(h_, 'tools', 'supermodel')
                sys.path.insert(0, g_); import gen as _smg; sys.path.remove(g_)
                _smg.ensure(rom, env['SR_SUPERMODEL_DIR'], log=lambda m_: print(m_, file=sys.stderr))
            except Exception as ex_: print('Super models: not built (%r)' % (ex_,), file=sys.stderr)
        self.full = full; self.D = D; self.caplines = 'SR_CAPLINE' in env
        self.p = subprocess.Popen([exe, rom], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, stderr=open(os.path.join(LOGDIR, f'worker_{D:+d}' + ('_lo' if env.get('SR_A_HALF') == '1' else '') + '.log'), 'w'), bufsize=0)
    def _rd(self, n):
        b = bytearray()
        while len(b) < n:
            c = self.p.stdout.read(n - len(b))
            if not c: raise EOFError('worker died')
            b += c
        return bytes(b)
    def send(self, mask, touch=0, vx=None, vy=None, cheats=0):   # vx, vy: world position of this pass's screen x=0 / view top row (None = game camera)
        OFF = -0x80000000
        self.p.stdin.write(struct.pack('<IIiiI', mask, touch, OFF if vx is None else int(vx), OFF if vy is None else int(vy), cheats)); self.p.stdin.flush()   # touch: 0 = none, else 0x10000 | y << 8 | x (bottom screen coords)
    def recv(self):
        import numpy as np
        h = struct.unpack('<32i', self._rd(128)); out = {'hdr': h}
        for e in range(2):
            for name in ('obj', 'd3'):
                n = struct.unpack('<I', self._rd(4))[0]
                out[(e, name)] = np.frombuffer(self._rd(n * 8), np.uint32).reshape(-1, 2) if n else np.zeros((0, 2), np.uint32)
        if self.caplines:
            out['lines'] = np.frombuffer(self._rd(2 * 192 * 24 * 2), np.uint16).reshape(2, 192, 24); out['bgpal'] = np.frombuffer(self._rd(1024), np.uint16).reshape(2, 256); out['extpal'] = np.frombuffer(self._rd(1024), np.uint16).reshape(2, 256)
        if self.audio:
            n = struct.unpack('<I', self._rd(4))[0]; out['pcm'] = self._rd(n * 4) if n else b''
        if self.full or (h[30] & 1):
            out['rgb'] = np.frombuffer(self._rd(2 * 256 * 192 * 3), np.uint8).reshape(2, 192, 256, 3)
        if h[30] & 4:   # Addendum 135: native 3D block (SR_WIDE3D worker): state, changed texture blocks, polygons
            import native3d; out['w3d'] = native3d.read_block(self._rd)
        if h[30] & 8:   # Phase 2: single-pass sprite block (SR_P2_EXPORT worker)
            import native2d; out['w2d'] = native2d.read_block(self._rd)
        if h[30] & 0x10000:   # m249: per screen: the picture without 3D, the 3D-visible mask, line flags (menus with 3D on engine A)
            lay = []
            for e in range(2):
                if self._rd(1)[0]:
                    u = np.frombuffer(self._rd(192 * 256 * 3), np.uint8).reshape(192, 256, 3); m = np.frombuffer(self._rd(192 * 256), np.uint8).reshape(192, 256); ln = np.frombuffer(self._rd(192), np.uint8)
                    lay.append((u, m, ln))
                else: lay.append(None)
            out['lay'] = lay
        if h[30] & 0x20000:   # m294: per screen: the picture at art width (192 x 340, Colors screens the game squeezes), line flags
            art = []
            for e in range(2):
                if self._rd(1)[0]:
                    aw = struct.unpack('<H', self._rd(2))[0]; ovf = struct.unpack('<I', self._rd(4))[0]; u = np.frombuffer(self._rd(192 * aw * 3), np.uint8).reshape(192, aw, 3); m = np.frombuffer(self._rd(192 * aw), np.uint8).reshape(192, aw);   # m308: + u16 width
                    ln = np.frombuffer(self._rd(192), np.uint8)
                    und = np.frombuffer(self._rd(192 * aw * 3), np.uint8).reshape(192, aw, 3) if self._rd(1)[0] else None   # m298: under the 3D
                    art.append((u, ln, m, und, ovf))
                else: art.append(None)
            out['art'] = art
        if h[30] & 16:  # m142: HUD-free sprite capture (centre worker, SR_CAP_NOHUD)
            for e in range(2):
                n = struct.unpack('<I', self._rd(4))[0]
                out[(e, 'objnh')] = np.frombuffer(self._rd(n * 8), np.uint32).reshape(-1, 2) if n else np.zeros((0, 2), np.uint32)
        return out
    def close(self):
        try: self.p.stdin.write(struct.pack('<I', 0x80000000)); self.p.stdin.flush(); self.p.wait(timeout=3)
        except Exception: self.p.kill()
        shutil.rmtree(self.tmp, True)   # worker scratch (was leaked: ~151 MB per worker)
