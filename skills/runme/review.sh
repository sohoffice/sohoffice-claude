#!/usr/bin/env bash
# Has a Markdown file of commands reviewed before the human runs it, by the reviewers of the pr-review skill.
#
#   review.sh <file.md> [effort]
#
# Run it from the checkout of the repository the file's commands use, or of any other when they use none: the reviewer
# reads that checkout's committed files. It writes the review to <file>.review.md and, when the reviewer approves,
# <file>.approval, which run-all.sh needs: the SHA-256 of the text the reviewer read, and what it says of the risk.
# Exit 0: approved. 1: changes needed. 2: the review failed. 3: no reviewer could run it.
set -uo pipefail

[ $# -ge 1 ] && [ -f "$1" ] || { echo "usage: review.sh <file.md> [effort]" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
base=$(cd "$(dirname "$1")" && pwd)/$(basename "$1" .md)
review=$base.review.md
work=$(mktemp -d "${TMPDIR:-/tmp}/runme-review.XXXXXX") || exit 2
work=$(cd "$work" && pwd -P)  # Codex writes its answer only to a path with no "..", "//" or link in it
trap 'rm -rf "$work"' EXIT
umask 077
rm -f "$base.approval"
cp "$1" "$work/file.md" || exit 2

{
  sed "s|{{file}}|$base.md|; s|{{skill}}|$here|" "$here/review-prompt.md"
  printf '\n===== BEGIN FILE =====\n'; cat "$work/file.md"; printf '\n===== END FILE =====\n'
  if [ -s "$review" ]; then
    printf '\nThe review of an earlier version of this file follows. Check that each of its findings is dealt with.\n'
    printf '\n===== BEGIN EARLIER REVIEW =====\n'; cat "$review"; printf '\n===== END EARLIER REVIEW =====\n'
  fi
} > "$work/prompt.md"

ran=$("${RUNME_RUN_REVIEW:-$here/../pr-review/run-review.sh}" "$work/prompt.md" "$work/review.md" ${2+"$2"}); code=$?
printf '%s\n' "$ran"
[ "$code" -eq 0 ] || { cat "$work"/*.log 2>/dev/null | tail -20; exit "$code"; }
cp "$work/review.md" "$review" || exit 2
echo "review: $review"

# The verdict is the last line that is not empty, and only its exact words approve.
case $(grep -v '^[[:space:]]*$' "$review" | tail -1) in
  'VERDICT: APPROVED') ;;
  'VERDICT: CHANGES NEEDED') echo "changes needed"; exit 1 ;;
  *) echo "review.sh: the review does not end with a verdict" >&2; exit 2 ;;
esac
risk=$(sed -n '/^## For the human$/,$p' "$review" | grep -v '^VERDICT: ')
for line in 'RISK: ' 'CANNOT BE UNDONE: ' 'UNDO: '; do
  [ "$(grep -c "^$line" <<< "$risk")" = 1 ] || { echo "review.sh: the review has no single line \"$line\"" >&2; exit 2; }
done
{ echo "sha256 $(shasum -a 256 < "$work/file.md" | cut -d' ' -f1)"; echo "Reviewed by ${ran#reviewer: }"; echo; printf '%s\n' "$risk"; } \
  > "$base.approval"
echo "approved: $base.approval"
