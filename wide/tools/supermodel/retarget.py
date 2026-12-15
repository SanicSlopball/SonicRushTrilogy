"""retarget.py (m176): Super models for Rush 1 and Colors, built like the Rush Adventure ones (build_super.py) but for skeletons whose
joints are oriented differently from the stage model's (Rush 1: the stage joints carry rest rotations, the Super ones do not).

The Super model keeps its own geometry and draw commands; every vertex is carried from its Super joint's rest frame into the matching
stage joint's rest frame (both rest poses put the joints at the same places), normals turned likewise, so the stage animations, which
address and pose the stage joints, drive it. Shoes hung from the knees (no ankle joints in the Super models) are fitted onto the stage
shoes and bound to the stage ankles (see ankles.py). Joints the stage model shows or hides by visibility animation in more variants
(Rush 1 faces / hands 0a-0d) draw the Super variant they are closest to. Textures / palettes go over the stage ones in VRAM, converted to
the stage slot's format and palette size."""
import struct, numpy as np
import nsbmd as N, ankles as AK
from rest import world
from vtx import s16, s10

LAST_FIT = None
ALIAS = {'neck': ['head'], 'head': ['neck']}

def tex_size(p):
    fmt = (p >> 26) & 7; w = 8 << ((p >> 20) & 7); h = 8 << ((p >> 23) & 7)
    return w * h * {1: 8, 2: 2, 3: 4, 4: 8, 6: 8, 7: 16, 5: 2}[fmt] // 8, fmt, w, h

def foot_tex(nm): nm = nm.lower(); return 'foot' in nm or 'shose' in nm or 'shoe' in nm

