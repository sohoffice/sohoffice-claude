#!/usr/bin/env bash
# Run every block of a Markdown file with runme, and keep what the terminal showed in <file>.log.
#
#   run-all.sh <file.md>
#
# `script` records the run, not a pipe to tee: with a pipe, runme passes no input to the blocks and the
# terminal shows what is typed, a secret included. The log's last line is "=== run-all exit <code> ===".
set -uo pipefail

[ $# -eq 1 ] && [ -f "$1" ] || { echo "usage: run-all.sh <file.md>" >&2; exit 2; }
[ -t 0 ] && [ -t 1 ] || { echo "run-all.sh: run it in a terminal, not through a pipe" >&2; exit 2; }
command -v runme >/dev/null || { echo "run-all.sh: runme is not installed (brew install runme)" >&2; exit 2; }

log="${1%.md}.log"
rm -f "$log"
umask 077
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
