#!/usr/bin/env bash
# Runs every block of a reviewed Markdown file with runme, and keeps what the terminal showed in <file>.log.
#
#   run-all.sh <file.md>
#
# It runs only a file review.sh approved, unchanged since: <file>.approval holds the SHA-256 of the approved text and
# what the reviewer says of the risk, which is shown first. A file with the line <!-- password: vault --> gets the
# vault password, asked for once, here, before the recording starts: see passwords.py.
#
# `script` records the run, not a pipe to tee: with a pipe, runme passes no input to the blocks and the
# terminal shows what is typed, a secret included. The log's last line is "=== run-all exit <code> ===".
set -uo pipefail

[ $# -eq 1 ] && [ -f "$1" ] || { echo "usage: run-all.sh <file.md>" >&2; exit 2; }
[ -t 0 ] && [ -t 1 ] || { echo "run-all.sh: run it in a terminal, not through a pipe" >&2; exit 2; }
command -v runme >/dev/null || { echo "run-all.sh: runme is not installed (brew install runme)" >&2; exit 2; }

here=$(cd "$(dirname "$0")" && pwd)
log="${1%.md}.log"
approval="${1%.md}.approval"
rm -f "$log"
umask 077

# Stop before any block has run; the log says so too, since the session waits for its last line.
stop() {
  echo "run-all.sh: $2" >&2
  printf 'Nothing was run: %s\n\n=== run-all exit %s ===\n' "$2" "$1" > "$log"
  exit "$1"
}
approved() { [ "$(head -1 "$approval" 2>/dev/null)" = "sha256 $(shasum -a 256 < "$1" | cut -d' ' -f1)" ]; }
trap 'echo; stop 4 "interrupted"' INT

[ -f "$approval" ] || stop 3 "not reviewed; the session that wrote it runs $here/review.sh on it first"
approved "$1" || stop 3 "changed since its review; the session that wrote it runs $here/review.sh on it again"
sed 1d "$approval"
echo

if grep -qx '<!-- password: vault -->' "$1"; then
  private=$(mktemp -d "${TMPDIR:-/tmp}/run-all.XXXXXX") || stop 2 "no temporary folder"
  trap 'rm -rf "$private"; [ -z "${holder:-}" ] || kill "$holder" 2>/dev/null' EXIT
  holder=$("$here/passwords.py" serve "$private/s" $$) || stop 4 "no vault password"
  export RUN_ALL_PASSWORDS="$private/s" ANSIBLE_VAULT_PASSWORD_FILE="$here/passwords.py"
  export RUN_ALL_SUDO_VARS="${RUN_ALL_SUDO_VARS:-$HOME/.config/runme/sudo-passwords.yml}"
elif ! grep -qx 'CANNOT BE UNDONE: none' "$approval"; then
  printf 'Run it? [y/N] '
  read -r go
  [ "$go" = y ] || stop 4 "the answer was not y"
fi
# Again, since the file may have changed while the question waited.
approved "$1" || stop 3 "changed since its review"
trap - INT

export DO_NOT_TRACK=true
run=(runme run --all --skip-prompts --filename "$1")
if [ "$(uname -s)" = Darwin ]; then
  script -q "$log" "${run[@]}"
else
  script -q -e -c "$(printf '%q ' "${run[@]}")" "$log"
fi
code=$?

# Drop the colour codes and carriage returns, so the log reads as text.
perl -i -pe 's/\e\[[0-9;?]*[A-Za-z]//g; s/\r//g' "$log"
printf '\n=== run-all exit %s ===\n' "$code" >> "$log"
echo "Log: $log"
exit "$code"
