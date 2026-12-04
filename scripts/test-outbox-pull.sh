#!/usr/bin/env bash
# Checks that scripts/outbox-pull accepts only shell-safe names, since rsync passes the source path through the
# host's shell. A stub ssh records what would run there; nothing connects. Usage: scripts/test-outbox-pull.sh
set -euo pipefail

script=$(cd "$(dirname "$0")" && pwd)/outbox-pull
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
printf '#!/bin/sh\necho "$@" >> "%s/ran"\nexit 1\n' "$tmp" > "$tmp/ssh"
chmod +x "$tmp/ssh"

failed=0
for name in 'demo; touch pwned #' 'demo space' '$(touch pwned)' '`touch pwned`' 'a|b' 'a&b' "a'b" 'a"b' \
  '.hidden' '../x' 'a/b' ''; do
  rm -f "$tmp/ran"
  rc=0
  RSYNC_RSH="$tmp/ssh" OUTBOX_HOST=h "$script" "$name" "$tmp/dest" > /dev/null 2>&1 || rc=$?
  if [ "$rc" = 2 ] && [ ! -e "$tmp/ran" ]; then echo "ok: refused '$name'"; else echo "FAIL: '$name' (exit $rc)"; failed=1; fi
done
for name in duck-king a.b_c-1; do
  rm -f "$tmp/ran"
  RSYNC_RSH="$tmp/ssh" OUTBOX_HOST=h "$script" "$name" "$tmp/dest-$name" > /dev/null 2>&1 || true
  if grep -q "outbox/$name/" "$tmp/ran" 2>/dev/null; then echo "ok: accepted '$name'"; else echo "FAIL: '$name' not passed on"; failed=1; fi
done
exit $failed
