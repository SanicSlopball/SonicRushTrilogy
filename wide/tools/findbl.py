import sys, struct
ram = open(sys.argv[1], 'rb').read(); tgt = int(sys.argv[2], 16); lo = int(sys.argv[3], 16); hi = int(sys.argv[4], 16)
for a in range(lo, hi, 4):
    w, = struct.unpack_from('<I', ram, a - 0x02000000)
    if (w >> 24) & 0xF == 0xB or (w >> 25) == 0x7D:   # BL (any cond) / BLX imm
        off = w & 0xFFFFFF
        if off & 0x800000: off -= 0x1000000
        t = a + 8 + off * 4
        if (w >> 25) == 0x7D: t += ((w >> 24) & 1) * 2
        if t == tgt: print(hex(a))
    if w == tgt or w == tgt | 1: print('ptr at', hex(a))
