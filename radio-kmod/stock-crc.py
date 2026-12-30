"""Read only the stock module ABI checksums on the verified 0274 build."""
import struct
import sys
sys.path.insert(0, "/work")
import hj

symbols = hj.load_kallsyms("/work/kallsyms.txt")
base = symbols["__start___kcrctab"][0]
stop = symbols["__stop___kcrctab_gpl"][0]
start = symbols["__start___ksymtab"][0]
if (base, stop, start) != (0xffffff8008a80db0, 0xffffff8008a88b20, 0xffffff8008a712d0):
    sys.exit("Unexpected ABI table layout")
exports = sorted((a, n[10:]) for n, (a, _) in symbols.items()
                 if n.startswith("__ksymtab_") and start <= a < base)
if len(exports) != (stop-base)//4 or any(a != start+8*i for i,(a,_) in enumerate(exports)):
    sys.exit("Incomplete symbol table")
with hj.HJShell() as shell:
    shell.verify_s5m2x_v27()
    if "Linux version 4.19.124 " not in hj.read_kernel_banner(shell):
        sys.exit("Kernel mismatch")
    data = shell.read_bytes(hj.kva_to_c0(base), stop-base)
    if data != shell.read_bytes(hj.kva_to_c0(base), stop-base):
        sys.exit("Inconsistent ABI checksums")
for (_, name), (crc,) in zip(exports, struct.iter_unpack("<I", data)):
    print(f"0x{crc:08x}\t{name}")
