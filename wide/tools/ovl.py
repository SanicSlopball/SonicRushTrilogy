import struct, sys
rom = open(sys.argv[1], 'rb').read(); ram = open(sys.argv[2], 'rb').read()
ovt_off, ovt_sz = struct.unpack_from('<II', rom, 0x50); fat_off, = struct.unpack_from('<I', rom, 0x48)
for i in range(ovt_sz // 32):
    oid, addr, sz, bss, s0, s1, fid, fl = struct.unpack_from('<8I', rom, ovt_off + 32 * i)
    st, en = struct.unpack_from('<II', rom, fat_off + 8 * fid)
    data = rom[st:en]; comp = fl >> 24 & 1
    if addr <= int(sys.argv[3], 16) < addr + sz + bss:
        o = addr - 0x02000000; m = sum(1 for k in range(0, min(len(data), sz), 4) if not comp and ram[o + k:o + k + 4] == data[k:k + 4])
        print('ovl %d addr %08x size %x comp %d match %s' % (oid, addr, sz, comp, ('%.3f' % (m / (sz / 4))) if not comp else '?'))

def blz(d):
    d = bytearray(d); end_info, = struct.unpack_from('<I', d, len(d) - 8); inc, = struct.unpack_from('<I', d, len(d) - 4)
    hdr = end_info >> 24; comp_len = end_info & 0xFFFFFF
    out = bytearray(len(d) + inc); out[:len(d)] = d
    src = len(d) - hdr; dst = len(out); stop = len(d) - comp_len
    while src > stop:
        src -= 1; flags = d[src]
        for b in range(8):
            if src <= stop: break
            if flags & 0x80:
                src -= 2; v = d[src] | d[src + 1] << 8; ln = (v >> 12) + 3; disp = (v & 0xFFF) + 3
                for _ in range(ln): dst -= 1; out[dst] = out[dst + disp]
            else:
                src -= 1; dst -= 1; out[dst] = d[src]
            flags <<= 1
    return bytes(out)
if len(sys.argv) > 4:
    for i in range(ovt_sz // 32):
        oid, addr, sz, bss, s0, s1, fid, fl = struct.unpack_from('<8I', rom, ovt_off + 32 * i)
        if not (addr <= int(sys.argv[3], 16) < addr + sz): continue
        st, en = struct.unpack_from('<II', rom, fat_off + 8 * fid); data = rom[st:en]
        if fl >> 24 & 1: data = blz(data[:(fl & 0xFFFFFF)] if (fl & 0xFFFFFF) else data)
        o = addr - 0x02000000; n = min(len(data), sz) // 4
        m = sum(1 for k in range(0, n * 4, 4) if ram[o + k:o + k + 4] == data[k:k + 4])
        print('ovl %d decomp %x match %.3f' % (oid, len(data), m / max(1, n)))
