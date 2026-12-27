#!/usr/bin/env bash
# Install session-watchdog: copy it and background-status's deck_count.py to ~/.claude/session-watchdog/ and (re)load
# the service local.session-watchdog, which runs it every 10 minutes: a launchd agent on macOS, a systemd user timer
# on Linux.
# Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/session-watchdog
. "$here/../scripts/service.sh"

mkdir -p "$dest"
install -m 755 "$here/session-watchdog" "$dest/session-watchdog"
install -m 644 "$here/../background-status/deck_count.py" "$dest/deck_count.py"

# Check that it runs before loading it.
/usr/bin/python3 "$dest/session-watchdog" --dry-run >/dev/null

service_install local.session-watchdog "service that runs session-watchdog every 10 minutes" every:600 \
  "$dest/watchdog.log" /usr/bin/python3 "$dest/session-watchdog"
echo "session-watchdog is loaded: every 10 minutes, log in $dest/watchdog.log"
