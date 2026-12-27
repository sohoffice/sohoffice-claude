#!/usr/bin/env bash
# Install fleet-status: copy it and background-status's owner_requests.py, background_work.py and deck_count.py to
# ~/.claude/fleet-status/ and register it in ~/.claude/settings.json as a Stop, UserPromptSubmit, SessionStart and
# SessionEnd hook, keeping everything else in that file.
# Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/fleet-status
settings=$HOME/.claude/settings.json

mkdir -p "$dest"
install -m 644 "$here/../background-status/owner_requests.py" "$dest/owner_requests.py"
install -m 644 "$here/../background-status/background_work.py" "$dest/background_work.py"
install -m 644 "$here/../background-status/deck_count.py" "$dest/deck_count.py"
install -m 755 "$here/fleet-status" "$dest/fleet-status"

# Check that it runs before registering it: a subagent's input must print nothing and change nothing.
out=$(echo '{"agent_id":"check","hook_event_name":"Stop"}' | /usr/bin/python3 "$dest/fleet-status" 2>&1)
[ -z "$out" ] || { echo "fleet-status printed unexpected output: $out" >&2; exit 1; }

/usr/bin/python3 - "$settings" "$dest/fleet-status" <<'PY'
import json, os, shlex, stat, sys, tempfile
path, script = sys.argv[1], sys.argv[2]
command = shlex.join(["/usr/bin/python3", script])
settings = json.load(open(path)) if os.path.exists(path) else {}
hooks = settings.setdefault("hooks", {})
for event in ("Stop", "UserPromptSubmit", "SessionStart", "SessionEnd"):
    groups = hooks.setdefault(event, [])
    # Drop any earlier registration of fleet-status, then add this one.
    for group in groups:
        group["hooks"] = [h for h in group.get("hooks", []) if "fleet-status/fleet-status" not in h.get("command", "")]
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
echo "fleet-status is registered as a Stop, UserPromptSubmit, SessionStart and SessionEnd hook in $settings;"
echo "running sessions pick it up at their next turn, with no restart"
