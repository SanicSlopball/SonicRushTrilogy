import struct
def walk(d,fnt,did,path):
    eo=fnt+8*(did&0xfff); so,fid,_=struct.unpack_from('<IHH',d,eo); p=fnt+so
    while True:
        l=d[p]; p+=1
        if l==0: break
        nm=d[p:p+(l&0x7f)].decode(); p+=l&0x7f
        if l&0x80:
            sub=struct.unpack_from('<H',d,p)[0]; p+=2; yield from walk(d,fnt,sub,path+nm+'/')
        else: yield fid,path+nm; fid+=1
def files(rom):
    d=open(rom,'rb').read(); fnt,fntl,fat,fatl=struct.unpack_from('<IIII',d,0x40)
    return {nm: d[a:b] for fid,nm in walk(d,fnt,0xf000,'') for a,b in [struct.unpack_from('<II',d,fat+8*fid)]}
def lz10(s):
    if s[0]!=0x10: return s
    n=struct.unpack_from('<I',s,0)[0]>>8; o=bytearray(); p=4
    while len(o)<n:
        f=s[p]; p+=1
        for b in range(8):
            if len(o)>=n: break
            if f&(0x80>>b):
                v=s[p]<<8|s[p+1]; p+=2; L=(v>>12)+3; dd=(v&0xfff)+1
                for _ in range(L): o.append(o[-dd])
            else: o.append(s[p]); p+=1
    return bytes(o)
def narc(n):
    p=16; cnt=struct.unpack_from('<H',n,p+8)[0]; fa=p+12; bl=struct.unpack_from('<I',n,p+4)[0]; q=p+bl
    ql=struct.unpack_from('<I',n,q+4)[0]; g=q+ql+8
    # names from BTNF if any
    out=[]
    for k in range(cnt):
        a,b=struct.unpack_from('<II',n,fa+8*k); out.append(n[g+a:g+b])
    names=[]
    try:
        fo=q+8; so=struct.unpack_from('<I',n,fo)[0]; pp=fo+so
        while True:
            l=n[pp]; pp+=1
            if l==0: break
            names.append(n[pp:pp+(l&0x7f)].decode()); pp+=l&0x7f
            if l&0x80: pp+=2
    except Exception: pass
    return out, names
