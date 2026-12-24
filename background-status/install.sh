#!/usr/bin/env bash
# Install background-status: copy it, owner_requests.py and background_work.py to ~/.claude/background-status/
# and register it in ~/.claude/settings.json as a Stop, StopFailure, Interrupt, SessionStart, SessionEnd and
# UserPromptSubmit hook, keeping everything else in that file. Claude Code before 2.1.335 has no Interrupt event.
# Safe to run again; run it after every change. macOS only: it changes cmux tab titles, and cmux runs on macOS.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/background-status
settings=$HOME/.claude/settings.json

[ "$(uname -s)" = Darwin ] || { echo "background-status is for cmux, which runs on macOS only; not installed" >&2; exit 1; }

mkdir -p "$dest"
install -m 644 "$here/owner_requests.py" "$dest/owner_requests.py"
install -m 644 "$here/background_work.py" "$dest/background_work.py"
install -m 755 "$here/background-status" "$dest/background-status"

# Check that it runs before registering it: a subagent's input must print nothing and change nothing.
out=$(echo '{"agent_id":"check","hook_event_name":"Stop"}' | /usr/bin/python3 "$dest/background-status" 2>&1)
[ -z "$out" ] || { echo "background-status printed unexpected output: $out" >&2; exit 1; }

/usr/bin/python3 - "$settings" "$dest/background-status" <<'EOF'
import json, os, shlex, stat, sys, tempfile
path, script = sys.argv[1], sys.argv[2]
command = shlex.join(["/usr/bin/python3", script])
settings = json.load(open(path)) if os.path.exists(path) else {}
hooks = settings.setdefault("hooks", {})
for event in ("Stop", "StopFailure", "Interrupt", "SessionStart", "SessionEnd", "UserPromptSubmit"):
    groups = hooks.setdefault(event, [])
    # Drop any earlier registration of background-status, then add this one.
    for group in groups:
        group["hooks"] = [h for h in group.get("hooks", [])
                          if "background-status/background-status" not in h.get("command", "")]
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
echo "background-status is registered as a Stop, StopFailure, Interrupt, SessionStart, SessionEnd and UserPromptSubmit hook in $settings;"
echo "running sessions pick it up at their next turn, with no restart"
