import numpy as np, struct
SH={(0,0):(8,8),(0,1):(16,16),(0,2):(32,32),(0,3):(64,64),(1,0):(16,8),(1,1):(32,8),(1,2):(32,16),(1,3):(64,32),(2,0):(8,16),(2,1):(8,32),(2,2):(16,32),(2,3):(32,64)}
def load(fn):
    raw=open(fn,'rb').read(); rec=4+2048+8; out={}
    for o in range(0,len(raw)-rec+1,rec):
        i=struct.unpack_from('<i',raw,o)[0]; out[i]=(raw[o+4:o+4+2048], struct.unpack_from('<ii',raw,o+2052))
    return out
def pieces(o,eng=0):
    out=[]
    for k in range(128):
        a0,a1,a2=struct.unpack_from('<HHH',o,eng*1024+k*8)
        if (a0&0x300)==0x200: continue
        x=a1&0x1ff; x = x-512 if x>=256 else x; y=a0&0xff
        out.append((k,x,y,SH.get(((a0>>14)&3,(a1>>14)&3)),a2&0x3ff,(a2>>12)&15))
    return out
