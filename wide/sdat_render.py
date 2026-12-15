"""m289: render one sound effect from the user's own game ROM (Nitro SDAT) to a stereo int16 array.

The super-transformation sound is not shipped with the build: it is made on the user's machine from the Sonic Rush ROM they
supply (SE_Item in the Game_SE sequence archive; Rush Adventure: SE_Item_on) and cached next to the exe. This is a small
NNS sequence player for sound-effect use: one or more tracks of notes / rests / instrument switches, portamento, pitch sweep,
vibrato (pitch / volume / pan), volume / expression / pan / tempo / transpose / pitch bend, and the three instrument kinds
(PCM / ADPCM samples, PSG square, PSG noise) with the DS envelope (attack / decay / sustain / release, 5.2 ms updates).
Uses ndspy (GPL-3.0, wide/ndspy) to read the ROM, the SDAT and its sequence archive / bank / wave archive.
"""
import os, sys, math
import numpy as np

UPD = 64 * 2728 / 33513982.0          # sequencer / envelope update period (s), ~5.2095 ms
SIL = -92544                          # envelope floor (-723 << 7)
ATK_TAB = [0x00, 0x01, 0x05, 0x0E, 0x1A, 0x26, 0x33, 0x3F, 0x49, 0x54, 0x5C, 0x64, 0x6D, 0x74, 0x7B, 0x7F, 0x84, 0x89, 0x8F]

def _atk(v): return ATK_TAB[v - 109] if v >= 109 else 255 - v
def _fall(v):
    if v == 127: return 0xFFFF
    if v == 126: return 0x3C00
    if v < 50: return v * 2 + 1
    return 0x1E00 // (126 - v)
def _db(v):   # 0..127 -> attenuation in 0.1 dB (squared curve, as the NNS tables)
    v = max(0, min(127, int(v)))
    return -723 if v == 0 else max(-723, int(round(200 * math.log10((v / 127.0) ** 2))))
def _sust(v): return _db(v) << 7

def _adpcm(data):   # IMA ADPCM (SWAV type 2): 4-byte header (initial sample, index)
    idx_tab = [-1, -1, -1, -1, 2, 4, 6, 8] * 2
    steps = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767]
    s = int.from_bytes(data[0:2], 'little', signed=True); ix = max(0, min(88, data[2])); out = []
    for b in data[4:]:
        for n in (b & 15, b >> 4):
            st = steps[ix]; d = st >> 3
            if n & 1: d += st >> 2
            if n & 2: d += st >> 1
            if n & 4: d += st
            s = max(-32768, min(32767, s - d if n & 8 else s + d)); out.append(s); ix = max(0, min(88, ix + idx_tab[n]))
    return np.array(out, np.float64)

def _wave_pcm(w):
    t = int(w.waveType)
    if t == 0: return np.frombuffer(bytes(w.data), np.int8).astype(np.float64) * 256
    if t == 1: return np.frombuffer(bytes(w.data), np.int16).astype(np.float64)
    return _adpcm(bytes(w.data))

class _Voice:
    def __init__(s): s.on = True; s.env = SIL; s.phase = 'a'; s.t = 0.0; s.dur = 0; s.pos = 0.0; s.noise = 0x7FFF

