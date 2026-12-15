import os, sys, struct
import workerlib as wl
ROM="rom/Sonic Rush (USA) (En,Ja,Fr,De,Es,It).nds"
st=sys.argv[1]; N=int(sys.argv[2])
if st!='z11':
    zz,aa=int(st[1])-1,int(st[2])-1; os.environ['SR_POKES']=','.join('%d:22c457c:%x'%(f,(zz*3+aa)<<8) for f in range(803,891,2))
w=wl.Worker('melonDS/wideworker',ROM,0,full=False); sc=wl.Script('s2.txt')
for f in range(N):
    w.send(sc.mask(f)); r=w.recv(); h=r['hdr']
    if f>=1450 and f%25==0: print(f, 'camX %.2f camY %.2f botY %.2f diff %.2f'%(h[2]/256,h[3]/256,h[4]/256,(h[4]-h[3])/256), 'disp %x'%h[6], 'pow %x'%h[5])
w.close()
