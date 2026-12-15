import struct, sys
r = open(sys.argv[1], 'rb').read(); rd = lambda a: struct.unpack_from('<I', r, a - 0x02000000)[0]
i = r.find(b'HPXE')
while i >= 0:
    h = 0x02000000 + i
    if i % 4 == 0:
        st, en = rd(h + 0x18), rd(h + 0x1c); tot = big = 0; b = rd(h + 0x24); k = 0
        while 0x02000000 <= b < 0x02400000 and k < 4096: sz = rd(b + 4); tot += sz; big = max(big, sz); b = rd(b + 0xC); k += 1
        print('heap %08x [%08x-%08x] size %6d free %6d big %6d blocks %d' % (h, st, en, en - st, tot, big, k))
    i = r.find(b'HPXE', i + 1)
