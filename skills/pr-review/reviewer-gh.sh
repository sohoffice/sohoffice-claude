#!/usr/bin/env bash
# Runs gh as the project's reviewer GitHub App, with a fresh installation token.
# Usage: ~/.claude/skills/pr-review/reviewer-gh.sh <owner>/<repo> <App config directory> <gh arguments...>
# One command a reviewer's permission rules can allow, in place of GH_TOKEN=$(reviewer-gh-token.sh ...) gh ...
# Runs only the subcommands in reviewer-gh-commands.txt, given first: others write files or run any command (#197).
# Stops if no token is minted: gh with an empty GH_TOKEN would post with the human's own login.
set -euo pipefail

repo=${1:?usage: reviewer-gh.sh <owner>/<repo> <App config directory> <gh arguments...>}
dir=${2:?usage: reviewer-gh.sh <owner>/<repo> <App config directory> <gh arguments...>}
shift 2
grep -qxF -e "${1:-}" -e "${1:-} ${2:-}" "$(dirname "$0")/reviewer-gh-commands.txt" ||
  { echo "reviewer-gh.sh: not a command a reviewer may run: gh ${1:-} ${2:-}" >&2; exit 1; }
token=$("$(dirname "$0")/reviewer-gh-token.sh" "$repo" "$dir")
[[ -n $token && $token != null ]] || { echo "reviewer-gh.sh: could not mint a token for $repo" >&2; exit 1; }
GH_TOKEN=$token exec gh "$@"
