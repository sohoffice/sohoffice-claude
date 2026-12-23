#!/usr/bin/env bash
# Keep an SSH tunnel from this machine to the md-preview of another, so its URLs open here:
#
#   install-tunnel.sh <user>@<host> <local port>
#
# installs the service local.md-preview-tunnel.<host>, which runs
#   ssh -N -L 127.0.0.1:<local port>:127.0.0.1:8721 <user>@<host>
# at login and again whenever it exits, as a launchd agent; macOS only. One service per host, each on its own local
# port; running it again for a host replaces that host's service. The login must work without a prompt, even right
# after a restart (a key without a passphrase, or one whose passphrase is in the Keychain), since the service has no
# terminal to ask on.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$here/../scripts/service.sh"

# On Linux, systemd's start limit would stop a tunnel that keeps failing while there is no network, for good.
[ "$(uname -s)" = Darwin ] || { echo "install-tunnel.sh runs on macOS only" >&2; exit 2; }
usage() { echo "usage: $0 <user>@<host> <local port>" >&2; exit 2; }
[ $# -eq 2 ] || usage
dest=$1 port=$2
# Neither part may look like an ssh option, and the host names the service.
[[ $dest =~ ^[A-Za-z0-9][A-Za-z0-9._-]*@[A-Za-z0-9][A-Za-z0-9.-]*$ ]] || { echo "not <user>@<host>: $dest" >&2; usage; }
[[ $port =~ ^[0-9]+$ ]] && [ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || { echo "not a port from 1024 to 65535: $port" >&2; usage; }
[ "$port" -ne 8721 ] || { echo "8721 is this machine's own md-preview; pick another port, such as 18721" >&2; exit 2; }
host=${dest#*@}
label=local.md-preview-tunnel.$host
log=$HOME/.claude/md-preview/tunnel-$host.log

# Another host's tunnel on this port, even one that is offline or stopped now, would take it over again later.
plist=$HOME/Library/LaunchAgents/$label.plist
for other in "$HOME"/Library/LaunchAgents/local.md-preview-tunnel.*.plist; do
  if [ "$other" != "$plist" ] && grep -qsF "127.0.0.1:$port:127.0.0.1:8721" "$other"; then
    echo "127.0.0.1:$port is set for another tunnel, in $other" >&2
    echo "pick another port, or remove that tunnel: launchctl bootout gui/$(id -u)/$(basename "$other" .plist); rm '$other'" >&2
    exit 1
  fi
done
# A port that something else listens on would answer the check below for the wrong machine. Our own service for this
# host on this port is fine: installing replaces it.
if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null && ! grep -qsF "127.0.0.1:$port:127.0.0.1:8721" "$plist"; then
  echo "127.0.0.1:$port is already in use, by: $(lsof -nP -iTCP:"$port" -sTCP:LISTEN -Fc 2>/dev/null | sed -n 's/^c//p' | head -1)" >&2
  echo "pick another port, or stop what holds it" >&2
  exit 1
fi
mkdir -p "$(dirname "$log")"
# ServerAlive: a link that died during sleep or a network change ends within 45 s, and the service starts a new one.
# ExitOnForwardFailure: a port another program holds ends the tunnel with an error in the log, not a link that forwards
# nothing. The forward listens on 127.0.0.1 only, so the md-preview is never offered to the network.
service_install "$label" "SSH tunnel from 127.0.0.1:$port to the md-preview of $dest" keepalive "$log" \
  /usr/bin/ssh -N -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
  -o ExitOnForwardFailure=yes -o ForwardAgent=no -L "127.0.0.1:$port:127.0.0.1:8721" "$dest"

end=$((SECONDS + 15))
while [ $SECONDS -lt $end ]; do
  if curl -fs --max-time 2 "http://127.0.0.1:$port/_health" >/dev/null; then
    echo "md-preview of $dest: http://127.0.0.1:$port/"
    exit 0
  fi
  sleep 0.1
done
echo "the tunnel did not answer within 15 s; see $log" >&2
tail -5 "$log" >&2 || true
exit 1
