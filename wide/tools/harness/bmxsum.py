import glob,re,os,sys
for d in sorted(glob.glob('/home/claude/runs/bmx_*')):
    L=''.join(open(f).read() for f in glob.glob(d+'/logs/*'))
    R=open(d+'/run.log').read() if os.path.exists(d+'/run.log') else ''
    kills=len(re.findall('BOSSKILL',L)); crash='CRASH' in L
    hg=len(re.findall('HEAPGUARD f\\d+ heap',L)); ig=len(re.findall('ITCMGUARD',L))
    sc=re.search(r"scenes seen: (\{.*?\})",R); pcs=re.findall(r'A9PC f(\d+) pc (\w+)',L)
    done='frames in' in R
    print(os.path.basename(d),'done' if done else 'RUN','kills',kills,'crash',crash,'heapfix',hg,'itcm',ig,sc.group(1) if sc else '', pcs[-1] if pcs else '')
