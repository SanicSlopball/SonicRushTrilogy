import nsbmd as N, struct
def s16(v): v&=0xffff; return v-65536 if v&0x8000 else v
def s10(v): v&=1023; return v-1024 if v&512 else v
def verts(dl):
    """-> list of (cmd_index, slot, x,y,z) absolute (1/4096 units) for every vertex command"""
    out=[]; cur=None; x=y=z=0
    for i,(c,ps) in enumerate(N.dl_parse(dl)):
        if c==0x14: cur=ps[0]&31; continue
        if c==0x23: x,y,z=s16(ps[0]),s16(ps[0]>>16),s16(ps[1])
        elif c==0x24: x,y,z=s10(ps[0])<<6,s10(ps[0]>>10)<<6,s10(ps[0]>>20)<<6
        elif c==0x25: x,y=s16(ps[0]),s16(ps[0]>>16)
        elif c==0x26: x,z=s16(ps[0]),s16(ps[0]>>16)
        elif c==0x27: y,z=s16(ps[0]),s16(ps[0]>>16)
        elif c==0x28: x+=s10(ps[0]);y+=s10(ps[0]>>10);z+=s10(ps[0]>>20)
        else: continue
        out.append((i,cur,x,y,z))
    return out
