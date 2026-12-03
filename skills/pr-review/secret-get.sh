#!/usr/bin/env bash
# Prints a secret the Owner stored on this machine, for a script to use; never log or echo what it prints.
# Usage: secret-get.sh <name>     e.g. token=$(secret-get.sh slack-sohoffice-bot)
# macOS: the login Keychain's generic password whose service is <name>.
# Other systems: the file ${XDG_CONFIG_HOME:-~/.config}/sohoffice-claude/secrets/<name>, which must belong to the
# current user with mode 0600, in a directory with mode 0700; otherwise it is refused and nothing is printed.
set -euo pipefail

name=${1:?usage: secret-get.sh <name>}
case $name in */* | .* | '') echo "secret-get: invalid secret name: $name" >&2; exit 2 ;; esac

if [ "$(uname -s)" = Darwin ]; then
  exec security find-generic-password -s "$name" -w
fi

dir=${XDG_CONFIG_HOME:-$HOME/.config}/sohoffice-claude/secrets
file=$dir/$name
refuse() { echo "secret-get: refusing $1: $2" >&2; exit 1; }
[ -d "$dir" ] && [ ! -L "$dir" ] || refuse "$dir" "no such directory (create it with mode 0700)"
[ -f "$file" ] && [ ! -L "$file" ] || refuse "$file" "no such file (create it with mode 0600)"
# GNU stat; this branch never runs on macOS.
read -r dir_owner dir_mode < <(stat -c '%u %a' "$dir")
read -r owner mode < <(stat -c '%u %a' "$file")
uid=$(id -u)
[ "$dir_owner" = "$uid" ] || refuse "$dir" "not owned by $(id -un)"
[ "$dir_mode" = 700 ] || refuse "$dir" "mode $dir_mode, must be 700"
[ "$owner" = "$uid" ] || refuse "$file" "not owned by $(id -un)"
[ "$mode" = 600 ] || refuse "$file" "mode $mode, must be 600"
# The value without its trailing newline, as security -w prints it.
printf '%s\n' "$(cat "$file")"