def build(stage_file, stage_idx, ex_file, tex_map, vis_family=None, pal_only=None, ankle_names=None, verbose=True, exframes=False):
    """exframes=True (m176): the second model used while floating - the Super geometry left in its own joint frames, the Super joints'
    rest records placed at the stage joint numbers, so the boss flight loop drives it with its own rotation data unchanged."""
    S = N.File(open(stage_file, 'rb').read()); E = N.File(open(ex_file, 'rb').read())
    sm = S.models[stage_idx]; em = E.models[0]; sd = S.d; ed = E.d
    sn = [n['name'] for n in sm.nodes]; en = [n['name'] for n in em.nodes]
    nmap = {}
    for k, nm in enumerate(en):
        if k == 0: nmap[k] = 0
        elif nm in sn: nmap[k] = sn.index(nm)
        elif k == len(en) - 1: nmap[k] = len(sn) - 1
        else:
            for a in ALIAS.get(nm, []):
                if a in sn: nmap[k] = sn.index(a); break
    drop = [k for k in range(len(en)) if k not in nmap]
    We, epar = world(em); Ws, spar = world(sm)
    Wsi = {k: np.linalg.inv(v) for k, v in Ws.items()}
    # texture names per material
    e_t2m = {}
    for nm, lst, _ in em.tex2mat:
        for k in lst: e_t2m[k] = nm
    s_t2m = {}
    for nm, lst, _ in sm.tex2mat:
        for k in lst: s_t2m.setdefault(nm, k)
    # ankles (stage has them, the Super model does not)
    an = ankle_names or {'l': ('knee_l', 'ankle_l'), 'r': ('knee_r', 'ankle_r')}
    need_ankles = all(an[s][1] in sn for s in 'lr') and not any(an[s][1] in en for s in 'lr') and all(an[s][0] in en for s in 'lr') and not exframes
    draws = AK.sim(em.sbc_cmds)
    fitT = None
    if need_ankles:
        # left shoe of the Super model in world rest space, and the stage's (ankle + its children, shoe texture) in world rest space
        kn = en.index(an['l'][0]); ank_s = sn.index(an['l'][1]); A_w = Ws[ank_s][3, :3]
        E_pts = []
        for shp, mat, s2n, cur in draws:
            if mat is None or not foot_tex(e_t2m.get(mat, '')): continue
            for c, ps, sl, v in AK.decode(em.shps[shp]['dl']):
                node = cur if sl is None else s2n.get(sl)
                if v is not None and node == kn: E_pts.append((np.r_[np.array(v, float) / 4096, 1] @ We[kn])[:3])
        s_t2mi = {}
        for nm, lst, _ in sm.tex2mat:
            for k in lst: s_t2mi[k] = nm
        kids = {ank_s} | {k for k, p in spar.items() if p == ank_s and k != ank_s}
        S_pts = []
        for shp, mat, s2n, cur in AK.sim(sm.sbc_cmds):
            if mat is None or not foot_tex(s_t2mi.get(mat, '')): continue
            for c, ps, sl, v in AK.decode(sm.shps[shp]['dl']):
                node = cur if sl is None else s2n.get(sl)
                if v is not None and node in kids: S_pts.append((np.r_[np.array(v, float) / 4096, 1] @ Ws[node])[:3])
        E0 = np.array(E_pts) - A_w; S0 = np.array(S_pts) - A_w
        th, dy, dz, err = AK.fit(E0, S0)
        fitT = (AK.rot(th), np.array([0, dy, dz])); global LAST_FIT; LAST_FIT = fitT
        if verbose: print('  shoe fit (world): pitch %.1f, offset (%.2f, %.2f), fit %.3f (%d / %d points)' % (th, dy, dz, err, len(E0), len(S0)))
    slot_of = {}
    for i, c, b in em.sbc_cmds:
        if c in (0x26, 0x66): slot_of[b[1]] = b[4]
    free = em.firstUnusedMtx; new_slot = {'l': free, 'r': free + 1} if need_ankles else {}
    side_of_knee = {en.index(an[s][0]): s for s in 'lr'} if need_ankles else {}
    newdl = {}
    S_texd = {t[0]: t for t in S.tex['texs']}; E_texd = {t[0]: t for t in E.tex['texs']}
    def uvscale(mat):   # the stage texture can be smaller (Rush's easy models: 64 for 128): texture coordinates scale with it
        et = e_t2m.get(mat)
        if et is None or tex_map.get(et) not in S_texd: return 1.0, 1.0
        ep, sp = E_texd[et][1], S_texd[tex_map[et]][1]
        return (8 << ((sp >> 20) & 7)) / (8 << ((ep >> 20) & 7)), (8 << ((sp >> 23) & 7)) / (8 << ((ep >> 23) & 7))
    for shp, mat, s2n, cur in draws:
        foot = mat is not None and foot_tex(e_t2m.get(mat, ''))
        usx, usy = uvscale(mat)
        cmds = AK.decode(em.shps[shp]['dl']); out = []
        def tgt(node):
            if node is None: return None
            if foot and node in side_of_knee:
                return ('ankle', side_of_knee[node])
            return ('node', node)
        t0 = tgt(cur)
        if t0 and t0[0] == 'ankle' and any(e[2] is None and e[3] is not None for e in cmds): out.append([0x14, [new_slot[t0[1]]]])
        for c, ps, sl, v in cmds:
            node = cur if sl is None else s2n.get(sl); t = tgt(node)
            if c == 0x14:
                out.append([0x14, [new_slot[t[1]]]] if t and t[0] == 'ankle' else [c, ps]); continue
            if t is None or node in drop:
                out.append([c, ps] if v is None else [0x23, [(v[0] & 0xFFFF) | ((v[1] & 0xFFFF) << 16), v[2] & 0xFFFF]]); continue
            if t[0] == 'ankle':
                s = t[1]; ka = sn.index(an[s][1]); A_w = Ws[ka][3, :3]
                def P(p):
                    pw = (np.r_[p, 1] @ We[node])[:3]
                    pf = fitT[0] @ (pw - A_w) + fitT[1] + A_w
                    return (np.r_[pf, 1] @ Wsi[ka])[:3]
                def Rn(n): return (fitT[0] @ (n @ We[node][:3, :3])) @ Wsi[ka][:3, :3]
            else:
                M = We[node] @ Wsi[nmap[node]]
                def P(p, M=M): return (np.r_[p, 1] @ M)[:3]
                def Rn(n, M=M): return n @ M[:3, :3]
            if c == 0x22 and (usx != 1.0 or usy != 1.0):
                su = s16(ps[0]); tv = s16(ps[0] >> 16); su = int(round(su * usx)); tv = int(round(tv * usy))
                out.append([0x22, [(su & 0xFFFF) | ((tv & 0xFFFF) << 16)]]); continue
            if c == 0x21:
                n = np.array([s10(ps[0]), s10(ps[0] >> 10), s10(ps[0] >> 20)], float) / 512
                n = Rn(n); n = n / max(1e-6, np.linalg.norm(n)) * 511
                n = np.clip(np.round(n), -511, 511).astype(int)
                out.append([0x21, [(n[0] & 1023) | ((n[1] & 1023) << 10) | ((n[2] & 1023) << 20)]]); continue
            if v is not None:
                q = [int(round(x)) for x in P(np.array(v, float) / 4096) * 4096]
                assert all(-32768 <= x < 32768 for x in q), q
                out.append([0x23, [(q[0] & 0xFFFF) | ((q[1] & 0xFFFF) << 16), q[2] & 0xFFFF]]); continue
            out.append([c, ps])
        newdl[shp] = AK.pack(out)
    # SBC: joints renumbered to the stage's; ankles after the knees; extra visibility variants
    sbc = bytearray()
    cmds = N.sbc_parse(em.sbc)
    k = 0
    while k < len(cmds):
        i, c, b = cmds[k]; b = bytearray(b)
        if c == 0x02: b[1] = nmap.get(b[1], b[1])
        elif c in (0x06, 0x26, 0x46, 0x66):
            if b[1] in drop: b = bytearray(len(b))
            else: b[1] = nmap[b[1]]; b[2] = nmap.get(b[2], b[2])
        elif c in (0x07, 0x27, 0x47, 0x67, 0x08, 0x28, 0x48, 0x68): b[1] = nmap.get(b[1], b[1])
        sbc += b
        if need_ankles and c in (0x26, 0x66) and cmds[k][2][1] in side_of_knee:
            s = side_of_knee[cmds[k][2][1]]
            sbc += bytes([0x26, sn.index(an[s][1]), nmap[cmds[k][2][1]], 0, new_slot[s], 0x03, cmds[k][2][4]])
        if c == 0x02 and vis_family:
            # the group drawn under this visibility joint: up to the next visibility / joint command
            j = k + 1; grp = bytearray()
            while j < len(cmds) and cmds[j][1] not in (0x02, 0x06, 0x26, 0x46, 0x66, 0x01): grp += cmds[j][2]; j += 1
            src = sn[nmap.get(cmds[k][2][1], cmds[k][2][1])]
            extra = [x for x in vis_family.get(src, []) if x in sn]
            sbc += grp
            for x in extra: sbc += bytes([0x02, sn.index(x), 0x01]) + grp
            if extra: sbc += bytes(b)       # (the group's own visibility back for what follows)
            k = j; continue
        k += 1
    sbc = bytes(sbc)
    # model: Super header + info (stage joint count, matrix slots) + stage joint table + Super [SBC .. end]; new SBC / DLs after
    mo = em.ofs
    info = bytearray(ed[mo + 20: mo + 64]); info[3] = sm.numNode; info[6] = free + (2 if need_ankles else 0)
    s_nodes = sd[sm.node_dict_ofs: sm.ofs + sm.ofsSbc]
    dl0 = min(sh['dl_ofs'] for sh in em.shps)                      # (all display lists are rewritten: the old ones are left out)
    tail = bytearray(ed[mo + em.ofsSbc: dl0])
    if exframes:
        newdl = {}; tail = bytearray(ed[mo + em.ofsSbc: mo + em.size])   # (the Super display lists as they are)
        blk = bytearray(s_nodes); data = N.u16(blk, 6); unit = N.u16(blk, data)
        for e, k in nmap.items():
            nd = em.nodes[e]; rec = ed[nd['ofs']: nd['end']]
            blk += bytes((-len(blk)) % 4); struct.pack_into('<I', blk, data + 4 + unit * k, len(blk)); blk += rec
        s_nodes = bytes(blk)
    body = bytearray(20) + info + s_nodes; body += bytes((-len(body)) % 4)
    d_ = len(body) - em.ofsSbc
    model = bytearray(struct.pack('<5I', 0, em.ofsSbc + d_, em.ofsMat + d_, em.ofsShp + d_, (em.ofsEvp + d_) if em.ofsEvp else 0)) + body[20:] + tail
    model += bytes((-len(model)) % 4); struct.pack_into('<I', model, 4, len(model)); model += sbc
    for shp, dl in newdl.items():
        model += bytes((-len(model)) % 4); so = (em.shps[shp]['ofs'] - mo) + d_
        struct.pack_into('<II', model, so + 8, len(model) - so, len(dl)); model += dl
    model += bytes((-len(model)) % 4); struct.pack_into('<I', model, 0, len(model))
    # material binds and texture / palette copies
    smat_ofs = {}
    for mi, mdl in enumerate(S.models):
        for kk, m in enumerate(mdl.mats): smat_ofs[(mi, kk)] = m['ofs']
    S_tex = {t[0]: t for t in S.tex['texs']}
    def stage_mat_for(stex):
        for mi, mdl in enumerate(S.models):
            for nm, lst, _ in mdl.tex2mat:
                if nm == stex and lst: return (mi, lst[0])
        raise SystemExit('no stage material for ' + stex)
    binds = []
    for kk, m in enumerate(em.mats):
        et = e_t2m.get(kk)
        if et is None: continue
        binds.append(((m['ofs'] - mo) + d_, stage_mat_for(tex_map[et])))
    copies = []
    tdo = E.tex['ofs'] + E.tex['texDataOfs']; pdo = E.tex['ofs'] + E.tex['plDataOfs']
    sdo = S.tex['ofs'] + S.tex['plDataOfs']
    E_pl = {p[0]: p for p in E.tex['pls']}; S_pl = {q[0]: q for q in S.tex['pls']}
    for nm, p, _, _ in E.tex['texs']:
        size, fmt, w, h = tex_size(p); data = ed[tdo + ((p & 0xFFFF) << 3): tdo + ((p & 0xFFFF) << 3) + size]
        pa = E_pl[(nm + '_pl')[:16]][1] << 3; nxt = sorted([q[1] << 3 for q in E.tex['pls'] if (q[1] << 3) > pa] + [E.tex['plSize']])[0]
        pdata = ed[pdo + pa: pdo + nxt]
        st = tex_map[nm]; sp = S_tex[st][1]; ssize, sfmt, sw, sh = tex_size(sp)
        if (sw, sh) != (w, h):   # smaller stage texture: every k-th texel
            bpp0 = {1: 8, 2: 2, 3: 4, 4: 8, 6: 8, 7: 16, 5: 2}[fmt]; assert bpp0 in (2, 4, 8) and w % sw == 0 and h % sh == 0, (nm, w, h, sw, sh)
            per0 = 8 // bpp0; mask0 = (1 << bpp0) - 1; px0 = [(b >> (bpp0 * j)) & mask0 for b in data for j in range(per0)]
            kx, ky = w // sw, h // sh; px1 = [px0[(y * ky) * w + x * kx] for y in range(sh) for x in range(sw)]
            data = bytes(sum(px1[i * per0 + j] << (bpp0 * j) for j in range(per0)) for i in range(len(px1) // per0)); w, h = sw, sh
            print('  %s: %dx%d texels taken down to the stage %dx%d' % (nm, w * kx, h * ky, sw, sh))
        spa = S_pl[(st + '_pl')[:16]][1] << 3; cap = sorted([q[1] << 3 for q in S.tex['pls'] if (q[1] << 3) > spa] + [S.tex['plSize']])[0] - spa
        trans = bool((sp >> 29) & 1)
        if fmt in (2, 3, 4) and sfmt in (2, 3, 4) and (fmt != sfmt or len(pdata) > cap):
            bpp = {2: 2, 3: 4, 4: 8}[fmt]; per = 8 // bpp; mask = (1 << bpp) - 1
            px = [(b >> (bpp * j)) & mask for b in data for j in range(per)]
            used = sorted(set(px) | ({0} if trans else set()))
            sbpp = {2: 2, 3: 4, 4: 8}[sfmt]; sper = 8 // sbpp; ncol = min(cap // 2, 1 << sbpp)
            if len(used) > ncol:
                # more colours than the slot holds: nearest of the most used ones
                from collections import Counter
                cnt = Counter(px); keep = ([0] if trans else []) + [u for u, _ in cnt.most_common() if not (trans and u == 0)]
                keep = keep[:ncol]
                col = lambda u: np.array([(struct.unpack_from('<H', pdata, 2 * u)[0] >> s) & 31 for s in (0, 5, 10)], float)
                rmap = {}
                for u in used:
                    if u in keep: rmap[u] = keep.index(u)
                    else: rmap[u] = min(range(len(keep)), key=lambda j: 0 if (trans and keep[j] == 0) and u != 0 else np.sum((col(u) - col(keep[j])) ** 2) + (1e9 if trans and keep[j] == 0 else 0))
                order = keep
                print('  %s: %d colours reduced to %d' % (nm, len(used), len(keep)))
            else:
                order = ([0] if trans else []) + [u for u in used if not (trans and u == 0)]
                rmap = {u: j for j, u in enumerate(order)}
            px = [rmap[v] for v in px]
            data = bytes(sum(px[i * sper + j] << (sbpp * j) for j in range(sper)) for i in range(len(px) // sper))
            pdata = b''.join(pdata[2 * u: 2 * u + 2] for u in order)
            if fmt != sfmt or len(order) < len(used): print('  %s: format %d -> %d (%d colours)' % (nm, fmt, sfmt, len(order)))
        pdata = (bytes(pdata) + bytes(cap))[:cap]
        assert len(data) == ssize, (nm, len(data), ssize)
        smi, smk = stage_mat_for(st)
        copies.append((nm, smi, smk, bytes(data), bytes(pdata), sfmt, sdo + spa))
    for st, smi, smk, fn in (pal_only or ()):
        spa = S_pl[(st + '_pl')[:16]][1] << 3; cap = sorted([q[1] << 3 for q in S.tex['pls'] if (q[1] << 3) > spa] + [S.tex['plSize']])[0] - spa
        old = sd[sdo + spa: sdo + spa + cap]
        new = b''.join(struct.pack('<H', fn(N.u16(old, 2 * j))) for j in range(cap // 2))
        smi, smk = stage_mat_for(st)
        copies.append((st, smi, smk, b'', new, (S_tex[st][1] >> 26) & 7, sdo + spa))
    if verbose: print('  joints', {en[k]: sn[v] for k, v in nmap.items() if en[k] != sn[v]}, 'dropped', [en[k] for k in drop], 'ankles', need_ankles)
    return bytes(model), [(a, b2[0], b2[1]) for a, b2 in binds], copies, smat_ofs, sm.ofs, None

def float_anim(stage_file, stage_idx, ex_file, ex_bca, loop, fit=None, ankle_names=None, lift=0.45, hip='hip', idle=None):
    """The boss flight loop for the stage skeleton: every stage joint's world pose follows the matching Super joint's (through the
    rest-pose change of frame, as the vertices were carried), unmatched joints keep their rest pose (ankles: the shoes' modelled
    pointed pose); the whole body is raised to the stage hip height + lift. Written with one sample per frame (animtool.write)."""
    from animtool import Anim, local_mats, world_mats
    from rest import node_local
    S = N.File(open(stage_file, 'rb').read()); E = N.File(open(ex_file, 'rb').read())
    sm = S.models[stage_idx]; em = E.models[0]
    sn = [n['name'] for n in sm.nodes]; en = [n['name'] for n in em.nodes]
    We0, epar = world(em); Ws0, spar = world(sm)
    an = Anim(ex_bca, loop); nf = an.nf
    We = world_mats(local_mats(an, em), epar)
    emap = {}
    for k, nm in enumerate(en):
        if k == 0: emap[0] = k; continue
        if nm in sn: emap[sn.index(nm)] = k
        elif k == len(en) - 1: emap[len(sn) - 1] = k
        else:
            for a in ALIAS.get(nm, []):
                if a in sn: emap[sn.index(a)] = k
    Wt = np.zeros((nf, len(sn), 4, 4))
    an_ = ankle_names or {'l': ('knee_l', 'ankle_l'), 'r': ('knee_r', 'ankle_r')}
    for n in range(len(sn)):
        if n in emap:
            e = emap[n]; D = Ws0[n] @ np.linalg.inv(We0[e]); Wt[:, n] = np.einsum('ij,fjk->fik', D, We[:, e])
    for s in 'lr':
        if an_[s][1] in sn and sn.index(an_[s][1]) not in emap and an_[s][0] in en and fit is not None:
            ka = sn.index(an_[s][1]); ke = en.index(an_[s][0]); Rf, Tf = fit; A = Ws0[ka][3, :3]
            G = np.eye(4); G[:3, :3] = Rf.T; G[3, :3] = A - A @ Rf.T + Tf
            Dk = Ws0[ka] @ np.linalg.inv(G) @ np.linalg.inv(We0[ke])
            Wt[:, ka] = np.einsum('ij,fjk->fik', Dk, We[:, ke]); emap[ka] = -1
    # facing: Rush 1's stage loops turn the body a quarter turn about the vertical from its rest pose (the idle loop shows it); the boss
    # loop faces as the rest pose: turned the same way
    if idle is not None:
        from animtool import Anim as _A
        pv = sn.index('pelvis') if 'pelvis' in sn else sn.index(hip)
        Wi = world_mats(local_mats(_A(idle[0], idle[1]), sm), spar)[0, pv][:3, :3] @ np.linalg.inv(Ws0[pv][:3, :3])
        x = Wi[0]; yaw = np.arctan2(x[2], x[0]); c, s_ = np.cos(yaw), np.sin(yaw)
        F = np.eye(4); F[:3, :3] = np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]])
        if abs(yaw) > 0.05:
            for n in emap: Wt[:, n] = np.einsum('fij,jk->fik', Wt[:, n], F)
        print('  facing turn %.1f deg' % np.degrees(yaw))
    # raise: the hip at its standing height + lift (the loop flies about the origin)
    hs = sn.index(hip) if hip in sn else 1
    dy = (Ws0[hs][3, 1] + lift) - Wt[:, hs, 3, 1].mean() if hs in emap else 0.0
    Wt[:, :, 3, 1] += dy * np.array([1.0 if n in emap else 0.0 for n in range(len(sn))])[None, :]
    # locals; unmatched joints: rest local (their world follows their parent)
    joints = []
    for n in range(len(sn)):
        p = spar.get(n, n)
        if n not in emap:
            rest = node_local(sm.nodes[n]); Ts = np.repeat(rest[3, :3][None], nf, 0); Rs = np.repeat(rest[:3, :3][None], nf, 0)
        else:
            if p == n or p not in emap and p != n:
                Pw = Ws0[p] if p != n else np.eye(4)
                # parent not driven: its world = its own parent chain at rest... (rare) use the parent's rest world
                Lt = np.einsum('fij,jk->fik', Wt[:, n], np.linalg.inv(Pw))
            else:
                Lt = np.einsum('fij,fjk->fik', Wt[:, n], np.linalg.inv(Wt[:, p]))
            Rs = Lt[:, :3, :3].copy(); Ts = Lt[:, 3, :3].copy()
            for f in range(nf):
                U, _, Vt = np.linalg.svd(Rs[f]); Rs[f] = U @ Vt
        joints.append((Ts, Rs))
    return __import__('animtool').write(nf, joints), nf, dy
