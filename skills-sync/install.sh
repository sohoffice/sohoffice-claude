#!/usr/bin/env bash
# Install skills-sync: copy it to ~/.claude/skills-sync/skills-sync and (re)load the service local.skills-sync,
# which runs it every 10 minutes on this clone: a launchd agent on macOS, a systemd user timer on Linux.
# Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo=$(cd "$here/.." && pwd)
dest=$HOME/.claude/skills-sync
. "$repo/scripts/service.sh"

mkdir -p "$dest"
install -m 755 "$here/skills-sync" "$dest/skills-sync"

service_install local.skills-sync "service that deploys the global skills from the latest sohoffice-claude main every 10 minutes" \
  every:600 "$dest/skills-sync.log" /bin/bash "$dest/skills-sync" "$repo"
echo "skills-sync is loaded: every 10 minutes on $repo, log in $dest/skills-sync.log"
