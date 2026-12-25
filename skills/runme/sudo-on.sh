#!/usr/bin/env bash
# Runs a command as root on another machine, with the sudo password run-all.sh's run holds, so nothing asks for it.
#
#   sudo-on.sh <user>@<machine> '<command>'
#
# The password goes to sudo on standard input. The command itself reads from /dev/null, so it never gets the password,
# even where sudo does not ask for one.
set -euo pipefail

[ $# -eq 2 ] || { echo "usage: sudo-on.sh <user>@<machine> '<command>'" >&2; exit 2; }
password=$("$(dirname "$0")/passwords.py" sudo "${1#*@}")
script="exec < /dev/null
$2"
# One quoted word for the shell on the other side, whichever it is.
quote="'\\''"
script=${script//\'/$quote}
# -k: ask even when sudo remembers an earlier password, so the line on standard input is always read as the password.
printf '%s\n' "$password" | ssh -T "$1" "sudo -k -S -p '' -- bash -e -o pipefail -c '$script'"
