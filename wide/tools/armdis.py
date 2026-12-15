import sys, capstone, struct
ram = open(sys.argv[1], 'rb').read(); a0 = int(sys.argv[2], 16); n = int(sys.argv[3]) if len(sys.argv) > 3 else 32
thumb = len(sys.argv) > 4
md = capstone.Cs(capstone.CS_ARCH_ARM, capstone.CS_MODE_THUMB if thumb else capstone.CS_MODE_ARM)
off = a0 - 0x02000000
for ins in md.disasm(ram[off:off + n * 4], a0):
    print('%08x: %s %s' % (ins.address, ins.mnemonic, ins.op_str))
