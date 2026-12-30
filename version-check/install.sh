#!/usr/bin/env bash
# Install version-check: copy it to ~/.claude/version-check/version-check and (re)load the service local.version-check,
# which starts it every hour; it checks once a day. A launchd agent on macOS, a systemd user timer on Linux.
# Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/version-check
. "$here/../scripts/service.sh"

mkdir -p "$dest"
install -m 755 "$here/version-check" "$dest/version-check"

service_install local.version-check "service that checks once a day whether the models and tools here are behind" \
  every:3600 "$dest/version-check.log" /usr/bin/python3 "$dest/version-check"
echo "version-check is loaded: once a day, log in $dest/version-check.log"
