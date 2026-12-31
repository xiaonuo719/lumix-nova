#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
base=$PWD/../../..
out=$base/.tmp/hwsim
mkdir -p "$out"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
git -C "${OWLY_SRC:-$HOME/.cache/nova-build/owly}" archive b611c3024924cf9fa20a048dfeaaafd3ce1e39c2 | tar -x -C "$tmp"
mkdir -p "$tmp/crates/owly-radio/examples"
cp sim_peer.rs "$tmp/crates/owly-radio/examples/"
export CARGO_TARGET_DIR="$base/.tmp/target"
export CARGO_TARGET_AARCH64_UNKNOWN_LINUX_MUSL_LINKER=rust-lld
export CARGO_PROFILE_RELEASE_STRIP=symbols CARGO_PROFILE_RELEASE_OPT_LEVEL=s
(cd "$tmp"; cargo build --release --locked --target aarch64-unknown-linux-musl -p owly-radio --example sim_peer)
cp "$CARGO_TARGET_DIR/aarch64-unknown-linux-musl/release/examples/sim_peer" "$out/"
