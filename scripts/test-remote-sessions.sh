#!/usr/bin/env bash
# Checks the ssh key check and the connection test of scripts/remote_sessions.py with a stub ssh; nothing connects.
# Usage: scripts/test-remote-sessions.sh
set -euo pipefail

scripts=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin"
# The stub: `ssh -G ...` prints $SSH_G; any other ssh fails as an unreachable host does when UNREACHABLE is set.
cat > "$tmp/bin/ssh" <<'EOF'
#!/usr/bin/env bash
[ "$1" = -G ] && { printf '%b' "$SSH_G"; exit 0; }
[ -n "${UNREACHABLE:-}" ] && { echo "ssh: connect to host modern-caffeine port 22: Operation timed out" >&2; exit 255; }
exit 0
EOF
chmod +x "$tmp/bin/ssh"

failed=0
check() {
  local name=$1 want=$2 got
  got=$(PATH="$tmp/bin:$PATH" PYTHONPATH="$scripts" python3 -c '
import sys
from remote_sessions import connect_problem, destination, key_problem
dest = destination("modern-caffeine")
problem = dest is None and "bad name" or key_problem(dest) or connect_problem(dest)
print("ok" if not problem else problem.splitlines()[0])')
  case $got in
    "$want"*) echo "ok: $name" ;;
    *) echo "FAIL: $name: got '$got', want '$want...'"; failed=1 ;;
  esac
}
good='user agent\nidentitiesonly yes\nidentityfile ~/.ssh/agent-modern-caffeine_ed25519\n'
SSH_G=$good check "own key with IdentitiesOnly" "ok"
SSH_G='identityfile ~/.ssh/agent-modern-caffeine_ed25519\n' check "no IdentitiesOnly" "ssh -G agent@modern-caffeine has no 'identitiesonly yes'"
SSH_G='identitiesonly yes\n' check "no identity file" "ssh -G agent@modern-caffeine lists no identity file"
SSH_G="${good}identityfile /Users/x/.ssh/sohoffice-claude_ed25519\n" check "the Claude key added by another block" \
  "ssh -G agent@modern-caffeine uses the Claude key"
SSH_G=$good UNREACHABLE=1 check "unreachable host" "ssh: connect to host modern-caffeine"
SSH_G=$good SOHOFFICE_REMOTE_USER='-oProxyCommand=x' check "an account that looks like an option" "bad name"
exit $failed
