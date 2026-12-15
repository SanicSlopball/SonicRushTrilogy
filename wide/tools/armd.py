import capstone,sys
ram=open(sys.argv[1],'rb').read(); base=0x02000000
md=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_ARM); mdt=capstone.Cs(capstone.CS_ARCH_ARM,capstone.CS_MODE_THUMB)
a=int(sys.argv[2],0); n=int(sys.argv[3]) if len(sys.argv)>3 else 40; th=len(sys.argv)>4
m=mdt if th else md
for i in m.disasm(ram[a-base:a-base+n*(2 if th else 4)],a): print('%08x  %s %s'%(i.address,i.mnemonic,i.op_str))
