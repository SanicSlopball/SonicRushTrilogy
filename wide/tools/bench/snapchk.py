import sys
# snapchk.py bx.txt...: backdrop snaps (on-screen backdrop move larger than the camera move), horizontal and vertical
for fn in sys.argv[1:]:
    L=[l.split() for l in open(fn)]; n=0; bx=[]; by=[]
    for a,b in zip(L,L[1:]):
        if a[0]!=b[0]: continue
        sc=float(b[4]); m=max(1,int(round(512/sc))); n+=1
        dvx=abs(int(b[1])-int(a[1])); dvy=abs(int(b[2])-int(a[2]))
        d=((int(b[3])-int(a[3]))+m//2)%m-m//2
        if abs(d*sc)>dvx+sc+3: bx.append((b[0],int(b[1]),int(b[2]),d,dvx))
        dy=int(b[5])-int(a[5])
        if abs(dy*sc)>dvy+sc+3: by.append((b[0],int(b[1]),int(b[2]),dy,dvy))
    print(fn,'pairs',n,'xsnaps',len(bx),bx[:5],'ysnaps',len(by),by[:5])
