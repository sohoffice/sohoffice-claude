#!/usr/bin/env bash
# Checks how skills/pr-review/run-review.sh picks a reviewer when Codex's sandbox does or does not start, with stub
# codex and claude commands; no real reviewer runs. Usage: scripts/test-run-review.sh
set -euo pipefail

script=$(cd "$(dirname "$0")/.." && pwd)/skills/pr-review/run-review.sh
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin"
echo prompt > "$tmp/prompt.md"
printf '{"effort":"high","reviewers":[{"tool":"codex","model":"m"},{"tool":"claude","model":"m"}]}\n' > "$tmp/reviewers.json"

# The stub codex: `codex sandbox ...` fails as bwrap does when SANDBOX=broken; `codex exec` writes a review whose
# command output quotes a bwrap error, as a review reading an old log would.
cat > "$tmp/bin/codex" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = sandbox ]; then
  [ "${SANDBOX:-}" = broken ] && { echo "bwrap: setting up uid map: Permission denied" >&2; exit 1; }
  exit 0
fi
while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done
echo "bwrap: setting up uid map: Permission denied"
echo APPROVED > "$out"
EOF
printf '#!/bin/sh\necho APPROVED\n' > "$tmp/bin/claude"
chmod +x "$tmp/bin/codex" "$tmp/bin/claude"

failed=0
check() {
  local name=$1 want=$2 got
  got=$(PATH="$tmp/bin:$PATH" PR_REVIEW_REVIEWERS="$tmp/reviewers.json" "$script" "$tmp/prompt.md" "$tmp/out.md" | head -1)
  if [ "$got" = "$want" ]; then echo "ok: $name"; else echo "FAIL: $name: got '$got', want '$want'"; failed=1; fi
}
SANDBOX=ok check "sandbox starts; a quoted bwrap error does not skip Codex" "reviewer: codex m high"
SANDBOX=broken check "sandbox cannot start; Claude runs the round" "reviewer: claude m high"
exit $failed
