"""Minimal NITRO model (BMD0 / MDL0 / TEX0) reader for the Super-model swap (m174).
Parses models: info, nodes (SRT), SBC, materials, shapes (display lists), envelope matrices; TEX0 texture / palette dictionaries."""
import struct

def u8(d, o): return d[o]
def u16(d, o): return struct.unpack_from('<H', d, o)[0]
def s16(d, o): return struct.unpack_from('<h', d, o)[0]
def u32(d, o): return struct.unpack_from('<I', d, o)[0]
def s32(d, o): return struct.unpack_from('<i', d, o)[0]

def read_dict(d, o):
    """NNSG3dResDict at o: returns list of (name, entry_bytes_offset), dict size."""
    num = d[o + 1]; size = u16(d, o + 2)
    data = o + u16(d, o + 6)                          # entry block (after the patricia tree)
    unit = u16(d, data); ofs_name = u16(d, data + 2)
    out = []
    for i in range(num):
        eo = data + 4 + unit * i
        no = data + ofs_name + 16 * i
        name = d[no:no + 16].split(b'\0')[0].decode('latin1')
        out.append((name, eo))
    return out, size

SBC_LEN = {0x00: 1, 0x01: 1, 0x02: 3, 0x03: 2, 0x04: 2, 0x24: 2, 0x44: 2, 0x05: 2, 0x06: 4, 0x26: 5, 0x46: 5, 0x66: 6,
           0x07: 2, 0x27: 3, 0x47: 3, 0x67: 4, 0x08: 2, 0x28: 3, 0x48: 3, 0x68: 4, 0x0a: 9, 0x0b: 1, 0x2b: 1, 0x0c: 3, 0x0d: 3}

def sbc_parse(b):
    out = []; i = 0
    while i < len(b):
        c = b[i]
        if c == 0x09:
            n = b[i + 2]; L = 3 + 3 * n
        else:
            L = SBC_LEN.get(c)
            if L is None: out.append((i, c, bytes(b[i:]))); break
        out.append((i, c, bytes(b[i:i + L]))); i += L
        if c == 0x01: break
    return out

def fx(v): return v / 4096.0

class Model:
    pass

def parse_node(d, o):
    flag = u16(d, o); m00 = s16(d, o + 2); p = o + 4
    nd = {'flag': flag, 'm00': m00, 'ofs': o}
    if not (flag & 1): nd['t'] = [s32(d, p), s32(d, p + 4), s32(d, p + 8)]; p += 12
    if not (flag & 2):
        if flag & 8: nd['pivot'] = [s16(d, p), s16(d, p + 2)]; p += 4
        else: nd['rot'] = [s16(d, p + 2 * k) for k in range(8)]; p += 16
    if not (flag & 4): nd['s'] = [s32(d, p + 4 * k) for k in range(6)]; p += 24
    nd['end'] = p
    return nd

def parse_model(d, mo, name):
    m = Model(); m.name = name; m.ofs = mo
    m.size, m.ofsSbc, m.ofsMat, m.ofsShp, m.ofsEvp = struct.unpack_from('<5I', d, mo)
    io = mo + 20
    (m.sbcType, m.scalingRule, m.texMtxMode, m.numNode, m.numMat, m.numShp, m.firstUnusedMtx, _d) = struct.unpack_from('<8B', d, io)
    m.posScale, m.invPosScale = s32(d, io + 8), s32(d, io + 12)
    m.info_ofs = io
    no = io + 44                                         # NNSG3dResNodeInfo (dict)
    ents, _ = read_dict(d, no)
    m.nodes = []
    for nm, eo in ents:
        off = u32(d, eo)
        nd = parse_node(d, no + off); nd['name'] = nm; m.nodes.append(nd)
    m.node_dict_ofs = no
    m.sbc = d[mo + m.ofsSbc: mo + (m.ofsMat if m.ofsSbc < m.ofsMat else m.size)]   # (m175: the Super models carry their SBC after the data)
    m.sbc_cmds = sbc_parse(m.sbc)
    # materials
    mto = mo + m.ofsMat; m.mat_ofs = mto
    ofsTex, ofsPl = u16(d, mto), u16(d, mto + 2)
    ents, _ = read_dict(d, mto + 4)
    m.mats = []
    for nm, eo in ents:
        off = u32(d, eo); a = mto + off
        mat = {'name': nm, 'ofs': a, 'tag': u16(d, a), 'size': u16(d, a + 2), 'diffAmb': u32(d, a + 4), 'specEmi': u32(d, a + 8),
               'polyAttr': u32(d, a + 12), 'polyAttrMask': u32(d, a + 16), 'texImage': u32(d, a + 20), 'texImageMask': u32(d, a + 24),
               'plttBase': u16(d, a + 28), 'flag': u16(d, a + 30), 'w': u16(d, a + 32), 'h': u16(d, a + 34)}
        m.mats.append(mat)
    m.tex2mat = []; m.pl2mat = []
    for tgt, ofs in ((m.tex2mat, ofsTex), (m.pl2mat, ofsPl)):
        ents, _ = read_dict(d, mto + ofs)
        for nm, eo in ents:
            v = u32(d, eo); lo = v & 0xFFFF; num = (v >> 16) & 0xFF; bound = v >> 24
            tgt.append((nm, [d[mto + lo + k] for k in range(num)], eo))
    # shapes
    so = mo + m.ofsShp; m.shp_ofs = so
    ents, _ = read_dict(d, so)
    m.shps = []
    for nm, eo in ents:
        off = u32(d, eo); a = so + off
        tag, size, flag, ofsDL, sizeDL = struct.unpack_from('<HHIII', d, a)
        m.shps.append({'name': nm, 'ofs': a, 'flag': flag, 'dl': d[a + ofsDL: a + ofsDL + sizeDL], 'dl_ofs': a + ofsDL, 'size': size})
    # envelope matrices (one per node, when present)
    m.evp = None
    if m.ofsEvp and m.ofsEvp < m.size:
        eo = mo + m.ofsEvp; m.evp = []
        for k in range(m.numNode):
            a = eo + k * (12 * 4 + 9 * 4)
            if a + 84 > mo + m.size: break
            m.evp.append(([s32(d, a + 4 * j) for j in range(12)], [s32(d, a + 48 + 4 * j) for j in range(9)]))
    return m

