#!/bin/bash
# Build in a host-only directory. No installation or module loading.
set -euo pipefail
cd "$(dirname "$0")/.."
project=$PWD
scripts=$PWD/radio-kmod
mkdir -p .tmp/radio-kmod dist
cd .tmp/radio-kmod
while read -r hash file; do
  if [[ ! -f $file ]]; then
    case $file in
      backports-*.xz) curl -fsSLO "https://cdn.kernel.org/pub/linux/kernel/projects/backports/stable/v6.1.145/$file" ;;
      *.deb) name=${file%%_*}; version=${file#*_}; apt-get download "$name=${version%_*}" ;;
    esac
  fi
done <"$scripts/sources.sha256"
sha256sum -c "$scripts/sources.sha256"
mkdir -p tool out
while read -r hash file; do
 case $file in
   firmware-*.deb) dpkg-deb -x "$file" fw ;;
   *.deb) dpkg-deb -x "$file" tool ;;
   *.xz) tar -xf "$file" ;;
 esac
done <"$scripts/sources.sha256"
(cd fw/lib/firmware/ath10k/QCA9377/hw1.0 && sha256sum -c "$scripts/firmware.sha256")
ln -sf aarch64-linux-gnu-gcc-12 tool/usr/bin/aarch64-linux-gnu-gcc
printf '#!/bin/sh\nexec bison "$@"\n' >tool/usr/bin/yacc
cp "$scripts/gcc.sh" cc
chmod +x cc tool/usr/bin/yacc
# Kbuild splits absolute paths on spaces. Keep directory fd 9 open.
exec 9< .
export R=/proc/$$/fd/9
M=$HOME/.cache/nova-build/m3
export PATH="$R/tool/usr/bin:$M/tools/usr/bin:$PATH" LD_LIBRARY_PATH="$R/tool/usr/lib/x86_64-linux-gnu"
export BISON_PKGDATADIR=$M/tools/usr/share/bison M4=$M/tools/usr/bin/m4
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
export KLIB_BUILD=$R/out KLIB=$R/modules
if [[ ${REUSE_KERNEL:-0} != 1 ]]; then
 cp "$M/out/.config" out/
 args=(-f Makefile ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- -C "$M/linux-4.19.124" O="$R/out" -j12)
 make "${args[@]}" olddefconfig
 make "${args[@]}" NOSTDINC_FLAGS="-nostdinc -isystem $R/tool/usr/lib/gcc-cross/aarch64-linux-gnu/12/include" vmlinux
fi
test -s out/Module.symvers
sed -i 's/$(MAKE) $(MAKEARGS)/$(MAKE) -f Makefile $(MAKEARGS)/;s|^MAKEARGS += O=.*|MAKEARGS += O=$(KLIB_BUILD)|' out/Makefile
# Compare exactly six address bytes on this 4.19 kernel.
sed -i 's/ether_addr_equal_64bits(hdr->addr3, common->curbssid)/ether_addr_equal(hdr->addr3, common->curbssid)/' backports-6.1.145-1/drivers/net/wireless/ath/main.c
B=$R/backports-6.1.145-1
cd "$B"
cat >defconfigs/nova <<'CFG'
CPTCFG_CFG80211=m
CPTCFG_CFG80211_WEXT=y
CPTCFG_NL80211_TESTMODE=y
CPTCFG_MAC80211=m
CPTCFG_WLAN=y
CPTCFG_WLAN_VENDOR_ATH=y
CPTCFG_ATH10K_SDIO=m
CPTCFG_ATH10K=m
CFG
args=(BACKPORT_DIR="$B" ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu- CC="$R/cc")
make "${args[@]}" clean
make "${args[@]}" CC=cc defconfig-nova
make "${args[@]}" -j8 modules
cd "$R"
test -s stock.tsv || { echo 'No stock ABI table; package withheld.' >&2; exit 1; }
find "$B" -name "*.ko" -exec aarch64-linux-gnu-strip --strip-debug {} \;
python3 -B "$scripts/audit.py" | tee abi.txt
bundle=$(mktemp -d "$R/modules.XXXXXX")
trap 'rm -rf "$bundle"' EXIT
find "$B" -name '*.ko' -exec cp {} "$bundle/" \;
cp abi.txt "$scripts"/{README.md,firmware.sha256} "$bundle/"
(cd "$bundle"; sha256sum *.ko README.md abi.txt firmware.sha256 > SHA256SUMS; tar czf "$project/dist/nova-kmod.tar.gz" .)
