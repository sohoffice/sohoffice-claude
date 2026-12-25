#!/usr/bin/env bash
# Install slides: copy it to ~/.claude/slides/slides and (re)start the service local.slides, which keeps its server
# running: a launchd agent on macOS, a systemd user unit on Linux. Safe to run again; run it after every change, and
# after changing ~/.config/sohoffice-claude/tailnet-host.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/slides
. "$here/../scripts/service.sh"

mkdir -p "$dest" "$HOME/slides"
install -m 755 "$here/slides" "$dest/slides"
service_install local.slides "service that keeps the slide deck server running" keepalive "$dest/server.log" \
  /usr/bin/python3 "$dest/slides" serve

for _ in $(seq 50); do
  # Another program on the port would answer too, so the answer is checked.
  if [ "$(curl -s --max-time 2 http://127.0.0.1:3041/_health)" = slides ]; then
    echo "slides is running: $("$dest/slides" url "$HOME/slides")"
    exit 0
  fi
  sleep 0.1
done
echo "slides: the server did not answer on 127.0.0.1:3041; see $dest/server.log" >&2
echo "listening on that port: $(lsof -nP -iTCP:3041 -sTCP:LISTEN -Fc 2>/dev/null | sed -n 's/^c//p' | sort -u | tr '\n' ' ')" >&2
exit 1
