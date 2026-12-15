# hudoam.py DIR [FROM] : screen-fixed sprites = OAM entries identical (tile, palette, x, y) in the centre and both side workers
# on the same frame (world sprites move with each worker's camera shift). Lists the screen-fixed entries the worker's HUD-hiding
# rule would NOT hide (Rush: palette 1 + priority 0; SRA: palette <= HudPalMax + priority 0, not semi-transparent).
import sys, collections, glob, os
d = sys.argv[1]; fr0 = int(sys.argv[2]) if len(sys.argv) > 2 else 0; game = sys.argv[3] if len(sys.argv) > 3 else 'rush'
def load(fn):
    out = collections.defaultdict(list)
    for l in open(fn):
        f, e, k, a0, a1, a2 = l.split(); f = int(f)
        if f < fr0: continue
        a0, a1, a2 = int(a0, 16), int(a1, 16), int(a2, 16)
        out[(f, int(e))].append((a2 & 1023, a2 >> 12, a1 & 511, a0 & 255, (a2 >> 10) & 3, (a0 >> 13) & 1, (a0 >> 10) & 3, a0, a1, a2))
    return out
for half in ('0', '1'):
    fs = {D: f'{d}/oam_{D}_{half}.txt' for D in ('+0', '-250', '+250')}
    if not all(os.path.exists(f) for f in fs.values()): continue
    c, l, r = (load(fs[D]) for D in ('+0', '-250', '+250'))
    miss = collections.Counter(); hit = collections.Counter(); frames = 0
    for key, ents in c.items():
        L = set(x[:4] for x in l.get(key, [])); R = set(x[:4] for x in r.get(key, []))
        if not L or not R: continue
        frames += 1
        for t in ents:
            if t[:4] in L and t[:4] in R:                       # screen-fixed
                tile, pal, x, y, pr, c256, mode = t[:7]
                hidden = (pr == 0 and not c256 and pal == 1) if game == 'rush' else (pr == 0 and mode != 1 and pal <= 2)
                (hit if hidden else miss)[(key[1], tile, pal, pr, c256, mode)] += 1
    print(f'A_HALF={half}: {frames} frame/engine samples')
    for k, n in miss.most_common(40): print('  NOT hidden  e%d tile %3d pal %2d prio %d 256c %d mode %d  x%d' % (k + (n,)))
    for k, n in hit.most_common(8): print('  hidden      e%d tile %3d pal %2d prio %d 256c %d mode %d  x%d' % (k + (n,)))
