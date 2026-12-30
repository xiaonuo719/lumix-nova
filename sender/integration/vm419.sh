#!/bin/bash
# Reuse the static ARM64 BusyBox from the 6.1 test. No host package installation.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
pkg=linux-image-4.19.0-0.bpo.9-arm64_4.19.118-2+deb10u1~bpo9+1_arm64.deb
if [[ -n ${KERNEL_DEB:-} ]]; then
  cp "$KERNEL_DEB" "$work/kernel.deb"
else
  curl --fail --location --retry 2 "https://archive.debian.org/debian/pool/main/l/linux-signed-arm64/$pkg" -o "$work/kernel.deb"
fi
(cd "$work"; echo '092f61d25bf125eeae4dfe800f60beff571e25de4a19d3ee8aa2f330051678b2  kernel.deb' | sha256sum -c -)
dpkg-deb -x "$work/kernel.deb" "$work/arm"
mkdir -p "$work/arm/bin"
cp "$ARM_ROOT/bin/busybox" "$work/arm/bin/"
ARM_ROOT="$work/arm" bash "$here/vm.sh"
