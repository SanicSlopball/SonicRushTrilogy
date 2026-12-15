import sys, os, numpy as np, subprocess
for d in sys.argv[1:]:
    t = np.loadtxt(os.path.join(d, 'time.log'), dtype=str, ndmin=2)
    f = t[:, 0].astype(int); tot = t[:, 1].astype(float); cmp_ = t[:, 2].astype(float); sc = t[:, 3]
    st = sc == 'stage'
    if not st.any(): print(os.path.basename(d), 'no stage frames'); continue
    fs = f[st]; ts = tot[st]; cs = cmp_[st]
    i0 = np.argsort(-ts)[:5]
    first = ts[:300]
    au = subprocess.run(['python3', '/home/claude/proj/src81/wide/tools/audsum.py', d], capture_output=True, text=True).stdout.strip()
    print('%-6s frames %4d | total med %.1f p95 %.1f max %.1f | compose med %.1f p95 %.1f | first300 p95 %.1f max %.1f | worst %s' % (os.path.basename(d), len(ts), np.median(ts), np.percentile(ts, 95), ts.max(), np.median(cs), np.percentile(cs, 95), np.percentile(first, 95), first.max(), [(int(fs[k]), round(float(ts[k]))) for k in i0]))
    print('       ', au[8:])
