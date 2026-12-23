#!/usr/bin/env bash
# Install compact-language: copy it to ~/.claude/compact-language/compact-language and register it in
# ~/.claude/settings.json as a PreCompact hook and a SessionStart hook with matcher compact, keeping everything else
# in that file. Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/compact-language
settings=$HOME/.claude/settings.json

mkdir -p "$dest"
install -m 755 "$here/compact-language" "$dest/compact-language"

# Check that it runs before registering it: a subagent's input must print nothing.
out=$(echo '{"agent_id":"check","hook_event_name":"PreCompact"}' | /usr/bin/python3 "$dest/compact-language")
[ -z "$out" ] || { echo "compact-language printed unexpected output: $out" >&2; exit 1; }

/usr/bin/python3 - "$settings" "$dest/compact-language" <<'EOF'
import json, os, shlex, stat, sys, tempfile
path, script = sys.argv[1], sys.argv[2]
command = shlex.join(["/usr/bin/python3", script])
settings = json.load(open(path)) if os.path.exists(path) else {}
hooks = settings.setdefault("hooks", {})
for event, matcher in (("PreCompact", None), ("SessionStart", "compact")):
    groups = hooks.setdefault(event, [])
    # Drop any earlier registration of compact-language, then add this one.
    for group in groups:
        group["hooks"] = [h for h in group.get("hooks", []) if "compact-language/compact-language" not in h.get("command", "")]
    groups[:] = [g for g in groups if g.get("hooks")]
    group = {"hooks": [{"type": "command", "command": command}]}
    if matcher:
        group = {"matcher": matcher, **group}
    groups.append(group)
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
# The hook's own rule for the language, so the installer warns exactly when the hook would print nothing.
lang=$(/usr/bin/python3 - "$dest/compact-language" <<'EOF'
import importlib.machinery, importlib.util, sys
loader = importlib.machinery.SourceFileLoader("compact_language", sys.argv[1])
module = importlib.util.module_from_spec(importlib.util.spec_from_loader("compact_language", loader))
loader.exec_module(module)
print(module.language() or "")
EOF
)
echo "compact-language is registered as a PreCompact and a SessionStart (compact) hook in $settings; restart running sessions to load it"
[ -n "$lang" ] && echo "compaction summaries will be written in: $lang" ||
  echo "warning: $settings sets no \"language\", so compact-language prints nothing until it does" >&2
