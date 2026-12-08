#!/usr/bin/env bash
# Install the agents-tree custom sidebar: copy it to ~/.config/cmux/sidebars/agents-tree.js, where cmux picks it up
# and reloads it on change. A copy, not a link, because the main clone often stands on another branch.
# Safe to run again; run it after every change.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
dest=$HOME/.config/cmux/sidebars

command -v cmux >/dev/null || { echo "cmux is not on PATH; install cmux first" >&2; exit 1; }
mkdir -p "$dest"
install -m 644 "$here/agents-tree.js" "$dest/agents-tree.js"
cmux sidebar validate agents-tree
echo "agents-tree installed: right-click the sidebar button and choose agents-tree"
