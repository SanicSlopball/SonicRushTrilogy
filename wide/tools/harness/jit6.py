import pickle, numpy as np, collections, sys
L=pickle.load(open(sys.argv[1],'rb'))
# static objects: entries whose world pos (lag0) recurs; count frames where a matched static object moved by exactly 1-2 px and returns next frame
cx=collections.Counter(); cy=collections.Counter(); n=0
W=[(r[0], r[5]+r[1], r[6]+r[2], r[7]) for r in L]
for a,b,c in zip(W,W[1:],W[2:]):
    if not (b[0]==a[0]+1 and c[0]==b[0]+1): continue
    for i in range(len(a[3])):
        mb=np.flatnonzero(b[3]==a[3][i]); mc=np.flatnonzero(c[3]==a[3][i])
        if not len(mb) or not len(mc): continue
        dbx=b[1][mb]-a[1][i]; dby=b[2][mb]-a[2][i]; kb=np.argmin(np.abs(dbx)+np.abs(dby))
        dcx=c[1][mc]-a[1][i]; dcy=c[2][mc]-a[2][i]; kc=np.argmin(np.abs(dcx)+np.abs(dcy))
        if dcx[kc]==0 and dcy[kc]==0:
            n+=1
            if dbx[kb]!=0 and abs(dbx[kb])<=2: cx['x']+=1
            if dby[kb]!=0 and abs(dby[kb])<=2: cy['y']+=1
print(sys.argv[1], n, dict(cx), dict(cy))
