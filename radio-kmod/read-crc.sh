#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
sys=/sys/class/tty/ttyACM0/device/..
[[ $(cat "$sys/idVendor") == 04da && $(cat "$sys/idProduct") == fffe ]]
mkdir -p .tmp/radio-kmod
docker run --rm --log-driver=none --network=none --read-only --cap-drop=ALL --user 1000:20 --device=/dev/ttyACM0 -v "$PWD/stage1:/work:ro" -v "$PWD/radio-kmod:/audit:ro" --entrypoint python3 jxxghp/moviepilot-v2:latest -B /audit/stock-crc.py >.tmp/radio-kmod/stock.new
mv .tmp/radio-kmod/{stock.new,stock.tsv}
