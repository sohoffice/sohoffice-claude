#!/usr/bin/env bash
# Install md-preview: copy it to ~/.claude/md-preview/md-preview and (re)start the service local.md-preview, which
# keeps its server running: a launchd agent on macOS, a systemd user unit on Linux. Safe to run again; run it after
# every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/md-preview
. "$here/../scripts/service.sh"

mkdir -p "$dest"
install -m 755 "$here/md-preview" "$dest/md-preview"
service_install local.md-preview "service that keeps the md-preview server running" keepalive "$dest/server.log" \
  /usr/bin/python3 "$dest/md-preview" serve

for _ in $(seq 50); do
  if curl -fs http://127.0.0.1:8721/_health >/dev/null; then
    echo "md-preview is running: http://127.0.0.1:8721/"
    exit 0
  fi
  sleep 0.1
done
echo "md-preview: the server did not answer; see $dest/server.log" >&2
exit 1
