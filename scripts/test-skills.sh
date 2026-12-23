#!/usr/bin/env bash
# Tests scripts/skills.sh against a throwaway copy of the repo and throwaway deploy targets: nothing touches ~/.claude.
# Usage: scripts/test-skills.sh
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
repo="$tmp/repo"
mkdir -p "$repo/scripts" "$repo/skills/a" "$repo/global"
cp "$here/skills.sh" "$repo/scripts/"
echo "skill a" > "$repo/skills/a/SKILL.md"
echo "global one" > "$repo/global/user-CLAUDE.md"
export CLAUDE_SKILLS_DIR="$tmp/home/skills" CLAUDE_MD="$tmp/home/CLAUDE.md"
md="$CLAUDE_MD"
failed=0
check() { if eval "$2"; then echo "ok: $1"; else echo "FAIL: $1"; failed=1; fi; }
run() { out=$("$repo/scripts/skills.sh" "$@" 2>&1) && rc=0 || rc=$?; }

run check
check "no CLAUDE.md and no record is no problem" '[ $rc = 0 ]'
run deploy
check "deploy: creates a missing CLAUDE.md, and its folder, without force" '[ $rc = 0 ] && [ "$(cat "$md")" = "global one" ]'
rm -rf "$tmp/home"

mkdir -p "$tmp/home"
echo "global one" > "$md"
run check
check "a CLAUDE.md never deployed but the same as the repo's is no problem" '[ $rc = 0 ]'

echo "my own" > "$md"
run check
check "check: a CLAUDE.md never deployed and different is reported" '[ $rc = 1 ] && grep -q "^+my own" <<<"$out"'
run deploy
check "deploy: stops on it and leaves it as it is" '[ $rc = 1 ] && grep -q "just deploy-skills force" <<<"$out" && [ "$(cat "$md")" = "my own" ]'
run deploy force
check "deploy force: copies the skills and CLAUDE.md" '[ $rc = 0 ] && [ "$(cat "$md")" = "global one" ] && [ -f "$CLAUDE_SKILLS_DIR/a/SKILL.md" ] && grep -q "^copied CLAUDE.md to $md$" <<<"$out"'
check "deploy: records CLAUDE.md beside the skills" 'grep -q "^CLAUDE.md [0-9a-f]\{64\}$" "$CLAUDE_SKILLS_DIR/.sohoffice-claude-deployed" && grep -q "^a " "$CLAUDE_SKILLS_DIR/.sohoffice-claude-deployed"'
run check
check "check: clean after a deploy" '[ $rc = 0 ]'

echo "global two" > "$repo/global/user-CLAUDE.md"
run deploy
check "deploy: a change in the repo is copied without stopping" '[ $rc = 0 ] && [ "$(cat "$md")" = "global two" ] && ! grep -q "^removed" <<<"$out"'

echo "edited by hand" >> "$md"
run deploy
check "deploy: stops on a hand edit made after the deploy, showing it" '[ $rc = 1 ] && grep -q "^+edited by hand" <<<"$out" && grep -q "edited by hand" "$md"'
run check
check "check: reports the hand edit" '[ $rc = 1 ] && grep -q "^+edited by hand" <<<"$out"'
run hook
check "hook: names CLAUDE.md in its message" '[ $rc = 0 ] && jq -e ".systemMessage | test(\"edited CLAUDE.md\")" <<<"$out" >/dev/null'

run deploy force
rm "$md"
run check
check "check: reports a deployed CLAUDE.md that was deleted" '[ $rc = 1 ] && grep -q "CLAUDE.md (deleted from $md)" <<<"$out"'
run deploy force
check "deploy force: puts it back" '[ $rc = 0 ] && [ "$(cat "$md")" = "global two" ]'

exit $failed
