"""Single-worker emulation benchmark (Addendum 117): python3 wbench.py WIDEDIR EXE ROM STATEDIR FRAMES [script] [half]
Loads the state at frame 20 and reports per-frame worker time (one worker, game camera)."""
import sys, os, time
wd, exe, rom, sd, n = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
scr = sys.argv[6] if len(sys.argv) > 6 and sys.argv[6] != '-' else None; half = len(sys.argv) > 7
sys.path.insert(0, wd); os.environ['SR_STATE_DIR'] = sd; os.environ.setdefault('SR_CAPLINE', '1')
import numpy as np, workerlib as wl
w = wl.Worker(exe, rom, 0, full=not half, extra_env={'SR_A_HALF': '1'} if half else None)
s = wl.Script(scr) if scr else None; ts = []
x2 = 64 if os.environ.get('X2', '1') == '1' else 0
for f in range(n):
    t = time.perf_counter(); w.send(s.mask(f) if s else 0xFFF, 0, None, None, x2 | ((1 << 29) if f == 20 else 0)); r = w.recv(); ts.append(time.perf_counter() - t)
st=open('/proc/%d/stat'%w.p.pid).read().split(')')[1].split(); ut,stt=int(st[11])/100,int(st[12])/100
thr=len(os.listdir('/proc/%d/task'%w.p.pid))
w.close(); ts = np.array(ts[40:]) * 1000
print('frames %d mean %.2f ms p90 %.2f max %.1f idle %.0f%%' % (len(ts), ts.mean(), np.percentile(ts, 90), ts.max(), (r['hdr'][29] & 0xFFFF) / 10)); print('cpu user %.1fs sys %.1fs threads %d (%.2f ms/f)'%(ut,stt,thr,(ut+stt)*1000/n))
