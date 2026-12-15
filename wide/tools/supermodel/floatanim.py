"""Floating top-speed animation for the Super models (m175): the boss-fight flight loop (ex_son_fw / ex_blz_fw, extra/ex.bb) rewritten
for the stage skeleton: tracks renumbered to the stage joints (the stage animation object maps joint i to track i), the hip placed at
the stage hip height plus a small lift (the boss loop has the hip at the origin), the ankles (absent in the Super models) held in the
Super shoes' modelled pose (pointed toes), Blaze's tail joints dropped (her stage tail is its own model)."""
import struct, numpy as np
import nsbmd as N

def anims(d):
    B = struct.unpack_from('<I', d, 16)[0]; ents, _ = N.read_dict(d, B + 8)
    return {nm: B + struct.unpack_from('<I', d, eo)[0] for nm, eo in ents}, B

def tag_len(t):
    n = 1
    if not (t & 1):
        if not (t & 6): n += sum(1 if t & b else 2 for b in (8, 0x10, 0x20))
        if not (t & 0xC0): n += 1 if t & 0x100 else 2
        if not (t & 0x600): n += sum(2 for b in (0x800, 0x1000, 0x2000))
    return n

def build(ex_bca, name, ex_nodes, st_nodes, hip_y, lift, ankle_R, ankle_T, ankle_A, pointed=True, body='hip', alias=None):
    d = open(ex_bca, 'rb').read(); A, B = anims(d); a = A[name]
    src = bytearray(d[a:])   # (track data and rotation tables of all the file's loops are shared, after the headers: offsets are from a)
    nf, nn, fl, r3, r5 = struct.unpack_from('<HHIII', src, 4)
    tags = [struct.unpack_from('<H', src, 20 + 2 * k)[0] for k in range(nn)]
    blocks = {}
    for k, t in enumerate(tags):
        tw = struct.unpack_from('<I', src, t)[0]; L = tag_len(tw)
        blocks[ex_nodes[k]] = [struct.unpack_from('<I', src, t + 4 * j)[0] for j in range(L)]
    # (m176) only what this loop uses of the file's shared data: its tracks and the rotation entries they name (keeps tag offsets < 64 KB)
    def _used_end():
        end = 0; lo = 1 << 30; m3 = -1; m5 = -1
        def cnt(info):
            step = {0: 1, 1: 2, 2: 4, 3: 4}[(info >> 30) & 3]; last = (info >> 16) & 0x1FFF
            return last // step + 1 + max(0, nf - 1 - last)
        def ridx(i):
            nonlocal m3, m5
            if i & 0x8000: m3 = max(m3, i & 0x7FFF)
            else: m5 = max(m5, i)
        for t in tags:
            w = blocks_by_t[t]; tw = w[0]; p = 1
            if tw & 1: continue
            if not (tw & 6):
                for b in (8, 0x10, 0x20):
                    if tw & b: p += 1
                    else:
                        info, off = w[p], w[p + 1]; p += 2
                        end = max(end, off + cnt(info) * (2 if (info >> 29) & 1 else 4)); lo = min(lo, off)
            if not (tw & 0xC0):
                if tw & 0x100: ridx(w[p] & 0xFFFF); p += 1
                else:
                    info, off = w[p], w[p + 1]; p += 2; n = cnt(info)
                    for j in range(n): ridx(struct.unpack_from('<H', src, off + 2 * j)[0])
                    end = max(end, off + 2 * n); lo = min(lo, off)
            if not (tw & 0x600):
                for b in (0x800, 0x1000, 0x2000):
                    if tw & b: p += 2
                    else:
                        info, off = w[p], w[p + 1]; p += 2
                        end = max(end, off + cnt(info) * (4 if (info >> 29) & 1 else 8)); lo = min(lo, off)
        if m3 >= 0: end = max(end, r3 + 6 * (m3 + 1)); lo = min(lo, r3)
        if m5 >= 0: end = max(end, r5 + 10 * (m5 + 1)); lo = min(lo, r5)
        return lo, end
    blocks_by_t = {t: [struct.unpack_from('<I', src, t + 4 * j)[0] for j in range(tag_len(struct.unpack_from('<I', src, t)[0]))] for t in tags}
    lo, ue = _used_end(); ue += (-ue) % 4; lo -= lo % 4
    if lo >= 1 << 30: lo = ue = max(tags) + 64
    # relocation: [header + tag offsets][new tag blocks][the used data, moved down] - offsets into the data are shifted by `sh`
    relocate = True
    n3 = (r5 - r3) // 6 if r5 > r3 else 0; ank_idx = n3; new_r3 = r3
    out = bytearray(src[:20]); struct.pack_into('<HHI', out, 4, nf, len(st_nodes), fl)
    ws = []
    for k, nm in enumerate(st_nodes):
        exn = nm if nm in blocks else (alias or {}).get(nm)
        if k == 0 and exn not in blocks: exn = ex_nodes[0]
        if nm.startswith('ankle_') and ankle_R is not None and exn not in blocks:
            Rinv = np.array(ankle_R).T; tr = np.array(ankle_A) - Rinv @ np.array(ankle_T)
            if pointed:
                w = [(k << 24) | 0x3B38] + [int(round(v * 4096)) & 0xFFFFFFFF for v in tr] + [0x8000 | ank_idx]
            else:
                w = [(k << 24) | 0x3B78] + [int(round(v * 4096)) & 0xFFFFFFFF for v in ankle_A]
        elif nm == body and exn in blocks:
            w0 = blocks[exn]; tw = w0[0]
            rest = w0[1:]
            tx = tz = 0
            if not (tw & 1) and not (tw & 6):
                if (tw & 0x38) == 0x38: tx, tz = rest[0], rest[2]                  # (keep the loop's own constant x / z)
                rest = rest[sum(1 if tw & b else 2 for b in (8, 0x10, 0x20)):]   # drop the loop's own T
            w = [(k << 24) | ((tw & 0xFFFFFF) & ~0x7 | 0x38)] + [tx, int(round((hip_y + lift) * 4096)) & 0xFFFFFFFF, tz] + rest
        else:
            src_nm = exn if exn in blocks else None
            if src_nm is None and k == len(st_nodes) - 1: src_nm = ex_nodes[-1]
            if src_nm is None: w = [(k << 24) | 0x3B7B]        # (no Super joint: nothing of the Super model hangs on it)
            else: w0 = blocks[src_nm]; w = [(k << 24) | (w0[0] & 0xFFFFFF)] + w0[1:]
        ws.append(w)
    hdr_end = 20 + 2 * len(st_nodes); hdr_end += (-hdr_end) % 4
    need = sum(4 * len(w) for w in ws)
    base = hdr_end + need; base += (-base) % 4; sh = base - lo
    def fix(w):   # shift the data offsets of animated tracks
        tw = w[0]; w = list(w); p = 1
        if tw & 1: return w
        if not (tw & 6):
            for b in (8, 0x10, 0x20):
                if tw & b: p += 1
                else: w[p + 1] += sh; p += 2
        if not (tw & 0xC0):
            if tw & 0x100: p += 1
            else: w[p + 1] += sh; p += 2
        if not (tw & 0x600):
            for b in (0x800, 0x1000, 0x2000):
                if tw & b: p += 2
                else: w[p + 1] += sh; p += 2
        return w
    ws = [fix(w) for w in ws]
    out = bytearray(out[:20]) + bytes(base - 20) + src[lo:ue]
    struct.pack_into('<I', out, 12, (new_r3 if new_r3 != r3 else r3) + sh); struct.pack_into('<I', out, 16, r5 + sh)
    if pointed:   # (the ankle pose entry was appended to the table copy; keep it reachable: the copy goes after the data)
        while len(out) % 4: out += b'\0'
        nr3 = len(out); out += src[r3:r3 + 6 * n3]
        Rr = ankle_R; a_, b_ = Rr[1][1], Rr[1][2]; c_, d_ = Rr[2][1], Rr[2][2]
        sel = 0 | (0x20 if abs(c_ + b_) < 1e-6 else 0) | (0x40 if abs(d_ + a_) < 1e-6 else 0)
        out += struct.pack('<Hhh', sel, int(round(a_ * 4096)), int(round(b_ * 4096)))
        struct.pack_into('<I', out, 12, nr3)
    toff = []; pos = hdr_end
    for w in ws:
        toff.append(pos); struct.pack_into('<%dI' % len(w), out, pos, *[v & 0xFFFFFFFF for v in w]); pos += 4 * len(w)
    assert max(toff) < 0x10000
    for k, o in enumerate(toff): struct.pack_into('<H', out, 20 + 2 * k, o)
    return bytes(out), nf

