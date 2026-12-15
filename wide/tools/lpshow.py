import re,sys
L=open(sys.argv[1]).read().splitlines(); n=int(sys.argv[2]) if len(sys.argv)>2 else 30
rows=[]
for l in L:
    m=re.match(r'\s*(\d+)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+(.*)',l)
    if m: rows.append((float(m.group(3)),int(m.group(1)),int(m.group(2)),m.group(6)[:170]))
rows.sort(reverse=True); print('total ms',sum(r[0] for r in rows))
for r in rows[:n]: print('%8.1f %5d %6d %s'%r)
