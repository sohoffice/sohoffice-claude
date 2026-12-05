#!/usr/bin/env bash
# Install role-context: copy it to ~/.claude/role-context/role-context and register it as a SessionStart hook in
# ~/.claude/settings.json, keeping everything else in that file. Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/role-context
settings=$HOME/.claude/settings.json

mkdir -p "$dest"
install -m 755 "$here/role-context" "$dest/role-context"

# Check that it runs before registering it: it prints nothing, or one JSON object (when run from a claude session).
out=$(echo '{}' | /usr/bin/python3 "$dest/role-context" 2>/dev/null)
[ -z "$out" ] || printf '%s' "$out" | /usr/bin/python3 -c 'import json,sys; json.load(sys.stdin)' ||
  { echo "role-context printed unexpected output: $out" >&2; exit 1; }

/usr/bin/python3 - "$settings" "$dest/role-context" <<'EOF'
import json, os, shlex, stat, sys, tempfile
path, script = sys.argv[1], sys.argv[2]
command = shlex.join(["/usr/bin/python3", script])
settings = json.load(open(path)) if os.path.exists(path) else {}
groups = settings.setdefault("hooks", {}).setdefault("SessionStart", [])
# Drop any earlier registration of role-context, then add this one: no matcher, so every start source runs it.
for group in groups:
    group["hooks"] = [h for h in group.get("hooks", []) if "role-context/role-context" not in h.get("command", "")]
groups[:] = [g for g in groups if g.get("hooks")]
groups.append({"hooks": [{"type": "command", "command": command}]})
# mkstemp creates the file 0600; an existing settings file keeps its own mode, which may be private.
fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".settings.json.")
try:
    if os.path.exists(path):
        os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
    with os.fdopen(fd, "w") as f:
        json.dump(settings, f, indent=2, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)
except BaseException:
    os.unlink(tmp)
    raise
EOF
echo "role-context is registered as a SessionStart hook in $settings; restart running sessions to load it"
