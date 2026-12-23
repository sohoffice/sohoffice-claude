#!/usr/bin/env bash
# Install idle-guard: copy it to ~/.claude/idle-guard/idle-guard and register it in ~/.claude/settings.json as a
# UserPromptSubmit hook, keeping everything else in that file. Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/idle-guard
settings=$HOME/.claude/settings.json

mkdir -p "$dest"
install -m 755 "$here/idle-guard" "$dest/idle-guard"

# Check that it runs before registering it: a subagent's prompt must print nothing.
out=$(echo '{"agent_id":"check","hook_event_name":"UserPromptSubmit","prompt":"check"}' | /usr/bin/python3 "$dest/idle-guard")
[ -z "$out" ] || { echo "idle-guard printed unexpected output: $out" >&2; exit 1; }

/usr/bin/python3 - "$settings" "$dest/idle-guard" <<'PY'
import json, os, shlex, stat, sys, tempfile
path, script = sys.argv[1], sys.argv[2]
command = shlex.join(["/usr/bin/python3", script])
settings = json.load(open(path)) if os.path.exists(path) else {}
groups = settings.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
# Drop any earlier registration of idle-guard, then add this one.
for group in groups:
    group["hooks"] = [h for h in group.get("hooks", []) if "idle-guard/idle-guard" not in h.get("command", "")]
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
PY
echo "idle-guard is registered as a UserPromptSubmit hook in $settings; restart running sessions to load it"
