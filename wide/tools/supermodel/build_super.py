"""build_super.py: Rush Adventure Super Sonic / Burning Blaze models for the in-game model swap (m174).

The extra-stage models (extra/ex.bb: ex_son, ex_blz) share the stage models' skeleton (same joint names, same rest positions), minus the
ankles; ex_blz also carries its tail joints. A swap model is the ex model with:
  - the stage model's node table (so the stage animations, which address joints by node index, drive it unchanged),
  - its SBC rewritten to the stage node indices (matrix-stack slots and display lists stay its own, self-consistent),
  - Burning Blaze: its tail shape and tail-joint descriptions left out (the stage tail model keeps drawing, with the Super tail texture),
  - materials whose texture fields are bound at run time from the stage model's own (already bound) materials.
Texture / palette data of the ex model is written over the stage textures in VRAM while Super (same sizes and formats).
Output: one blob per character for the worker (format: see pack())."""
import struct, sys, os
import nsbmd as N

def remap_sbc(sbc, nmap, drop_nodes=(), drop_shps=()):
    out = bytearray()
    for i, c, b in N.sbc_parse(sbc):
        b = bytearray(b)
        if c == 0x02:                                   # NODE id vis
            b[1] = nmap[b[1]]
        elif c in (0x06, 0x26, 0x46, 0x66):             # NODEDESC id parent attr [dest] [src]
            if b[1] in drop_nodes: b = bytearray(len(b))  # -> NOPs (0x00)
            else: b[1] = nmap[b[1]]; b[2] = nmap[b[2]]
        elif c in (0x07, 0x27, 0x47, 0x67, 0x08, 0x28, 0x48, 0x68):
            b[1] = nmap[b[1]]
        elif c == 0x09:
            n = b[2]
            for k in range(n): b[3 + 3 * k + 1] = nmap[b[3 + 3 * k + 1]]
        elif c == 0x05 and b[1] in drop_shps:
            b = bytearray(len(b))
        out += b
    return bytes(out)

def stack_check(sbc, shps, drop_nodes, drop_shps):
    """Simulate the matrix-stack slots: a slot written by a dropped node's description must not be read (by MTX / NODEDESC src / a kept
    shape's display-list restore) before another node rewrites it. Returns a list of problems."""
    who = {}; probs = []; cur = None
    for i, c, b in N.sbc_parse(sbc):
        if c in (0x06, 0x26, 0x46, 0x66):
            if c in (0x46, 0x66):
                src = b[5] if c == 0x66 else b[4]
                if who.get(src) == 'drop': probs.append(('src', b[1], src))
            if c in (0x26, 0x66):
                who[b[4]] = 'drop' if b[1] in drop_nodes else b[1]
            cur = 'drop' if b[1] in drop_nodes else b[1]
        elif c == 0x03:
            cur = who.get(b[1])
        elif c == 0x05 and b[1] not in drop_shps:
            for cc, ps in N.dl_parse(shps[b[1]]['dl']):
                if cc == 0x14 and who.get(ps[0] & 31) == 'drop': probs.append(('dl', b[1], ps[0] & 31))
            if cur == 'drop': probs.append(('cur', b[1]))
    return probs

