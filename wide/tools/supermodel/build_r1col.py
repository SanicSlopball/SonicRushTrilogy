"""Super models for Rush 1 (mod/son, mod/blz <- mod/e_son, mod/e_blz) and Colors (narc/player son <- narc/player_ex son_ex) (m176)."""
import os, sys
import retarget as RT, build_super as BS
od = sys.argv[1] if len(sys.argv) > 1 else '.'
gold = BS.gold if hasattr(BS, 'gold') else None
gold = BS.gold
from floatanim import anims as _anims
def floatfor2(st, ex, bca, loop, stage_bca, walks, body, alias=None, lift=0.45):
    # m176: the boss loop unchanged (joints renumbered), for the float model in Super joint frames; the body raised to its standing height
    import floatanim as FA, nsbmd as N, numpy as np
    from rest import world
    S = N.File(open(st, 'rb').read()).models[0]; E = N.File(open(ex, 'rb').read()).models[0]
    sn = [n['name'] for n in S.nodes]; en = [n['name'] for n in E.nodes]
    W, _ = world(S); y = W[sn.index(body)][3, 1]
    fa, nf = FA.build(bca, loop, en, sn, y, lift, None, None, None, pointed=False, body=body, alias=alias)
    d = open(stage_bca, 'rb').read(); A, _ = _anims(d)
    print('  float loop %s (unchanged rotations): %d frames, %d bytes, body %s at %.2f' % (loop, nf, len(fa), body, y + lift))
    return fa, [d[A[w]:A[w] + 48] for w in walks]
def floatfor(st, ex, bca, loop, stage_bca, walks, an, idle=None):
    RT.LAST_FIT if True else None
    fa, nf, dy = RT.float_anim(st, 0, ex, bca, loop, fit=RT.LAST_FIT if an else None, ankle_names=an, idle=(stage_bca, idle) if idle else None)
    d = open(stage_bca, 'rb').read(); A, _ = _anims(d)
    print('  float loop %s: %d frames, %d bytes, raised %.2f; stands in for %s' % (loop, nf, len(fa), dy, walks))
    return fa, [d[A[w]:A[w] + 48] for w in walks]
fam = {'face0a': ['face0b', 'face0c', 'face0d'], 'l_hand0a': ['l_hand0b'], 'l_hand0c': ['l_hand0d'], 'r_hand0a': ['r_hand0b'], 'r_hand0c': ['r_hand0d']}
r1an = {'l': ('l_knee', 'l_ankle'), 'r': ('r_knee', 'r_ankle')}
if os.path.exists('r1/son.nsbmd'):   # m314: each game's part only when its inputs were extracted (extract.py)
    print('Rush 1 Super Sonic')
    m = {'ssonic_' + k: 'sonic_' + k for k in ('body00', 'body01', 'eye00', 'face00', 'shose00')}
    r = RT.build('r1/son.nsbmd', 0, 'r1/e_son.nsbmd', m, vis_family=fam, pal_only=[('SS', 1, 0, gold), ('SS03', 1, 1, gold)], ankle_names=r1an)
    fa = floatfor2('r1/son.nsbmd', 'r1/e_son.nsbmd', 'r1/x_ex_ply_ca.nsbca', 'ex_com_fw', 'r1/son.nsbca', ['com_walk%d' % k for k in range(1, 7)], 'pelvis', {'Model2': 'Model'})
    r2 = RT.build('r1/son.nsbmd', 0, 'r1/e_son.nsbmd', m, vis_family=fam, ankle_names=r1an, exframes=True, verbose=False)
    BS.pack(os.path.join(od, 'sr_super_son.bin'), *r, anim=fa, mdl2=(r2[0], r2[1]), stagesig=open('r1/son.nsbmd', 'rb').read())
    print('Rush 1 Burning Blaze')
    m = {'bblaze_' + k: 'blaze_' + k for k in ('body', 'body00', 'eye', 'face', 'shose')}
    r = RT.build('r1/blz.nsbmd', 0, 'r1/e_blz.nsbmd', m, vis_family=fam, ankle_names=r1an)
    fa = floatfor2('r1/blz.nsbmd', 'r1/e_blz.nsbmd', 'r1/x_ex_ply_ca.nsbca', 'ex_com_fw', 'r1/son.nsbca', ['blz_walk%d' % k for k in range(1, 7)], 'pelvis', {'Model7': 'Model'})
    r2 = RT.build('r1/blz.nsbmd', 0, 'r1/e_blz.nsbmd', m, vis_family=fam, ankle_names=r1an, exframes=True, verbose=False)
    BS.pack(os.path.join(od, 'sr_super_blz.bin'), *r, anim=fa, mdl2=(r2[0], r2[1]), stagesig=open('r1/blz.nsbmd', 'rb').read())
    # Rush 'easy' player models (same skeleton, no spin-ball model in the file): the same Super models for them
    for st, ex, pre, out, walks in (('r1/son_easy.nsbmd', 'r1/e_son.nsbmd', 'ssonic_', 'sr_super_son_easy.bin', 'com_walk'), ('r1/blz_easy.nsbmd', 'r1/e_blz.nsbmd', 'bblaze_', 'sr_super_blz_easy.bin', 'blz_walk')):
        print('Rush easy model', st)
        keys = ('body00', 'body01', 'eye00', 'face00', 'shose00') if pre == 'ssonic_' else ('body', 'body00', 'eye', 'face', 'shose')
        m = {pre + k: pre[1:] + k for k in keys}
        r = RT.build(st, 0, ex, m, vis_family=fam, ankle_names=r1an)
        fa = floatfor2(st, ex, 'r1/x_ex_ply_ca.nsbca', 'ex_com_fw', 'r1/son.nsbca', [walks + '%d' % k for k in range(1, 7)], 'pelvis', {('Model2' if pre == 'ssonic_' else 'Model7'): 'Model'})
        r2 = RT.build(st, 0, ex, m, vis_family=fam, ankle_names=r1an, exframes=True, verbose=False)
        BS.pack(os.path.join(od, out), *r, anim=fa, mdl2=(r2[0], r2[1]), stagesig=open(st, 'rb').read())

if os.path.exists('col/player_son.nsbmd'):
    print('Colors Super Sonic')
    m = {'tex_sons_' + k: 'tex_son_' + k for k in ('body', 'face', 'foot', 'hand', 'stmc')}
    r = RT.build('col/player_son.nsbmd', 0, 'col/player_ex_son_ex.nsbmd', m, pal_only=[('SS', 1, 0, gold), ('SS03', 1, 1, gold)])
    fa = floatfor2('col/player_son.nsbmd', 'col/player_ex_son_ex.nsbmd', 'col/player_ex_son_ex.nsbca', 'son_ex_fw', 'col/player_plycom.nsbca', ['son_walk%d' % k for k in range(1, 7)], 'hip', {'head': 'neck'})
    r2 = RT.build('col/player_son.nsbmd', 0, 'col/player_ex_son_ex.nsbmd', m, exframes=True, verbose=False)
    BS.pack(os.path.join(od, 'col_super_son.bin'), *r, anim=fa, mdl2=(r2[0], r2[1]), stagesig=open('col/player_son.nsbmd', 'rb').read())