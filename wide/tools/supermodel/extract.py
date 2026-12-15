"""extract.py (m314): the input files of build_super.py / build_r1col.py, read from the player's own ROMs.

Layout written under OUT (the build scripts' working folder):
  Rush Adventure (sra.nds):  son.nsbmd blz.nsbmd plycom.nsbca      <- narc/player_lz7.narc
                             ex_3.nsbmd ex_4.nsbmd                  <- extra/ex.bb entries 3 / 4 (ex_son / ex_blz)
                             ex_son.nsbca ex_blz.nsbca              <- extra/ex.bb entry 1 (a NARC)
  Rush (sr.nds):             r1/son r1/blz r1/e_son r1/e_blz r1/son_easy r1/blz_easy .nsbmd  <- mod/
                             r1/son.nsbca                           <- narc/player_lz7.narc
                             r1/x_ex_ply_ca.nsbca                   <- narc/extra_act_lz7.narc (ex_ply_ca.nsbca)
  Colors (scol.nds):         col/player_son.nsbmd col/player_plycom.nsbca      <- narc/player_lz7.narc
                             col/player_ex_son_ex.nsbmd col/player_ex_son_ex.nsbca  <- narc/player_ex_lz7.narc"""
import os, struct
import romfs


def _bb(d):
    n = struct.unpack_from('<I', d, 4)[0]
    return [d[a:a + s] for a, s in (struct.unpack_from('<II', d, 8 + 8 * k) for k in range(n))]


def _unz(d):
    return romfs.lz10(d) if d[:1] == b'\x10' else d


def _narc(d):
    o, nm = romfs.narc(_unz(d))
    return dict(zip(nm, o))


def _put(out, name, data):
    p = os.path.join(out, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'wb') as f: f.write(data)


def extract(game, rom, out):
    """game: 'sra' / 'sr' / 'scol'. Writes that game's inputs under out."""
    F = romfs.files(rom)
    if game == 'sra':
        P = _narc(F['narc/player_lz7.narc'])
        for n in ('son.nsbmd', 'blz.nsbmd', 'plycom.nsbca'): _put(out, n, P[n])
        E = _bb(F['extra/ex.bb'])
        _put(out, 'ex_3.nsbmd', _unz(E[3])); _put(out, 'ex_4.nsbmd', _unz(E[4]))
        X = _narc(E[1])
        for n in ('ex_son.nsbca', 'ex_blz.nsbca'): _put(out, n, X[n])
    elif game == 'sr':
        for n in ('son', 'blz', 'e_son', 'e_blz', 'son_easy', 'blz_easy'): _put(out, 'r1/%s.nsbmd' % n, F['mod/%s.nsbmd' % n])
        _put(out, 'r1/son.nsbca', _narc(F['narc/player_lz7.narc'])['son.nsbca'])
        _put(out, 'r1/x_ex_ply_ca.nsbca', _narc(F['narc/extra_act_lz7.narc'])['ex_ply_ca.nsbca'])
    elif game == 'scol':
        P = _narc(F['narc/player_lz7.narc']); X = _narc(F['narc/player_ex_lz7.narc'])
        _put(out, 'col/player_son.nsbmd', P['son.nsbmd']); _put(out, 'col/player_plycom.nsbca', P['plycom.nsbca'])
        _put(out, 'col/player_ex_son_ex.nsbmd', X['son_ex.nsbmd']); _put(out, 'col/player_ex_son_ex.nsbca', X['son_ex.nsbca'])
    else:
        raise ValueError(game)