def _rot(d, a, r3, r5, idx):
    """NNS joint rotation (row form) from a rotation index: bit 15 = pivot form (rot3), else the 5-value form (rot5)."""
    if idx & 0x8000:
        sel, A, B = struct.unpack_from('<Hhh', d, a + r3 + 6 * (idx & 0x7FFF)); A /= 4096; B /= 4096
        piv = sel & 15; one = -1.0 if sel & 0x10 else 1.0; C = -B if sel & 0x20 else B; D = -A if sel & 0x40 else A
        rows = [[0, 0, 0] for _ in range(3)]
        rr = [k for k in range(3) if k != piv // 3]; cc = [k for k in range(3) if k != piv % 3]
        rows[piv // 3][piv % 3] = one
        rows[rr[0]][cc[0]] = A; rows[rr[0]][cc[1]] = B; rows[rr[1]][cc[0]] = C; rows[rr[1]][cc[1]] = D
        return np.array(rows, float)
    v = struct.unpack_from('<5H', d, a + r5 + 10 * idx)
    xs = [((x if x < 0x8000 else x - 0x10000) >> 3) / 4096 for x in v]
    q = 0
    for x in v: q = (q << 3) | (x & 7)
    z = (1.0 - q / 32768.0) * (-1 if q & 1 else 1)   # (m176: the sixth value (row 1, third): 15 bits over the five words' low 3 bits, first word highest, = 1 - |value|, sign in the last bit)
    r0 = np.array(xs[0:3]); r1 = np.array([xs[3], xs[4], z])
    return np.array([r0, r1, np.cross(r0, r1)])

def pose0(ex_bca, name, node):
    """Frame-0 (row-form rotation, translation) of one joint of a loop."""
    d = open(ex_bca, 'rb').read(); A, _ = anims(d); a = A[name]
    nf, nn, fl, r3, r5 = struct.unpack_from('<HHIII', d, a + 4)
    t = struct.unpack_from('<H', d, a + 20 + 2 * node)[0]; w = [struct.unpack_from('<I', d, a + t + 4 * j)[0] for j in range(tag_len(struct.unpack_from('<I', d, a + t)[0]))]
    tw = w[0]; p = 1; T = np.zeros(3); R = np.eye(3)
    if not (tw & 1) and not (tw & 6):
        for k, b in enumerate((8, 0x10, 0x20)):
            if tw & b: v = w[p]; p += 1; T[k] = (v - (1 << 32) if v & 0x80000000 else v) / 4096
            else: raise SystemExit('animated T not handled')
    if not (tw & 1) and not (tw & 0xC0):
        if tw & 0x100: R = _rot(d, a, r3, r5, w[p] & 0xFFFF); p += 1
        else: R = _rot(d, a, r3, r5, struct.unpack_from('<H', d, a + w[p + 1])[0]); p += 2
    return R, T
