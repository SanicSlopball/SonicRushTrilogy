# probe.py ROM SCRIPT FRAMES OUT [save] : one worker (game camera, hooks as usual), per-frame header + BG scroll lines -> OUT/probe.npz
# RAM dumps: set SR_RAMDUMP_LIST=f1,f2 SR_RAMDUMP_DIR=OUT in the environment (Addendum 90).
import sys, os, numpy as np, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import workerlib as wl
rom, scr, N, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]; os.makedirs(out, exist_ok=True)
env = {'SR_CAPLINE': '1'}
if len(sys.argv) > 5: shutil.copy(sys.argv[5], out + '/t.sav'); env['SR_SAVE'] = out + '/t.sav'
w = wl.Worker(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'melonDS', 'wideworker'), rom, 0, full=True, extra_env=env)
S = wl.Script(scr); H = []; L = []; R = {}
for f in range(N):
    w.send(S.mask(f), S.touch()); r = w.recv(); H.append(r['hdr']); L.append(r['lines'].copy())
    if f % 50 == 0 or os.environ.get('PROBE_RGB_AT', '') and f in [int(x) for x in os.environ['PROBE_RGB_AT'].split(',')]: R[f] = r['rgb'].copy()
w.close()
np.savez_compressed(out + '/probe.npz', hdr=np.array(H), lines=np.array(L), rgbf=np.array(sorted(R)), rgb=np.array([R[k] for k in sorted(R)]))
print('frames', N, 'saved', out)
