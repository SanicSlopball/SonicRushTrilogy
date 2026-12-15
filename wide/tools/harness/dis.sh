#!/bin/bash
# dis.sh RAMDUMP START END : ARM disassembly of a RAM dump range (addresses 0x02xxxxxx)
python3 -c "
import sys; d=open('$1','rb').read(); s=int('$2',16)-0x02000000; e=int('$3',16)-0x02000000; open('/tmp/claude-0/dis.bin','wb').write(d[s:e])"
llvm-objcopy -I binary -O elf32-littlearm --rename-section=.data=.text,code /tmp/claude-0/dis.bin /tmp/claude-0/dis.o
llvm-objdump -d --triple=armv5te /tmp/claude-0/dis.o | grep -E "^ +[0-9a-f]+:" | python3 -c "
import sys
for l in sys.stdin:
    p=l.split(':',1); a=int(p[0],16)+int('$2',16); r=p[1].strip().split(None,1); print('%08x %s'%(a, r[1] if len(r)>1 else ''))"
