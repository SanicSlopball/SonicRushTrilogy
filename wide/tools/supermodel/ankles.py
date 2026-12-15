"""Ankle joints for the Super models (m175). The extra-stage Super models have no ankle joints: their shoes hang from the knees, and are
modelled pointing down (the flying pose of the boss fight). The stage skeleton has the ankles (and the stage animations move them). Each
Super shoe is moved into its stage ankle's space in the stage shoe's pose (a pitch about the ankle + an offset, fitted to the stage
shoe's own vertices), bound to a new matrix-stack slot computed from the stage ankle joint, so the feet bend and stand like the normal
model's. The shoe's normals turn with it. Vertices are rewritten as absolute VTX_16."""
import struct, numpy as np
import nsbmd as N
LAST = None
from vtx import s16, s10

def sim(cmds):
    """SBC walk: for each shape draw, (shape, material, slot->node map, current node)."""
    s2n = {}; cur = None; mat = None; out = []
    for i, c, b in cmds:
        if c in (0x06, 0x26, 0x46, 0x66):
            cur = b[1]
            if c in (0x26, 0x66): s2n[b[4]] = b[1]
        elif c == 0x03: cur = s2n.get(b[1])
        elif c in (0x04, 0x24, 0x44): mat = b[1]
        elif c == 0x05: out.append((b[1], mat, dict(s2n), cur))
    return out

def decode(dl):
    """-> list of [cmd, params, slot (current restore, None before the first), absolute xyz for vertices]"""
    out = []; cur = None; x = y = z = 0
    for c, ps in N.dl_parse(dl):
        e = [c, list(ps), None, None]
        if c == 0x14: cur = ps[0] & 31
        if c == 0x23: x, y, z = s16(ps[0]), s16(ps[0] >> 16), s16(ps[1])
        elif c == 0x24: x, y, z = s10(ps[0]) << 6, s10(ps[0] >> 10) << 6, s10(ps[0] >> 20) << 6
        elif c == 0x25: x, y = s16(ps[0]), s16(ps[0] >> 16)
        elif c == 0x26: x, z = s16(ps[0]), s16(ps[0] >> 16)
        elif c == 0x27: y, z = s16(ps[0]), s16(ps[0] >> 16)
        elif c == 0x28: x += s10(ps[0]); y += s10(ps[0] >> 10); z += s10(ps[0] >> 20)
        if c in (0x23, 0x24, 0x25, 0x26, 0x27, 0x28): e[3] = (x, y, z)
        e[2] = cur; out.append(e)
    return out

def pack(cmds):
    cmds = [c for c in cmds if c[0] != 0x00]
    # (m176) absolute vertices within reach of the previous one as VTX_DIFF (4 bytes instead of 8): the last-vertex register is not
    # touched by matrix restores, only by vertex commands
    last = None; out = []
    for c in cmds:
        if c[0] == 0x23:
            p = c[1]; v = (s16(p[0]), s16(p[0] >> 16), s16(p[1]))
            if last is not None and all(-512 <= v[k] - last[k] < 512 for k in range(3)):
                d = [v[k] - last[k] for k in range(3)]
                c = [0x28, [(d[0] & 1023) | ((d[1] & 1023) << 10) | ((d[2] & 1023) << 20)]]
            last = v
        elif c[0] in (0x24, 0x25, 0x26, 0x27, 0x28): last = None   # (not produced by the rewrites; be safe)
        out.append(c)
    cmds = out
    b = bytearray()
    for k in range(0, len(cmds), 4):
        grp = cmds[k:k + 4]; ids = [g[0] for g in grp] + [0] * (4 - len(grp))
        b += bytes(ids)
        for g in grp: b += b''.join(struct.pack('<I', p & 0xFFFFFFFF) for p in g[1])
    return bytes(b)

def rot(th):
    t = np.radians(th); return np.array([[1, 0, 0], [0, np.cos(t), -np.sin(t)], [0, np.sin(t), np.cos(t)]])

def foot_groups(model, names, side, want_ankle):
    """Vertices (in their joint's space, units) of the foot-material shapes bound to the given side's knee / ankle."""
    nn = [n['name'] for n in model.nodes]; tgt = nn.index(('ankle_' if want_ankle else 'knee_') + side)
    pts = []
    for shp, mat, s2n, cur in sim(model.sbc_cmds):
        if 'foot' not in model.mats[mat]['name']: continue
        for c, ps, sl, v in decode(model.shps[shp]['dl']):
            node = cur if sl is None else s2n.get(sl)
            if v is not None and node == tgt: pts.append(v)
    return np.array(pts, float) / 4096

