"""gen.py (m314): builds the Super model blobs from the player's own ROM the first time a game starts (no game data is shipped).

ensure(rom, outdir, log) -> list of blob names now present for that game. The blobs are made by extract.py (inputs from the ROM) and
build_super.py (Rush Adventure) / build_r1col.py (Rush, Colors), run in a child Python in a temporary folder; finished files are moved
into outdir only when the whole build succeeded. A failed build leaves outdir untouched (the game runs with the old recoloured Super
forms) and is retried at the next start."""
import os, sys, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BLOBS = {'sra': ['sra_super_son.bin', 'sra_super_blz.bin'],
         'sr': ['sr_super_son.bin', 'sr_super_blz.bin', 'sr_super_son_easy.bin', 'sr_super_blz_easy.bin'],
         'scol': ['col_super_son.bin']}
CODES = {b'ASC': 'sr', b'A3Y': 'sra', b'BXS': 'scol'}


def game_of(rom):
    with open(rom, 'rb') as f: return CODES.get(f.read(16)[12:15])


def ensure(rom, outdir, log=None):
    say = log or (lambda m: print(m, file=sys.stderr))
    g = game_of(rom)
    if g is None: return []
    need = [b for b in BLOBS[g] if not os.path.exists(os.path.join(outdir, b))]
    if not need: return BLOBS[g]
    say('Super models: building from %s (first start only) ...' % os.path.basename(rom))
    tmp = tempfile.mkdtemp(prefix='srw_sm_')
    try:
        out = os.path.join(tmp, 'out'); os.makedirs(out)
        script = 'build_super.py' if g == 'sra' else 'build_r1col.py'
        code = ('import sys, runpy; sys.path.insert(0, %r); import extract; extract.extract(%r, %r, %r); '
                'sys.argv = [%r, %r]; runpy.run_path(%r, run_name="__main__")'
                % (HERE, g, os.path.abspath(rom), tmp, script, out, os.path.join(HERE, script)))
        r = subprocess.run([sys.executable, '-c', code], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        made = [b for b in BLOBS[g] if os.path.exists(os.path.join(out, b))]
        if r.returncode != 0 or len(made) != len(BLOBS[g]):
            say('Super models: build failed (Super forms use the recoloured models this time)\n' + r.stdout.decode('utf-8', 'replace')[-3000:])
            return [b for b in BLOBS[g] if os.path.exists(os.path.join(outdir, b))]
        os.makedirs(outdir, exist_ok=True)
        for b in made: shutil.move(os.path.join(out, b), os.path.join(outdir, b))
        say('Super models: %s ready' % ', '.join(made))
        return made
    except Exception as e:
        say('Super models: build failed (%r)' % (e,))
        return []
    finally:
        shutil.rmtree(tmp, True)


if __name__ == '__main__':   # python gen.py ROM OUTDIR
    print(ensure(sys.argv[1], sys.argv[2]))
