#!/usr/bin/env bash
# Install the service local.agent-deck-web, which keeps this machine's agent-deck web page running on 127.0.0.1:8420.
#
# Usage: install.sh [read-only | input]
#   read-only  the page shows the sessions and takes no input (default)
#   input      the page can also type into the sessions' terminals
# The page asks for the token in ~/.config/agent-deck-web/token, made here once and never printed. It answers to the
# machine's Tailscale name in ~/.config/sohoffice-claude/tailnet-host, when that file is there.
# Safe to run again; run it after every change, after changing tailnet-host, and after agent-deck is updated.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.config/agent-deck-web
. "$here/../scripts/service.sh"

case ${1:-read-only} in
  read-only) mode=(--read-only) ;;
  input) mode=() ;;
  *) echo "usage: install.sh [read-only | input]" >&2; exit 2 ;;
esac
deck=$(command -v agent-deck) || { echo "agent-deck-web: agent-deck is not on PATH" >&2; exit 1; }

mkdir -p "$dest/agent-deck"
chmod 700 "$dest"
install -m 644 "$here/config.toml" "$dest/agent-deck/config.toml"
if [ ! -s "$dest/token" ]; then
  (umask 077; /usr/bin/python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > "$dest/token")
fi
chmod 600 "$dest/token"

hosts=()
if name=$(head -n 1 "$HOME/.config/sohoffice-claude/tailnet-host" 2>/dev/null) && [ -n "$name" ]; then
  hosts=(--allowed-host "$name:8452")
fi
# The service gets the tools the page runs (tmux, ssh) on its PATH, and a UTF-8 locale, without which tmux draws
# Chinese as underscores.
service_install local.agent-deck-web "service that keeps agent-deck's web page running" keepalive "$dest/server.log" \
  /usr/bin/env "PATH=$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin" LANG=en_US.UTF-8 \
  "XDG_CONFIG_HOME=$dest" "$deck" web --no-tui ${mode[@]+"${mode[@]}"} --listen 127.0.0.1:8420 \
  ${hosts[@]+"${hosts[@]}"} --token-file "$dest/token"

# Asked with the token, given on stdin to keep it out of the process list: another program on the port would answer
# too, but not know it.
for _ in $(seq 100); do
  if printf 'header = "Authorization: Bearer %s"\n' "$(cat "$dest/token")" |
      curl -fs --max-time 2 -K - http://127.0.0.1:8420/api/settings 2>/dev/null | grep -q '"webMutations":false'; then
    echo "agent-deck-web is running (${1:-read-only}) on http://127.0.0.1:8420/; its token is in $dest/token"
    exit 0
  fi
  sleep 0.1
done
echo "agent-deck-web: the server did not answer on 127.0.0.1:8420; see $dest/server.log" >&2
exit 1
