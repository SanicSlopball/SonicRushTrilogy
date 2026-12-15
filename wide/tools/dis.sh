#!/bin/bash
# dis.sh RAM.elf START END [thumb] : ARM9 disassembly of a main-RAM dump (addresses 0x02xxxxxx)
B=/opt/llvm-mingw/bin; t=armv5te; [ -n "$4" ] && t=thumbv5te
$B/llvm-objdump -D --triple=$t --start-address=$(( $2 - 0x02000000 )) --stop-address=$(( $3 - 0x02000000 )) $1 | grep -E '^\s+[0-9a-f]+:' | python3 -c "
import sys
for l in sys.stdin:
    p=l.split(':',1); a=int(p[0],16)+0x02000000; r=p[1].split('\t'); print('%08x %s' % (a, ' '.join(x.strip() for x in r[1:] if x.strip())))"
