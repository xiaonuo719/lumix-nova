#!/bin/bash
set -euo pipefail
bin=${1:?pass host binary}
result=$(printf 'search\nselect\nrequest\naccepted\nprogress 50\nprogress 100\ncomplete\n' | "$bin")
grep -q '^progress 50 fill=160$' <<<"$result"
grep -q '^complete fill=320$' <<<"$result"
for state in cancel error; do
  printf 'search\nselect\n%s\n' "$state" | "$bin" | grep -q "^$state "
done
for bad in 'complete' 'search\ncomplete' 'search\nselect\nrequest\naccepted\nprogress 100' \
  'search\nselect\nrequest\naccepted\nprogress 101\ncomplete' \
  'search\nselect\nrequest\naccepted\nprogress 60\nprogress 50\ncomplete' \
  'search\nselect\nrequest\naccepted\nprogress 1x\ncomplete' 'cancel\ncomplete' \
  'search\nselect\nrequest\naccepted\nprogress 0001\ncomplete' 'search\nselect\nrequest\naccepted\nprogress \ncomplete'; do
  if printf '%b\n' "$bad" | "$bin" >/dev/null; then exit 1; fi
done
echo OVERLAY_PASS