def fit(E0, S):
    def ch(P):
        d = np.sqrt(((P[:, None, :] - S[None, :, :]) ** 2).sum(-1)); return d.min(1).mean() + d.min(0).mean()
    best = None
    for th in range(-180, 180, 3):
        P = E0 @ rot(th).T
        for dy in np.arange(-1, 1.01, 0.1):
            for dz in np.arange(-1, 1.01, 0.1):
                c = ch(P + [0, dy, dz])
                if best is None or c < best[0]: best = (c, th, dy, dz)
    c, th0, dy0, dz0 = best
    for th in np.arange(th0 - 3, th0 + 3.01, 0.5):
        P = E0 @ rot(th).T
        for dy in np.arange(dy0 - 0.1, dy0 + 0.101, 0.02):
            for dz in np.arange(dz0 - 0.1, dz0 + 0.101, 0.02):
                c = ch(P + [0, dy, dz])
                if c < best[0]: best = (c, th, dy, dz)
    c, th, dy, dz = best
    P = E0 @ rot(th).T + [0, dy, dz]
    dy += S[:, 1].min() - P[:, 1].min()                       # soles on the stage soles (the ground)
    return th, dy, dz, c

def add_ankles(em, sm, sbc_remapped, nmap):
    """Returns (new SBC, {shape index: new DL bytes}, report). nmap: ex node -> stage node."""
    en = [n['name'] for n in em.nodes]; sn = [n['name'] for n in sm.nodes]
    draws = sim(em.sbc_cmds)
    knee_slot = {}
    for i, c, b in em.sbc_cmds:
        if c in (0x26, 0x66) and en[b[1]] in ('knee_l', 'knee_r'): knee_slot[en[b[1]][-1]] = b[4]
    free = em.firstUnusedMtx; new_slot = {'l': free, 'r': free + 1}
    A = {s: np.array(sm.nodes[sn.index('ankle_' + s)]['t'], float) / 4096 for s in 'lr'}
    E0 = foot_groups(em, None, 'l', False) - A['l']; S = foot_groups(sm, None, 'l', True)
    th, dy, dz, err = fit(E0, S)
    R = rot(th); T = np.array([0, dy, dz])
    global LAST; LAST = dict(R=R, T=T, A=A['l'])
    rep = 'shoe pose: pitch %.1f deg, offset (%.2f, %.2f), fit %.3f, slots %s' % (th, dy, dz, err, new_slot)
    newdl = {}
    for shp, mat, s2n, cur in draws:
        if 'foot' not in em.mats[mat]['name']: continue
        side_of = lambda node: en[node][-1] if node is not None and en[node] in ('knee_l', 'knee_r') else None
        cmds = decode(em.shps[shp]['dl']); out = []
        cs = side_of(cur)
        if cs and any(e[2] is None and e[3] is not None for e in cmds): out.append([0x14, [new_slot[cs]]])
        for c, ps, sl, v in cmds:
            side = side_of(cur if sl is None else s2n.get(sl))
            if c == 0x14:
                out.append([0x14, [new_slot[side]] if side else ps]); continue
            if c == 0x21 and side:
                n = np.array([s10(ps[0]), s10(ps[0] >> 10), s10(ps[0] >> 20)], float) @ R.T
                n = np.clip(np.round(n), -511, 511).astype(int)
                out.append([0x21, [(n[0] & 1023) | ((n[1] & 1023) << 10) | ((n[2] & 1023) << 20)]]); continue
            if v is not None:
                p = np.array(v, float)
                if side: p = ((p / 4096 - A[side]) @ R.T + T) * 4096
                q = [int(round(t)) for t in p]
                assert all(-32768 <= t < 32768 for t in q)
                out.append([0x23, [(q[0] & 0xFFFF) | ((q[1] & 0xFFFF) << 16), q[2] & 0xFFFF]]); continue
            out.append([c, ps])
        newdl[shp] = pack(out)
    # SBC: after each knee's description, the ankle (stage joint) into its new slot, then the knee's matrix back as the current one
    out = bytearray()
    for i, c, b in N.sbc_parse(sbc_remapped):
        out += b
        if c in (0x26, 0x66) and b[1] in (sn.index('knee_l'), sn.index('knee_r')):
            s = sn[b[1]][-1]
            out += bytes([0x26, sn.index('ankle_' + s), b[1], 0, new_slot[s], 0x03, b[4]])
    return bytes(out), newdl, rep, free + 2