def build(stage_file, stage_idx, ex_file, tex_map, drop_tail=False, pal_only=None, ankles=True):
    S = N.File(open(stage_file, 'rb').read()); E = N.File(open(ex_file, 'rb').read())
    sm = S.models[stage_idx]; em = E.models[0]; ed = E.d; sd = S.d
    sn = [n['name'] for n in sm.nodes]; en = [n['name'] for n in em.nodes]
    mesh_s = sn[-1]; mesh_e = en[-1]
    nmap = {}
    for k, nm in enumerate(en):
        if nm == mesh_e: nmap[k] = sn.index(mesh_s)
        elif nm in sn: nmap[k] = sn.index(nm)
    drop_nodes = [k for k, nm in enumerate(en) if k not in nmap]
    drop_shps = []
    if drop_tail:
        tm = [k for k, m in enumerate(em.mats) if 'tail' in m['name']]
        for i, c, b in N.sbc_parse(em.sbc):           # shapes drawn right after a tail material
            pass
        cur = None
        for i, c, b in N.sbc_parse(em.sbc):
            if c in (0x04, 0x24, 0x44): cur = b[1]
            if c == 0x05 and cur in tm: drop_shps.append(b[1])
    probs = stack_check(em.sbc, em.shps, drop_nodes, drop_shps)
    print('  node map', {en[k]: sn[v] for k, v in nmap.items()}, 'dropped nodes', [en[k] for k in drop_nodes], 'dropped shapes', drop_shps, 'stack problems', probs)
    if probs: raise SystemExit('stack problem')
    sbc = remap_sbc(em.sbc, nmap, drop_nodes, ())                  # (dropped shapes: NOP'd below, after the ankles went in)
    import ankles as AK
    sbc_new, newdl, rep, used = AK.add_ankles(em, sm, sbc, nmap) if ankles else (sbc, {}, 'no ankles', em.firstUnusedMtx)
    print('  ' + rep)
    # m175: the Super model's own tail (Burning Blaze) is kept for the float: its joints are not in the stage skeleton, so it is moved
    # rigidly into the hip's space (rest pose: straight back) and its draw command is left as NOPs; the worker turns it on (and the
    # stage tail model off) while she floats. tail_cmds: offsets of those draw commands in the model.
    tail_cmds = []
    if drop_shps:
        draws = AK.sim(em.sbc_cmds); hip = en.index('hip')
        hip_slot = [b[4] for i, c, b in em.sbc_cmds if c in (0x26, 0x66) and b[1] == hip][0]
        par = {b[1]: b[2] for i, c, b in em.sbc_cmds if c in (0x06, 0x26, 0x46, 0x66)}
        def off(k):
            o = AK.np.zeros(3)
            while k != hip: o += AK.np.array(em.nodes[k]['t'], float); k = par[k]
            return o
        for shp, mat, s2n, cur in draws:
            if shp not in drop_shps: continue
            # the loop pitches the hip 72 deg forward; the tail (straight back at rest) is turned about its base so that it streams
            # behind her, a little raised, in that pose (instead of hanging down between the legs)
            base = AK.np.array(em.nodes[en.index('tail_base')]['t'], float); Rt = AK.rot(-54.0)
            out = [[0x14, [hip_slot]]]
            for c, ps, sl, v in AK.decode(em.shps[shp]['dl']):
                node = cur if sl is None else s2n.get(sl)
                if c == 0x14: continue
                if c == 0x21:
                    n = AK.np.array([AK.s10(ps[0]), AK.s10(ps[0] >> 10), AK.s10(ps[0] >> 20)], float) @ Rt.T
                    n = AK.np.clip(AK.np.round(n), -511, 511).astype(int)
                    out.append([0x21, [(n[0] & 1023) | ((n[1] & 1023) << 10) | ((n[2] & 1023) << 20)]]); continue
                if v is not None:
                    pp = AK.np.array(v, float) + off(node)
                    pp = (pp - base) @ Rt.T + base
                    q = [int(round(t)) for t in pp]
                    out.append([0x23, [(q[0] & 0xFFFF) | ((q[1] & 0xFFFF) << 16), q[2] & 0xFFFF]]); continue
                out.append([c, ps])
            newdl[shp] = AK.pack(out)
        sb = bytearray(sbc_new)
        for i, c, b in N.sbc_parse(bytes(sb)):
            if c == 0x05 and b[1] in drop_shps: tail_cmds.append((i, b[1])); sb[i:i + 2] = b'\0\0'
        sbc_new = bytes(sb)
        print('  float tail: shapes %s on the hip (slot %d), draw commands at SBC +%s' % (drop_shps, hip_slot, tail_cmds))
    # model = ex header + ex info (numNode = stage's) + stage node info block + ex [SBC .. end]
    mo = em.ofs
    info = bytearray(ed[mo + 20: mo + 64]); info[3] = sm.numNode; info[6] = used
    s_nodes = sd[sm.node_dict_ofs: sm.ofs + sm.ofsSbc]
    tail = bytearray(ed[mo + em.ofsSbc: mo + em.size])
    assert len(sbc) <= em.ofsMat - em.ofsSbc
    tail[0:len(sbc)] = sbc
    body = bytearray(20) + info + s_nodes
    pad = (-len(body)) % 4; body += bytes(pad)
    d_ = len(body) - em.ofsSbc
    hdr = struct.pack('<5I', len(body) + len(tail), em.ofsSbc + d_, em.ofsMat + d_, em.ofsShp + d_, (em.ofsEvp + d_) if em.ofsEvp else 0)
    model = bytearray(hdr) + body[20:] + tail
    if ankles:   # the new SBC and the rewritten shoe display lists go after the model's data (header / shape offsets point there)
        model += bytes((-len(model)) % 4); struct.pack_into('<I', model, 4, len(model)); tail_cmds = [(len(model) + t, k) for t, k in tail_cmds]; model += sbc_new
        for shp, dl in newdl.items():
            model += bytes((-len(model)) % 4); so = (em.shps[shp]['ofs'] - mo) + d_
            struct.pack_into('<II', model, so + 8, len(model) - so, len(dl)); model += dl
        model += bytes((-len(model)) % 4); struct.pack_into('<I', model, 0, len(model))
    # material binding table: (offset of the material in the new model, stage material offset rel. to the stage file, kind)
    S_tex = {t[0]: t for t in S.tex['texs']}; E_tex = {t[0]: t for t in E.tex['texs']}
    s_t2m = {nm: lst for nm, lst, _ in sm.tex2mat}
    s_p2m = {nm: lst for nm, lst, _ in sm.pl2mat}
    e_t2m = {}
    for nm, lst, _ in em.tex2mat:
        for k in lst: e_t2m[k] = nm
    e_p2m = {}
    for nm, lst, _ in em.pl2mat:
        for k in lst: e_p2m[k] = nm
    newmat_ofs0 = em.ofsMat + d_
    binds = []
    for k, m in enumerate(em.mats):
        mat_new = (m['ofs'] - mo) + d_                          # material struct offset inside the new model
        et = e_t2m.get(k); ep = e_p2m.get(k)
        st, smodel, smat = tex_map[et]                          # stage texture name, model index, material index using it
        sp_ = st + '_pl'
        binds.append((mat_new, smodel, smat))
    # texture / palette copies: ex data -> where the stage texture sits in VRAM (resolved at run time through a stage material)
    copies = []
    tdo = E.tex['ofs'] + E.tex['texDataOfs']; pdo = E.tex['ofs'] + E.tex['plDataOfs']
    E_pl = {p[0]: p for p in E.tex['pls']}
    texs_sorted = sorted(E.tex['texs'], key=lambda t: t[1] & 0xFFFF)
    for nm, p, _, _ in E.tex['texs']:
        a = (p & 0xFFFF) << 3; fmt = (p >> 26) & 7; w = 8 << ((p >> 20) & 7); h = 8 << ((p >> 23) & 7)
        size = w * h * {1: 8, 2: 2, 3: 4, 4: 8, 6: 8, 7: 16}[fmt] // 8
        S_tex = {t[0]: t for t in S.tex['texs']}
        data = ed[tdo + a: tdo + a + size]
        pl = E_pl[nm + '_pl']; pa = pl[1] << 3; nxt = sorted([q[1] << 3 for q in E.tex['pls'] if (q[1] << 3) > pa] + [E.tex['plSize']])[0]
        psize = {2: 8, 3: 32, 1: 64, 6: 16, 4: 512}.get(fmt, nxt - pa); psize = min(psize, nxt - pa)
        pdata = ed[pdo + pa: pdo + pa + psize]
        st, smodel, smat = tex_map[nm]
        # the stage palette slot may hold fewer colours than the Super one (blz_head: 8 vs 16): when the Super texture uses no more
        # colours than the slot holds, its used indices are packed down (index 0 kept when colour 0 is transparent) so nothing spills
        # into the next palette
        S_pl = {q[0]: q for q in S.tex['pls']}; spa = S_pl[st + '_pl'][1] << 3
        cap = sorted([q[1] << 3 for q in S.tex['pls'] if (q[1] << 3) > spa] + [S.tex['plSize']])[0] - spa
        stex = S_tex[st][1]; trans = bool((stex >> 29) & 1)
        if fmt in (2, 3, 4) and len(pdata) > cap:
            bpp = {2: 2, 3: 4, 4: 8}[fmt]; per = 8 // bpp; mask = (1 << bpp) - 1
            px = [(b >> (bpp * k)) & mask for b in data for k in range(per)]
            used = sorted(set(px) | ({0} if trans else set()))
            if len(used) * 2 > cap: raise SystemExit('%s: %d colours do not fit the %d-byte stage palette' % (nm, len(used), cap))
            order = ([0] if trans else []) + [u for u in used if not (trans and u == 0)]
            rm = {u: k for k, u in enumerate(order)}
            px = [rm[v] for v in px]
            data = bytes(sum(px[i * per + k] << (bpp * k) for k in range(per)) for i in range(len(px) // per))
            pdata = b''.join(pdata[2 * u: 2 * u + 2] for u in order)
            pdata += bytes(cap - len(pdata))
            print('  %s: palette packed %d -> %d bytes (indices %s)' % (nm, psize, cap, order))
        pdata = pdata[:cap]
        copies.append((nm, smodel, smat, bytes(data), bytes(pdata), fmt, S.tex['ofs'] + S.tex['plDataOfs'] + spa))
    # palette-only copies (the spin ball: the Super model has none): the stage ball palettes recoloured to the Super colours
    for st, smodel, smat, fn in (pal_only or ()):
        S_pl = {q[0]: q for q in S.tex['pls']}; spa = S_pl[st + '_pl'][1] << 3
        cap = sorted([q[1] << 3 for q in S.tex['pls'] if (q[1] << 3) > spa] + [S.tex['plSize']])[0] - spa
        spdo = S.tex['ofs'] + S.tex['plDataOfs']; old = sd[spdo + spa: spdo + spa + cap]
        new = b''.join(struct.pack('<H', fn(N.u16(old, 2 * k))) for k in range(cap // 2))
        fmt = (S_tex[st][1] >> 26) & 7
        print('  %s: palette recoloured (%d colours)' % (st, cap // 2))
        copies.append((st, smodel, smat, b'', new, fmt, spdo + spa))
    # stage material offsets (relative to the stage file) for the worker
    smat_ofs = {}
    for mi, mdl in enumerate(S.models):
        for k, m in enumerate(mdl.mats): smat_ofs[(mi, k)] = m['ofs']
    tail = None
    if tail_cmds:
        tmdl = S.models[[m.name for m in S.models].index(sm.name + '_t')]
        tail = (tail_cmds, tmdl.ofs, [(sh['dl_ofs'] - tmdl.ofs, len(sh['dl'])) for sh in tmdl.shps])   # its display lists (blanked while she floats)
    return model, binds, copies, smat_ofs, S.models[stage_idx].ofs, tail

def pack(out, model, binds, copies, smat_ofs, stage_model_ofs, tail=None, anim=None, stagesig=None, stagefile=None, mdl2=None):
    stagefile_ = stagefile or stagesig or b''
    """Blob: 'SRSM' u32 version 1; u32 stage_model_ofs (in the stage file); u32 model_size; model bytes (pad 4);
    u32 nbind; nbind x (u32 mat_ofs_in_new_model, u32 stage_mat_ofs_in_file);
    u32 ncopy; ncopy x (u32 stage_mat_ofs_in_file, u32 fmt, u32 tex_size, u32 pal_size, tex bytes, pal bytes, pad 4)."""
    b = bytearray(b'SRSM') + struct.pack('<III', 1, stage_model_ofs, len(model)) + model
    b += bytes((-len(b)) % 4)
    b += struct.pack('<I', len(binds))
    for mat_new, smodel, smat in binds: b += struct.pack('<II', mat_new, smat_ofs[(smodel, smat)])
    b += struct.pack('<I', len(copies))
    for nm, smodel, smat, t, p, fmt, *_ in copies:
        b += struct.pack('<IIII', smat_ofs[(smodel, smat)], fmt, len(t), len(p)) + t + p; b += bytes((-len(b)) % 4)
    if anim:   # m175: 'ANM1', u32 size, the float animation (pad 4), u32 n, n x (48-byte head of a stage animation it stands in for)
        fa, sigs = anim
        b += b'ANM1' + struct.pack('<I', len(fa)) + fa; b += bytes((-len(b)) % 4)
        b += struct.pack('<I', len(sigs)) + b''.join(sigs)
    if tail:   # m175: 'TAIL', u32 stage tail model offset (in the stage file), u32 n, n x u32 (offset of a Super tail draw command | shape << 24)
        b += b'TAIL' + struct.pack('<II', tail[1], len(tail[0])) + b''.join(struct.pack('<I', t | (k << 24)) for t, k in tail[0])
        b += struct.pack('<I', len(tail[2])) + b''.join(struct.pack('<II', o, n) for o, n in tail[2])   # + u32 n, n x (DL offset in the tail model, size)
    if mdl2:   # m176: 'MDL2', u32 size, the float model (Super joint frames), pad 4, u32 n, n x (u32 material offset, u32 stage material offset)
        m2, b2 = mdl2
        b += b'MDL2' + struct.pack('<I', len(m2)) + m2; b += bytes((-len(b)) % 4)
        b += struct.pack('<I', len(b2)) + b''.join(struct.pack('<II', a, smat_ofs[(mi, mk)]) for a, mi, mk in b2)
    # m176: 'PLOF', u32 n, n x u32: where each copy's stage palette lies in the stage model file (finds the game's RAM copies of them)
    b += b'PLO2' + struct.pack('<I', len(copies))
    for c in copies:   # u32 file offset, u32 n, n bytes of the stage palette as in the ROM (the file in RAM may no longer hold them), pad 4
        n = len(c[4]); b += struct.pack('<II', c[6], n) + bytes(stagefile_[c[6]: c[6] + n]); b += bytes((-len(b)) % 4)
    if stagesig:   # m176: 'SIG1', 32 bytes: the start of the stage model file (to find it in RAM: Rush / Colors)
        b += b'SIG1' + bytes(stagesig[:32])
    open(out, 'wb').write(b); print('  wrote', out, len(b), 'model', len(model))

def gold(v):
    # Super Sonic's spin ball: blue fur shades -> his Super model's gold (body palette: gold 240,200,0; highlight mix towards light gold);
    # a lit blue pixel = a * white + c * fur blue (a = R / 255, c = (B - R) / 176): rebuilt as a * light gold + c * gold. Other colours kept
    r, g, b = (v & 31) * 8, ((v >> 5) & 31) * 8, ((v >> 10) & 31) * 8
    if not (b > r + 30 and b > g + 30): return v
    a = r / 255.0; c = min(1.0, (b - r) / 176.0)
    o = [min(255, a * lg + c * gg) for lg, gg in zip((255, 238, 172), (240, 200, 0))]
    return (v & 0x8000) | (int(o[0]) >> 3) | ((int(o[1]) >> 3) << 5) | ((int(o[2]) >> 3) << 10)

if __name__ == '__main__':
    od = sys.argv[1] if len(sys.argv) > 1 else '.'
    # Super Sonic: ex texture -> (stage texture, stage model index, stage material using it)
    son_map = {'tex_sons_body': ('tex_son_body', 0, 0), 'tex_sons_face': ('tex_son_face', 0, 1), 'tex_sons_foot': ('tex_son_foot', 0, 2),
               'tex_sons_hand': ('tex_son_hand', 0, 4), 'tex_sons_stmc': ('tex_son_stmc', 0, 5)}
    son_ball = [('SS', 1, 0, gold), ('SS03', 1, 1, gold)]
    import floatanim as FA, ankles as AK
    def float_for(stage, ex, ex_bca, nm, walks, lift=0.45):
        S = N.File(open(stage, 'rb').read()); E = N.File(open(ex, 'rb').read()); L = AK.LAST
        sn = [n['name'] for n in S.models[0].nodes]; en = [n['name'] for n in E.models[0].nodes]
        hip_y = S.models[0].nodes[sn.index('hip')]['t'][1] / 4096
        fa, nf = FA.build(ex_bca, nm, en, sn, hip_y, lift, L['R'], L['T'], L['A'])
        d = open('plycom.nsbca', 'rb').read(); A, _ = FA.anims(d)
        print('  float animation %s: %d frames, %d bytes, stands in for %s' % (nm, nf, len(fa), walks))
        return fa, [d[A[w]:A[w] + 48] for w in walks]
    print('Super Sonic'); r = build('son.nsbmd', 0, 'ex_3.nsbmd', son_map, pal_only=son_ball)
    pack(os.path.join(od, 'sra_super_son.bin'), *r, stagefile=open('son.nsbmd', 'rb').read(), anim=float_for('son.nsbmd', 'ex_3.nsbmd', 'ex_son.nsbca', 'ex_son_fw', ['son_walk%d' % k for k in range(1, 7)]))
    # Burning Blaze: blzb_burning goes to the ball's blz_spin03 slot (same size: 32x64 / 64x32, 4 bpp); the tail texture to the stage tail's
    blz_map = {'blzb_body': ('blz_body', 0, 0), 'blzb_eye': ('blz_eye', 0, 2), 'blzb_eyelash': ('blz_eyelash', 0, 1), 'blzb_foot': ('blz_foot', 0, 3),
               'blzb_hand': ('blz_hand', 0, 5), 'blzb_head': ('blz_head', 0, 6), 'blzb_mouth': ('blz_mouth', 0, 8), 'blzb_tail': ('blz_tail', 0, 4),
               'blzb_burning': ('blz_spin03', 1, 2)}
    print('Burning Blaze'); r = build('blz.nsbmd', 0, 'ex_4.nsbmd', blz_map, drop_tail=True)
    pack(os.path.join(od, 'sra_super_blz.bin'), *r, stagefile=open('blz.nsbmd', 'rb').read(), anim=float_for('blz.nsbmd', 'ex_4.nsbmd', 'ex_blz.nsbca', 'ex_blz_fw', ['blz_walk%d' % k for k in range(1, 7)]))
