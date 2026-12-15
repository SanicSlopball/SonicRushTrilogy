import capstone,sys
ram=open('out/snap_001700_mainram.bin','rb').read(); base=0x02000000
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_ARM); mdt=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
def dis(a,before=10,after=14,thumb=False):
    m=mdt if thumb else md; sz=2 if thumb else 4
    s=a-before*sz; out=[]
    for i in m.disasm(ram[s-base:s-base+(before+after)*sz],s):
        out.append('%s%08x  %s %s'%('>>' if i.address==a else '  ',i.address,i.mnemonic,i.op_str))
    return '\n'.join(out)
if __name__=='__main__':
    for a in sys.argv[1:]:
        print('=====',a); print(dis(int(a,0),8,12))
