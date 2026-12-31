#!/bin/bash
# Bookworm arm64. Only unpack into the lab directory, never install on the host.
set -euo pipefail
cd "$(dirname "$0")"
lab="$PWD/../../../.tmp/hwsim"
cache="${DEB_DIR:-$lab/debs}"
mkdir -p "$cache" "$lab/sysroot"
while read -r hash path; do
  pkg="$cache/${path##*/}"
  if [[ ! -f $pkg ]]; then
    [[ ${OFFLINE:-0} != 1 ]] || { echo "Missing $pkg" >&2; exit 1; }
    curl -fsSL --max-time 90 --retry 2 "https://deb.debian.org/debian/$path" -o "$pkg.part"
    echo "$hash  $pkg.part" | sha256sum -c -
    mv "$pkg.part" "$pkg"
  fi
  echo "$hash  $pkg" | sha256sum -c -
  dpkg-deb -x "$pkg" "$lab/sysroot"
done < debian-arm64.sha256