def render(rom_path, names=('SE_Item', 'SE_Item_on'), rate=48000, max_s=3.0):
    """Returns (int16 stereo array, name) or (None, reason)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path: sys.path.insert(0, here)
    import ndspy.rom, ndspy.soundArchive
    rom = ndspy.rom.NintendoDSRom.fromFile(rom_path)
    paths = []
    def walk(f, p=''):
        for n in f.files: paths.append(p + n)
        for n, sub in f.folders: walk(sub, p + n + '/')
    walk(rom.filenames)
    sdats = [p for p in paths if p.lower().endswith('.sdat')]
    sdats.sort(key=lambda p: (0 if '/z1s/' in p or 'z11' in p else 1, p))
    for sp in sdats:
        try: sd = ndspy.soundArchive.SDAT(rom.getFileByName(sp))
        except Exception: continue
        for an, arc in sd.sequenceArchives:
            if arc is None: continue
            seqs = dict(arc.sequences)
            for nm in names:
                if nm in seqs and seqs[nm] is not None:
                    if not arc.parsed: arc.parse()
                    return _play(sd, arc, seqs[nm], rate, max_s), '%s:%s/%s' % (sp, an, nm)
    return None, 'no %s in this ROM' % '/'.join(names)

def _play(sd, arc, seq, rate, max_s):
    ev = arc.events; i0 = next(k for k, e in enumerate(ev) if e is seq.firstEvent)
    bank = sd.banks[seq.bankID][1]; swars = [sd.waveArchives[w][1] if w != 0xFFFF and w < len(sd.waveArchives) else None for w in bank.waveArchiveIDs]
    nupd = int(max_s / UPD); spu = rate * UPD; out = np.zeros((int(nupd * spu) + rate, 2))
    seqvol = _db(seq.volume)
    tracks = [{'i': i0, 'wait': 0, 'prog': 0, 'vol': 127, 'expr': 127, 'pan': 64, 'tempo': 120, 'trans': 0, 'bend': 0, 'brange': 2,
               'porta': False, 'pkey': 60, 'ptime': 0, 'sweep': 0, 'mdepth': 0, 'mspeed': 16, 'mtype': 0, 'mrange': 1, 'mdelay': 0,
               'notewait': True, 'done': False, 'cnt': 0}]
    voices = []; tempo_acc = 0
    def note_on(tr, key, vel, dur):
        ins = bank.instruments[tr['prog']] if tr['prog'] < len(bank.instruments) else None
        if ins is None: return
        nd = getattr(ins, 'noteDefinition', None)
        if nd is None:   # range / regional: pick by key
            defs = getattr(ins, 'noteDefinitions', None) or []
            if hasattr(ins, 'firstPitch'): k_ = key - ins.firstPitch; nd = defs[k_] if 0 <= k_ < len(defs) else None
            elif hasattr(ins, 'regions'):
                for rg in ins.regions:
                    if key <= rg.lastPitch: nd = rg.noteDefinition; break
        if nd is None: return
        v = _Voice(); v.key = key; v.vel = vel; v.dur = dur; v.tr = tr; v.nd = nd; v.type = int(nd.type)
        o_ = lambda k, d: tr.get('ovr_' + k, 255) if tr.get('ovr_' + k, 255) != 255 else d
        v.atk = _atk(o_('Att', nd.attack)); v.dec = _fall(o_('Dec', nd.decay)); v.sus = _sust(o_('Sus', nd.sustain)); v.rel = _fall(o_('Rel', nd.release))
        sw = tr['sweep'] + ((tr['pkey'] - key) << 6 if tr['porta'] else 0)
        v.sweep0 = sw; v.sweeplen = (tr['ptime'] * tr['ptime'] * abs(sw)) >> 11 if tr['ptime'] else dur * 2; v.sweepn = 0
        v.lfo = 0; v.lfodelay = tr['mdelay']
        if v.type == 1:
            ws = swars[nd.waveArchiveIDID] if nd.waveArchiveIDID < len(swars) else None
            if ws is None or nd.waveID >= len(ws.waves): return
            w = ws.waves[nd.waveID]; v.pcm = _wave_pcm(w); v.srate = w.sampleRate; v.loop = bool(w.isLooped); v.loopofs = w.loopOffset * (4 if int(w.waveType) == 0 else 2 if int(w.waveType) == 1 else 8) - (8 if int(w.waveType) == 2 else 0)
        voices.append(v)
        if tr['porta']: tr['pkey'] = key
    for u in range(nupd):
        tempo_acc += tracks[0]['tempo']
        while tempo_acc >= 240:
            tempo_acc -= 240
            for tr in tracks:
                if tr['done']: continue
                if tr['wait'] > 0: tr['wait'] -= 1
                while tr['wait'] <= 0 and not tr['done']:
                    if tr['i'] >= len(ev): tr['done'] = True; break
                    e = ev[tr['i']]; tr['i'] += 1; n = type(e).__name__
                    if n == 'NoteSequenceEvent':
                        note_on(tr, e.pitch + tr['trans'], e.velocity, e.duration)
                        if tr['notewait']: tr['wait'] = e.duration
                    elif n == 'RestSequenceEvent': tr['wait'] = e.duration
                    elif n == 'InstrumentSwitchSequenceEvent': tr['prog'] = e.instrumentID
                    elif n == 'EndTrackSequenceEvent': tr['done'] = True
                    elif n == 'PortamentoFromSequenceEvent': tr['pkey'] = e.value; tr['porta'] = True
                    elif n == 'PortamentoOnOffSequenceEvent': tr['porta'] = bool(e.value)
                    elif n == 'PortamentoDurationSequenceEvent': tr['ptime'] = e.value
                    elif n == 'SweepPitchSequenceEvent': tr['sweep'] = e.value
                    elif n == 'VibratoDepthSequenceEvent': tr['mdepth'] = e.value
                    elif n == 'VibratoSpeedSequenceEvent': tr['mspeed'] = e.value
                    elif n == 'VibratoTypeSequenceEvent': tr['mtype'] = int(e.value)
                    elif n == 'VibratoRangeSequenceEvent': tr['mrange'] = e.value
                    elif n == 'VibratoDelaySequenceEvent': tr['mdelay'] = e.value
                    elif n == 'TrackVolumeSequenceEvent': tr['vol'] = e.value
                    elif n in ('AttackRateSequenceEvent', 'DecayRateSequenceEvent', 'SustainRateSequenceEvent', 'ReleaseRateSequenceEvent'): tr['ovr_' + n[:3]] = e.value
                    elif n == 'PortamentoSequenceEvent': tr['porta'] = True; tr['pkey'] = e.value
                    elif n == 'ExpressionSequenceEvent': tr['expr'] = e.value
                    elif n == 'PanSequenceEvent': tr['pan'] = e.value
                    elif n == 'TempoSequenceEvent': tr['tempo'] = e.value
                    elif n == 'TransposeSequenceEvent': tr['trans'] = e.value
                    elif n == 'PitchBendSequenceEvent': tr['bend'] = e.value
                    elif n == 'PitchBendRangeSequenceEvent': tr['brange'] = e.value
                    elif n == 'MonoPolySequenceEvent': tr['notewait'] = int(e.value) == 1
                    elif n == 'BeginTrackSequenceEvent':
                        t2 = dict(tr); t2['i'] = next((k for k, x in enumerate(ev) if x is e.firstEvent), len(ev)); t2['wait'] = 0; t2['done'] = False; tracks.append(t2)
                    elif n in ('DefineTracksSequenceEvent',): pass
                    else: pass   # (unsupported events: ignored)
            for v in voices:
                if v.on and v.phase != 'r' and v.dur > 0:
                    v.dur -= 1
                    if v.dur <= 0: v.phase = 'r'
        if all(t['done'] for t in tracks) and not any(v.on for v in voices) and u > 4: nupd = u; break
        s0 = int(u * spu); s1 = int((u + 1) * spu); n_ = s1 - s0
        for v in voices:
            if not v.on: continue
            if v.phase == 'a':
                v.env = (v.atk * v.env) >> 8
                if v.env >= -1 or v.atk == 0: v.env = 0; v.phase = 'd'
            elif v.phase == 'd':
                v.env -= v.dec
                if v.env <= v.sus: v.env = v.sus; v.phase = 's'
            elif v.phase == 'r':
                v.env -= v.rel
            if v.env <= SIL: v.on = False; continue
            tr = v.tr
            # pitch (1/64 semitone): sweep + bend + vibrato
            sw = 0
            if v.sweeplen > 0 and v.sweepn < v.sweeplen: sw = v.sweep0 * (v.sweeplen - v.sweepn) // v.sweeplen; v.sweepn += 1
            lfo = 0.0
            if tr['mdepth']:
                if v.lfodelay > 0: v.lfodelay -= 1
                else: v.lfo = (v.lfo + (tr['mspeed'] << 6)) & 0x7FFF; lfo = math.sin(2 * math.pi * v.lfo / 32768.0) * tr['mdepth'] * tr['mrange']
            p = (v.key - v.nd.pitch) * 64 + sw + (tr['bend'] * tr['brange'] * 64) // 128 + (lfo / 2 if tr['mtype'] == 0 else 0)
            att = (v.env >> 7) + _db(v.vel) + _db(tr['vol']) + _db(tr['expr']) + seqvol + (lfo / 8 if tr['mtype'] == 1 else 0)
            amp = 10 ** (max(-723, att) / 200.0)
            pan = max(0, min(127, tr['pan'] + v.nd.pan - 64 + (lfo / 4 if tr['mtype'] == 2 else 0))) / 127.0
            gl, gr = math.cos(pan * math.pi / 2), math.sin(pan * math.pi / 2)
            if v.type == 2:   # PSG square: 8 steps, duty (n+1)/8; root key = 261.63 Hz
                f = 261.6256 * 2 ** (p / 768.0); ph = v.pos + np.arange(n_) * f / rate; v.pos = (v.pos + n_ * f / rate) % 1.0
                sig = np.where((ph % 1.0) * 8 < (int(v.nd.dutyCycle) + 1), 1.0, -1.0) * 0x7FFF
            elif v.type == 3:   # PSG noise (LFSR at 8x the note clock)
                f = 261.6256 * 2 ** (p / 768.0) * 8; sig = np.empty(n_); acc = v.pos
                for k in range(n_):
                    acc += f / rate
                    while acc >= 1: acc -= 1; bit = v.noise & 1; v.noise >>= 1; v.noise ^= 0x6000 if bit else 0
                    sig[k] = 0x7FFF if v.noise & 1 else -0x7FFF
                v.pos = acc
            else:
                f = v.srate * 2 ** (p / 768.0); idx = v.pos + np.arange(n_) * f / rate; L = len(v.pcm)
                if v.loop and L > v.loopofs > 0: idx = np.where(idx >= L, v.loopofs + (idx - v.loopofs) % (L - v.loopofs), idx); v.pos = idx[-1] + f / rate
                else: v.pos += n_ * f / rate
                ok = idx < L - 1; sig = np.zeros(n_); ii = idx[ok].astype(int); fr = idx[ok] - ii; sig[ok] = v.pcm[ii] * (1 - fr) + v.pcm[ii + 1] * fr
                if not v.loop and v.pos >= L: v.on = False
            out[s0:s1, 0] += sig * amp * gl; out[s0:s1, 1] += sig * amp * gr
    out = out[:int(nupd * spu)]
    nz = np.flatnonzero(np.abs(out).max(1) > 8); out = out[: nz[-1] + 1] if len(nz) else out
    return np.clip(np.round(out * 1.2), -32768, 32767).astype(np.int16)   # (level of the in-game sound as captured)
