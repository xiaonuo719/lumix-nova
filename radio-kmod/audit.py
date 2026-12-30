"""Host-only ABI audit. Reads ELF metadata without inserting any modules."""
import subprocess
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
work = root / ".tmp/radio-kmod"
bp = work / "backports-6.1.145-1"
def check(test, msg):
    if not test:
        sys.exit(msg)

def versions(path):
    return {r[1]:int(r[0],16) for r in (line.split() for line in path.read_text().splitlines())}

stock = versions(work / "stock.tsv")
check(len(stock)==8028 and stock==versions(work / "out/Module.symvers"), "Kernel exports or CRC mismatch")
syms = {r[2][10:] for r in (line.split() for line in (root/"stage1/kallsyms.txt").read_text().splitlines()) if len(r)==3 and r[2].startswith("__ksymtab_")}
check(stock.keys() <= syms, "Missing stock export")
exports = versions(bp/"Module.symvers")
files = sorted(bp.rglob("*.ko"))
check(sorted(x.stem for x in files)==["ath","ath10k_core","ath10k_sdio","cfg80211","compat","mac80211"],"Expected six modules")
check("CPTCFG_NL80211_TESTMODE=y" in (bp/".config").read_text().splitlines(),"testmode disabled")
print("Stock kernel 8028 exports and CRCs matched")
for f in files:
    def run(*args):
        return subprocess.check_output([*args, f],text=True).strip()
    magic=run("/sbin/modinfo","-F","vermagic")
    check(magic=="4.19.124 SMP mod_unload modversions aarch64",magic)
    imports={line.split()[-1] for line in run("nm","-u","--extern-only").splitlines() if line.split()[0]=="U"}
    table={v:int(k,16) for k,v in (line.split() for line in run("/sbin/modprobe","--show-modversions").splitlines())}
    missing=imports-table.keys()
    mismatch=[n for n,v in table.items() if exports.get(n,stock.get(n))!=v]
    check(not missing and not mismatch and "module_layout" in table, f"{f.name} missing={missing} CRC={mismatch}")
    print(f.name,magic,len(table),"version checks OK")
