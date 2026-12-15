import sys, os, runpy
from line_profiler import LineProfiler
sys.argv = ['replay.py'] + sys.argv[1:]
wd = os.path.abspath(sys.argv[1]); sys.path.insert(0, wd)
import importlib; wp = importlib.import_module('wideplay')
lp = LineProfiler(); fns = os.environ.get('LP_FN', 'compose_view').split(',')
for f in fns:
    if f in wp.Compositor.__dict__:
        raw = wp.Compositor.__dict__[f]
        if isinstance(raw, staticmethod): setattr(wp.Compositor, f, staticmethod(lp(raw.__func__)))
        else: setattr(wp.Compositor, f, lp(raw))
    else: setattr(wp, f, lp(getattr(wp, f)))
sys.modules['wideplay'] = wp
runpy.run_path(os.path.join(os.path.dirname(__file__), 'replay.py'), run_name='__main__')
lp.print_stats(stream=open(os.environ.get('LP_OUT', '/tmp/lp.txt'), 'w'), output_unit=1e-3)
