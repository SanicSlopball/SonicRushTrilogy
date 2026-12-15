"""animtool.py (m176): NNS joint animation (BCA) reader / writer for the float loops.
Reader: per joint, per frame translation and rotation (row form, as NNS: v' = v . R + T). Writer: a standalone animation with one
sample per frame (translations fx32, rotations in a 5-value table)."""
import struct, numpy as np
from floatanim import anims, tag_len, _rot

def _info(v):
    step = {0: 1, 1: 2, 2: 4, 3: 4}[(v >> 30) & 3]; fx16 = bool((v >> 29) & 1); last = (v >> 16) & 0x1FFF
    return step, fx16, last

def _sample_index(f, step, last):
    """(i0, i1, t): the two samples around frame f and the weight of the second."""
    if f <= last:
        i0 = f // step; r = f % step
        return i0, i0 + (1 if r else 0), r / step
    return last // step + (f - last), last // step + (f - last), 0.0

class Anim:
    def __init__(self, path, name):
        d = open(path, 'rb').read(); A, _ = anims(d); a = A[name]; self.d = d; self.a = a
        self.nf, self.nn, fl, self.r3, self.r5 = struct.unpack_from('<HHIII', d, a + 4)
        self.tags = [struct.unpack_from('<H', d, a + 20 + 2 * k)[0] for k in range(self.nn)]
    def u32(self, o): return struct.unpack_from('<I', self.d, self.a + o)[0]
    def rot(self, idx): return _rot(self.d, self.a, self.r3, self.r5, idx)
    def joint(self, k):
        """-> (node id, Ts [nf x 3] or None (identity / base), Rs [nf x 3 x 3] or None, flags)"""
        t = self.tags[k]; tw = self.u32(t); node = tw >> 24; p = t + 4; nf = self.nf
        if tw & 1: return node, None, None, tw
        Ts = None
        if not (tw & 6):
            Ts = np.zeros((nf, 3))
            for ax, b in enumerate((8, 0x10, 0x20)):
                if tw & b: v = self.u32(p); p += 4; Ts[:, ax] = (v - (1 << 32) if v & 0x80000000 else v) / 4096
                else:
                    info, off = self.u32(p), self.u32(p + 4); p += 8; step, fx16, last = _info(info)
                    def val(i):
                        if fx16: return struct.unpack_from('<h', self.d, self.a + off + 2 * i)[0] / 4096
                        return struct.unpack_from('<i', self.d, self.a + off + 4 * i)[0] / 4096
                    for f in range(nf):
                        i0, i1, w = _sample_index(f, step, last); Ts[f, ax] = val(i0) * (1 - w) + val(i1) * w
        Rs = None
        if not (tw & 0xC0):
            if tw & 0x100: R = self.rot(self.u32(p) & 0xFFFF); p += 4; Rs = np.repeat(R[None], nf, 0)
            else:
                info, off = self.u32(p), self.u32(p + 4); p += 8; step, fx16, last = _info(info)
                Rs = np.zeros((nf, 3, 3))
                for f in range(nf):
                    i0, i1, w = _sample_index(f, step, last)
                    R0 = self.rot(struct.unpack_from('<H', self.d, self.a + off + 2 * i0)[0])
                    R1 = self.rot(struct.unpack_from('<H', self.d, self.a + off + 2 * i1)[0])
                    M = R0 * (1 - w) + R1 * w; U, _, Vt = np.linalg.svd(M); Rs[f] = U @ Vt
        return node, Ts, Rs, tw