GX_PARAMS = {0x00: 0, 0x10: 1, 0x11: 0, 0x12: 1, 0x13: 1, 0x14: 1, 0x15: 0, 0x16: 16, 0x17: 12, 0x18: 16, 0x19: 12, 0x1a: 9, 0x1b: 3, 0x1c: 3,
             0x20: 1, 0x21: 1, 0x22: 1, 0x23: 2, 0x24: 1, 0x25: 1, 0x26: 1, 0x27: 1, 0x28: 1, 0x29: 1, 0x2a: 1, 0x2b: 1,
             0x30: 1, 0x31: 1, 0x32: 1, 0x33: 1, 0x34: 32, 0x40: 1, 0x41: 0, 0x50: 1, 0x60: 1, 0x70: 3, 0x71: 2, 0x72: 1}

def dl_parse(b):
    """Packed GX display list -> list of (cmd, [params])."""
    out = []; i = 0
    while i + 4 <= len(b):
        cmds = list(b[i:i + 4]); i += 4
        for c in cmds:
            n = GX_PARAMS.get(c, 0)
            ps = list(struct.unpack_from('<%dI' % n, b, i)) if n else []
            i += 4 * n
            out.append((c, ps))
    return out

class File:
    def __init__(self, data):
        d = bytearray(data); self.d = d
        assert d[:4] == b'BMD0'
        nblk = u16(d, 14)
        self.blocks = {}
        for k in range(nblk):
            bo = u32(d, 16 + 4 * k); self.blocks[bytes(d[bo:bo + 4])] = bo
        mo = self.blocks[b'MDL0']
        ents, _ = read_dict(d, mo + 8)
        self.models = [parse_model(d, mo + u32(d, eo), nm) for nm, eo in ents]
        self.tex = None
        if b'TEX0' in self.blocks: self.tex = parse_tex0(d, self.blocks[b'TEX0'])

def parse_tex0(d, to):
    t = {'ofs': to}
    t['texDataSize'] = u16(d, to + 12) << 3; t['texDictOfs'] = u16(d, to + 14); t['texDataOfs'] = u32(d, to + 20)
    t['cmpSize'] = u16(d, to + 28) << 3; t['cmpDictOfs'] = u16(d, to + 30); t['cmpDataOfs'] = u32(d, to + 36); t['cmpIdxOfs'] = u32(d, to + 40)
    t['plSize'] = u16(d, to + 48) << 3; t['plDictOfs'] = u32(d, to + 52); t['plDataOfs'] = u32(d, to + 56)
    ents, _ = read_dict(d, to + t['texDictOfs'])
    t['texs'] = [(nm, u32(d, eo), u32(d, eo + 4), eo) for nm, eo in ents]
    ents, _ = read_dict(d, to + t['plDictOfs'])
    t['pls'] = [(nm, u16(d, eo), u16(d, eo + 2), eo) for nm, eo in ents]
    return t
