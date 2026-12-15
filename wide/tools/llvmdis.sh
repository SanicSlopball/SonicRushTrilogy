#!/usr/bin/env bash
# Phase 2 helper: disassemble ARM9 code from a main-RAM dump with llvm-objdump (no capstone needed).
# usage: tools/llvmdis.sh ram.bin START END [thumb]
set -e; R="$1"; S=$(( $2 )); E=$(( $3 )); T=$(mktemp -d)
dd if="$R" of="$T/c.bin" bs=1 skip=$(( S - 0x02000000 )) count=$(( E - S )) status=none
( cd "$T" && llvm-objcopy -I binary -O elf32-littlearm --rename-section=.data=.text,alloc,code,contents c.bin c.o )
llvm-objdump -d --no-show-raw-insn --triple=$([ -n "$4" ] && echo thumbv5te || echo armv5te) --adjust-vma=$S "$T/c.o" | grep -E "^ +[0-9a-f]+:" | sed -E 's/ <_binary[^>]*>//; s/@ imm.*//'
rm -rf "$T"
