#!/usr/bin/env bash
# Install session-watchdog: copy it to ~/.claude/session-watchdog/session-watchdog and (re)load the
# launchd agent local.session-watchdog, which runs it every 10 minutes. Safe to run again; run it after
# every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.claude/session-watchdog
plist=$HOME/Library/LaunchAgents/local.session-watchdog.plist
service=gui/$(id -u)/local.session-watchdog

mkdir -p "$dest" "$(dirname "$plist")"
install -m 755 "$here/session-watchdog" "$dest/session-watchdog"
sed "s|@HOME@|$HOME|g" "$here/local.session-watchdog.plist" > "$plist"
plutil -lint -s "$plist"

# Check that it runs before loading it.
/usr/bin/python3 "$dest/session-watchdog" --dry-run >/dev/null

# Reload the agent, so a changed plist takes effect too; bootout returns before the job is gone.
if launchctl print "$service" >/dev/null 2>&1; then
  launchctl bootout "$service"
  for _ in $(seq 50); do launchctl print "$service" >/dev/null 2>&1 || break; sleep 0.1; done
fi
launchctl bootstrap "gui/$(id -u)" "$plist"
echo "session-watchdog is loaded: every 10 minutes, log in $dest/watchdog.log"
