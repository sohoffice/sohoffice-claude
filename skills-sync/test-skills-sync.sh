#!/usr/bin/env bash
# Tests skills-sync against throwaway repositories: a bare origin and a clone whose scripts/skills.sh is a stub that
# records each deploy. Nothing touches ~/.claude or the network. Usage: skills-sync/test-skills-sync.sh
set -euo pipefail

sync=$(cd "$(dirname "$0")" && pwd)/skills-sync
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export SKILLS_SYNC_STATE="$tmp/state" GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
failed=0
check() { if eval "$2"; then echo "ok: $1"; else echo "FAIL: $1"; failed=1; fi; }

git init -q --bare -b main "$tmp/origin.git"
git clone -q "$tmp/origin.git" "$tmp/work" 2>/dev/null
mkdir -p "$tmp/work/scripts"
printf '#!/bin/sh\n[ -e "%s/refuse" ] && { echo "Changed in skills"; exit 1; }\necho deploy >> "%s/deploys"\necho "deployed a"\necho "deployed b"\necho "copied CLAUDE.md to /x/CLAUDE.md"\n' "$tmp" "$tmp" > "$tmp/work/scripts/skills.sh"
chmod +x "$tmp/work/scripts/skills.sh"
git -C "$tmp/work" add -A && git -C "$tmp/work" commit -qm one && git -C "$tmp/work" push -q origin main
git clone -q "$tmp/origin.git" "$tmp/clone"
push() { echo "$1" > "$tmp/work/f"; git -C "$tmp/work" add -A; git -C "$tmp/work" commit -qm "$1"; git -C "$tmp/work" push -q origin main; }
deploys() { [ -f "$tmp/deploys" ] && wc -l < "$tmp/deploys" | tr -d ' ' || echo 0; }

out=$("$sync" "$tmp/clone"); rc=$?
check "first run: deploys the current commit" '[ $rc = 0 ] && [ "$(deploys)" = 1 ] && ! grep -q updated <<<"$out"'
out=$("$sync" "$tmp/clone"); rc=$?
check "up to date and deployed: silent, no deploy" '[ $rc = 0 ] && [ -z "$out" ] && [ "$(deploys)" = 1 ]'

push two
out=$("$sync" "$tmp/clone"); rc=$?
check "behind: fast-forwards and deploys" '[ $rc = 0 ] && [ "$(git -C "$tmp/clone" rev-parse HEAD)" = "$(git -C "$tmp/work" rev-parse HEAD)" ] && [ "$(deploys)" = 2 ]'
check "behind: logs the update and the count" 'grep -q "updated .*\.\." <<<"$out" && grep -q "deployed [0-9a-f]*: 2 skills and CLAUDE.md$" <<<"$out"'

push three
git -C "$tmp/clone" checkout -qb feature
out=$("$sync" "$tmp/clone"); rc=$?
check "on another branch: skips" '[ $rc = 0 ] && grep -q "skipped: .* is on feature" <<<"$out" && [ "$(deploys)" = 2 ]'
git -C "$tmp/clone" checkout -q main

echo dirty >> "$tmp/clone/f"
out=$("$sync" "$tmp/clone"); rc=$?
check "tracked changes: skips" '[ $rc = 0 ] && grep -q "uncommitted changes" <<<"$out" && [ "$(deploys)" = 2 ]'
git -C "$tmp/clone" checkout -q -- f

touch "$tmp/refuse"
out=$("$sync" "$tmp/clone") && rc=0 || rc=$?
check "deploy refused: exits 1 and logs why" '[ $rc = 1 ] && grep -q "deploy stopped: Changed in skills" <<<"$out"'
out=$("$sync" "$tmp/clone") && rc=0 || rc=$?
check "a stopped deploy is tried again" '[ $rc = 1 ] && grep -q "deploy stopped" <<<"$out" && ! grep -q updated <<<"$out"'
rm "$tmp/refuse"
out=$("$sync" "$tmp/clone"); rc=$?
check "then deploys once it can" '[ $rc = 0 ] && [ "$(deploys)" = 3 ]'

echo local > "$tmp/clone/g"; git -C "$tmp/clone" add g; git -C "$tmp/clone" commit -qm local
out=$("$sync" "$tmp/clone") && rc=0 || rc=$?
check "ahead of origin/main: exits 1, no deploy" '[ $rc = 1 ] && grep -q "not deployed: main has commits" <<<"$out" && [ "$(deploys)" = 3 ]'

push four
out=$("$sync" "$tmp/clone") && rc=0 || rc=$?
check "diverged: exits 1, no deploy" '[ $rc = 1 ] && grep -q "not deployed: main has commits" <<<"$out" && [ "$(deploys)" = 3 ]'

exit $failed
