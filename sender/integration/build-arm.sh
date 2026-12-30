#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
out=$PWD/../../dist/arm64
cache=$HOME/.cache/nova-build
export PATH="$cache/zig/ziglang:/opt/rocm/llvm/bin:$PATH"
OWLY_SRC=${OWLY_SRC:-$cache/owly}
mkdir -p ../../.tmp
work=$(mktemp -d "$PWD/../../.tmp/owly.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
git -C "${OWLY_SRC:?Set OWLY_SRC to the Owly git checkout}" archive b611c3024924cf9fa20a048dfeaaafd3ce1e39c2 | tar -x -C "$work"
patch -p1 -d "$work" < owly-musl.patch
for patchfile in patches/*.patch; do patch --fuzz=0 -p1 -d "$work" < "$patchfile"; done
cat > "$work/cc-arm" <<'CC'
#!/bin/bash
args=()
for arg; do
  if [[ "$arg" != --target=aarch64-unknown-linux-musl ]]; then args+=("$arg"); fi
done
exec zig cc -target aarch64-linux-musl "${args[@]}"
CC
chmod +x "$work/cc-arm"
export CC_aarch64_unknown_linux_musl="$work/cc-arm" AR_aarch64_unknown_linux_musl=llvm-ar
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld
export CARGO_PROFILE_RELEASE_STRIP=symbols CARGO_PROFILE_RELEASE_OPT_LEVEL=s
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$PWD/../../.tmp/target}"
(cd "$work"; cargo build --locked --release --target aarch64-unknown-linux-musl --bin owly --bin owlyd)
mkdir -p "$out"
cp "$CARGO_TARGET_DIR"/aarch64-unknown-linux-musl/release/{owly,owlyd} OWLY-LICENSE "$out/"
