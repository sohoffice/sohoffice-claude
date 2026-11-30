#!/usr/bin/env bash
# Install md-preview: copy it to ~/.claude/md-preview/md-preview and (re)start the launchd agent
# local.md-preview, which keeps its server running. Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/md-preview
plist=$HOME/Library/LaunchAgents/local.md-preview.plist
service=gui/$(id -u)/local.md-preview

mkdir -p "$dest" "$(dirname "$plist")"
install -m 755 "$here/md-preview" "$dest/md-preview"
sed "s|@HOME@|$HOME|g" "$here/local.md-preview.plist" > "$plist"
plutil -lint -s "$plist"

# Reload the agent, so a changed plist takes effect too; bootout returns before the job is gone.
if launchctl print "$service" >/dev/null 2>&1; then
  launchctl bootout "$service"
  for _ in $(seq 50); do launchctl print "$service" >/dev/null 2>&1 || break; sleep 0.1; done
fi
launchctl bootstrap "gui/$(id -u)" "$plist"

for _ in $(seq 50); do
  if curl -fs http://127.0.0.1:8721/_health >/dev/null; then
    echo "md-preview is running: http://127.0.0.1:8721/"
    exit 0
  fi
  sleep 0.1
done
echo "md-preview: the server did not answer; see $dest/server.log" >&2
exit 1
