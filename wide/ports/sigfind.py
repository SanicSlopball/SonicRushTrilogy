"""Find Sonic Rush code hooks in another Dimps DS game by masked instruction signatures.
usage: sigfind.py rush_ram.bin other_ram.bin  (4 MB main-RAM dumps taken during gameplay)"""
import sys, numpy as np
HOOKS = {   # Rush address: what it is (see wideworker.cpp / ADDENDA)
 0x0206b898: 'stage camera -> BG scroll, engine A (r3=X, r2=Y)', 0x0206b914: 'same, engine B',
 0x0233b330: '3D camera getter', 0x0233b340: '3D camera X read', 0x0233b358: '3D camera Y read',
 0x02068e58: 'object on-screen check', 0x02068eb4: 'on-screen margin (r2)', 0x0206b8a0: 'sprite conversion',
 0x02334a40: 'object spawn test', 0x02334ec0: 'spawn rectangle', 0x0230daa0: 'item monitor dispatcher', 0x0206c5dc: 'object draw skip'}
def words(path): return np.fromfile(path, '<u4')
def mask(w):
    w = w.copy(); cond_b = (w >> 25) & 7 == 5                      # B/BL: keep opcode, drop offset
    w[cond_b] &= 0xFF000000
    ldr_pc = (w & 0x0F7F0000) == 0x051F0000                          # LDR rX, [pc, #imm]: offset depends on literal pool placement
    w[ldr_pc] &= 0xFFFFF000
    return w
R, O = words(sys.argv[1]), words(sys.argv[2]); mR, mO = mask(R), mask(O)
for addr, what in HOOKS.items():
    best = None
    for pre, n in ((8, 20), (4, 12), (2, 8)):                         # widest window first
        i = (addr - 0x02000000) // 4 - pre; sig = mR[i:i + n]
        if (sig == 0).mean() > .3: continue
        hits = np.nonzero(mO[:len(mO) - n] == sig[0])[0]
        hits = [h for h in hits if np.array_equal(mO[h:h + n], sig)]
        if len(hits) == 1: best = (0x02000000 + 4 * (hits[0] + pre), n); break
        if len(hits) > 1 and best is None: best = ('%d hits' % len(hits), n)
    print('%08x  %-46s -> %s' % (addr, what, ('%08x (%d-word match)' % best) if best and isinstance(best[0], int) else (best[0] if best else 'not found')))