def write(nf, joints):
    """joints: list per joint index (joint id = index) of (Ts [nf x 3] or None (rest), Rs [nf x 3 x 3] or None (identity)).
    Constant tracks are written as constants."""
    hdr = 20 + 2 * len(joints); hdr += (-hdr) % 4
    blocks = []; data = bytearray(); rots = []; rot_ix = {}
    def rot_index(R):
        r0 = R[0]; r1 = R[1]
        v = [int(round(x * 4096)) for x in (r0[0], r0[1], r0[2], r1[0], r1[1])]
        v = [max(-4096, min(4095, x)) for x in v]
        u = max(0, min(32767, int(round((1.0 - abs(R[1][2])) * 32768))))   # sixth value: 1 - |value| in 15 bits over the five words' low 3 bits,
        u = (u & ~1) | (1 if R[1][2] < 0 else 0)                              # the sign in the last bit
        key = tuple(v) + (u,)
        if key not in rot_ix:
            zq = u
            words = [(((x << 3) & 0xFFF8) | ((zq >> (12 - 3 * k)) & 7)) for k, x in enumerate(v)]
            rot_ix[key] = len(rots); rots.append(struct.pack('<5H', *words))
        return rot_ix[key]
    for k, (Ts, Rs) in enumerate(joints):
        w = []
        if Ts is None: fl = 0x6        # identity T / base T: model's rest translation
        else: fl = 0
        if Rs is None: fl |= 0x40
        fl |= 0x200 | 0x3800           # scale one
        tdat = []
        if Ts is not None:
            for ax, b in enumerate((8, 0x10, 0x20)):
                col = Ts[:, ax]
                if np.ptp(col) < 1e-4: fl |= b; tdat.append(('c', int(round(col[0] * 4096))))
                else: tdat.append(('a', [int(round(x * 4096)) for x in col]))
        rdat = None
        if Rs is not None:
            idx = [rot_index(R) for R in Rs]
            if len(set(idx)) == 1: fl |= 0x100; rdat = ('c', idx[0])
            else: rdat = ('a', idx)
        blocks.append((k, fl, tdat, rdat))
    # layout: header, tag offsets, tag blocks, data arrays, rotation table
    tagsz = sum(4 + sum(4 if t[0] == 'c' else 8 for t in td) + (0 if rd is None else (4 if rd[0] == 'c' else 8)) for k, fl, td, rd in blocks)
    base_data = hdr + tagsz
    out_tags = bytearray(); offs = []
    darr = bytearray()
    for k, fl, td, rd in blocks:
        offs.append(hdr + len(out_tags))
        out_tags += struct.pack('<I', (k << 24) | fl)
        for t in td:
            if t[0] == 'c': out_tags += struct.pack('<i', t[1])
            else:
                o = base_data + len(darr); darr += b''.join(struct.pack('<i', x) for x in t[1])
                out_tags += struct.pack('<II', (nf - 1) << 16, o)
        if rd is not None:
            if rd[0] == 'c': out_tags += struct.pack('<I', rd[1])
            else:
                o = base_data + len(darr); darr += b''.join(struct.pack('<H', x) for x in rd[1]); darr += bytes((-len(darr)) % 4)
                out_tags += struct.pack('<II', (nf - 1) << 16, o)
    r5 = base_data + len(darr)
    out = bytearray(b'J\x00AC') + struct.pack('<HHIII', nf, len(joints), 0, r5, r5)
    for o in offs: out += struct.pack('<H', o)
    out += bytes(hdr - len(out)); out += out_tags; out += darr; assert len(out) == r5
    out += b''.join(rots)
    assert len(out) < 0x10000, len(out)
    return bytes(out)

def local_mats(an, model, transpose=False):
    """per frame, per model joint: 4x4 row-form local matrices from the animation (joints without a track: the model's rest)."""
    from rest import node_local
    nn = len(model.nodes); nf = an.nf
    L = np.repeat(np.stack([node_local(model.nodes[k]) for k in range(nn)])[None], nf, 0)
    for k in range(an.nn):
        node, Ts, Rs, tw = an.joint(k)
        if node >= nn: continue
        rest = node_local(model.nodes[node])
        for f in range(nf):
            M = np.eye(4)
            if tw & 1: L[f, node] = M; continue
            R = (Rs[f].T if transpose else Rs[f]) if Rs is not None else (rest[:3, :3] if tw & 0x80 else np.eye(3))
            T = Ts[f] if Ts is not None else (rest[3, :3] if tw & 0x4 else np.zeros(3))
            M[:3, :3] = R; M[3, :3] = T; L[f, node] = M
    return L

def world_mats(L, par):
    nf, nn = L.shape[:2]; W = np.zeros_like(L)
    order = []
    def dep(k):
        p = par.get(k, k); return 0 if p == k else 1 + dep(p)
    for k in sorted(range(nn), key=dep):
        p = par.get(k, k)
        W[:, k] = L[:, k] if p == k else np.einsum('fij,fjk->fik', L[:, k], W[:, p])
    return W
