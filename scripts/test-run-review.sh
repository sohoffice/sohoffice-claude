#!/usr/bin/env bash
# Checks how skills/pr-review/run-review.sh picks a reviewer when Codex's sandbox does or does not start, and that the
# reviewer runs in a copy of the committed files, kept from reading the checkout and the denied paths (#62), with
# cmux's hooks off (#81), with stub codex, claude and agy commands; no real reviewer runs.
# Usage: scripts/test-run-review.sh
set -euo pipefail

script=$(cd "$(dirname "$0")/.." && pwd)/skills/pr-review/run-review.sh
tmp=$(cd "$(mktemp -d)" && pwd -P)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/bin" "$tmp/scratch"
echo prompt > "$tmp/prompt.md"
printf '{"effort":"high","reviewers":[{"tool":"codex","model":"m"},{"tool":"claude","model":"m"}]}\n' > "$tmp/reviewers.json"
printf '{"effort":"high","reviewers":[{"tool":"agy","model":"m"}]}\n' > "$tmp/agy.json"

# The checkout under review: a committed file, and an ignored one that must not reach the reviewer.
repo=$tmp/repo
git init -q "$repo"
echo ignored/ > "$repo/.gitignore"
echo tracked > "$repo/tracked.txt"
git -C "$repo" add . && git -C "$repo" -c user.name=t -c user.email=t@t commit -qm init
mkdir "$repo/ignored" && echo secret > "$repo/ignored/canary.txt"

# The stub codex: `codex sandbox ...` fails as bwrap does when SANDBOX=broken; `codex exec` records its arguments and
# working directory, and writes a review whose command output quotes a bwrap error, as a review reading an old log would.
cat > "$tmp/bin/codex" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = sandbox ]; then
  [ "${SANDBOX:-}" = broken ] && { echo "bwrap: setting up uid map: Permission denied" >&2; exit 1; }
  exit 0
fi
printf '%s\n' "$@" > "$STUB_LOG/codex.args"; pwd -P > "$STUB_LOG/codex.cwd"; ls -A > "$STUB_LOG/codex.ls"
env | grep -E "^CMUX_(CLAUDE|CODEX|ANTIGRAVITY)_HOOKS_DISABLED=" | sort > "$STUB_LOG/codex.env"
while [ $# -gt 0 ]; do [ "$1" = -o ] && out=$2; shift; done
echo "bwrap: setting up uid map: Permission denied"
echo APPROVED > "$out"
EOF
cat > "$tmp/bin/claude" <<'EOF'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$STUB_LOG/claude.args"; pwd -P > "$STUB_LOG/claude.cwd"
env | grep -E "^CMUX_(CLAUDE|CODEX|ANTIGRAVITY)_HOOKS_DISABLED=" | sort > "$STUB_LOG/claude.env"
echo APPROVED
EOF
printf '#!/bin/sh\necho APPROVED\n' > "$tmp/bin/agy"
chmod +x "$tmp/bin/codex" "$tmp/bin/claude" "$tmp/bin/agy"

# The switches must come from run-review.sh, not from the caller: a reviewer that runs this test inherits them.
unset CMUX_CLAUDE_HOOKS_DISABLED CMUX_CODEX_HOOKS_DISABLED CMUX_ANTIGRAVITY_HOOKS_DISABLED

failed=0
ok() { echo "ok: $1"; }
fail() { echo "FAIL: $1"; failed=1; }
run() {
  (cd "$repo" && PATH="$tmp/bin:$PATH" STUB_LOG=$tmp/scratch TMPDIR=$tmp/scratch "$script" "$tmp/prompt.md" \
    "$tmp/out.md" 2>&1)
}
check() {
  local name=$1 want=$2 got
  got=$(run | head -1)
  if [ "$got" = "$want" ]; then ok "$name"; else fail "$name: got '$got', want '$want'"; fi
}

export SANDBOX=ok PR_REVIEW_REVIEWERS=$tmp/reviewers.json PR_REVIEW_DENY_READ=$tmp/extra-a:$tmp/extra-b
check "sandbox starts; a quoted bwrap error does not skip Codex" "reviewer: codex m high"
args=$tmp/scratch/codex.args
if [ "$(cat "$tmp/scratch/codex.cwd")" != "$repo" ]; then ok "Codex runs outside the checkout"; else
  fail "Codex ran in the checkout"; fi
if grep -qx tracked.txt "$tmp/scratch/codex.ls" && ! grep -qx ignored "$tmp/scratch/codex.ls"; then
  ok "Codex's copy has the tracked file and not the ignored one"; else
  fail "Codex's copy: $(tr '\n' ' ' < "$tmp/scratch/codex.ls")"; fi
hooks_off=$'CMUX_ANTIGRAVITY_HOOKS_DISABLED=1\nCMUX_CLAUDE_HOOKS_DISABLED=1\nCMUX_CODEX_HOOKS_DISABLED=1'
if [ "$(cat "$tmp/scratch/codex.env")" = "$hooks_off" ]; then ok "Codex runs with cmux's hooks off"; else
  fail "Codex's cmux hook switches: $(tr '\n' ' ' < "$tmp/scratch/codex.env")"; fi
if grep -qx -- --ignore-user-config "$args"; then ok "Codex leaves out the user's config"; else
  fail "no --ignore-user-config"; fi
if grep -qx 'default_permissions="review"' "$args"; then ok "Codex runs with the review profile"; else
  fail "no review profile"; fi
for path in "$repo" "$HOME/.ssh" "$tmp/extra-a" "$tmp/extra-b"; do
  if grep -qF "\"$path\"=\"deny\"" "$args"; then ok "Codex denies $path"; else fail "Codex does not deny $path"; fi
done
if grep -q sandbox_workspace_write "$args"; then fail "Codex still gets the workspace-write sandbox"; else
  ok "no workspace-write sandbox"; fi
if [ -z "$(ls -d "$tmp"/scratch/pr-review.* 2> /dev/null)" ]; then ok "the copy is removed"; else
  fail "the copy is left behind"; fi

SANDBOX=broken check "sandbox cannot start; Claude runs the round" "reviewer: claude m high"
if [ "$(cat "$tmp/scratch/claude.cwd")" != "$repo" ]; then ok "Claude runs outside the checkout"; else
  fail "Claude ran in the checkout"; fi
if [ "$(cat "$tmp/scratch/claude.env")" = "$hooks_off" ]; then ok "Claude runs with cmux's hooks off"; else
  fail "Claude's cmux hook switches: $(tr '\n' ' ' < "$tmp/scratch/claude.env")"; fi
for rule in "Read(/$repo)" "Read(/$repo/**)" "Read(/$HOME/.ssh/**)" "Read(/$tmp/extra-a/**)"; do
  if grep -qxF "$rule" "$tmp/scratch/claude.args"; then ok "Claude denies $rule"; else
    fail "Claude does not deny $rule"; fi
done

# Claude is allowed only what the script lists, and nothing that writes a file (#197).
if grep -qx -- --strict-mcp-config "$tmp/scratch/claude.args" &&
  [ "$(awk 'f { print "[" $0 "]"; exit } $0 == "--setting-sources" { f = 1 }' "$tmp/scratch/claude.args")" = "[]" ]; then
  ok "Claude loads no settings file and no MCP server"; else fail "Claude loads settings or MCP servers"; fi
allowed=$(sed -n '/^--allowedTools$/,/^--disallowedTools$/p' "$tmp/scratch/claude.args")
denied=$(sed -n '/^--disallowedTools$/,$p' "$tmp/scratch/claude.args")
if grep -qxF "Bash(git * --output*)" <<< "$denied"; then ok "Claude denies git's --output"; else
  fail "Claude does not deny git's --output"; fi
if grep -qxF "Bash(gh pr view *)" <<< "$allowed" && grep -qxF "Bash(gh api *)" <<< "$allowed"; then
  ok "Claude may read a PR with gh"; else fail "Claude may not read a PR with gh"; fi
if grep -qE '^Bash\(gh (\*|(release|run) download|repo|alias|extension)' <<< "$(grep -vxF "Bash(gh repo view *)" <<< "$allowed")"; then
  fail "Claude may run a gh command that writes files"; else ok "Claude may run no gh command that writes files"; fi

# reviewer-gh.sh runs only the listed subcommands, with a stub gh and a stub token.
mkdir "$tmp/app"
cp "$(dirname "$script")"/reviewer-gh{.sh,-commands.txt} "$tmp/app/"
printf '#!/bin/sh\necho token\n' > "$tmp/app/reviewer-gh-token.sh"
printf '#!/bin/sh\necho "ran $*"\n' > "$tmp/bin/gh"
chmod +x "$tmp/app/reviewer-gh-token.sh" "$tmp/bin/gh"
app() { PATH="$tmp/bin:$PATH" "$tmp/app/reviewer-gh.sh" o/r "$tmp/app" "$@" 2>&1 || true; }
for command in "pr view 1" "pr review 1 --approve" "api repos/o/r" "search code x"; do
  # shellcheck disable=SC2086 # the words of a command
  if [ "$(app $command)" = "ran $command" ]; then ok "reviewer-gh.sh runs gh $command"; else
    fail "reviewer-gh.sh refused gh $command"; fi
done
for command in "release download v1" "repo clone o/r" "alias set x y" "pr merge 1" "-R o/r pr view" "pr" ""; do
  # shellcheck disable=SC2086
  if grep -q "not a command a reviewer may run" <<< "$(app $command)"; then ok "reviewer-gh.sh refuses gh $command"; else
    fail "reviewer-gh.sh ran gh $command"; fi
done

# A relative reviewers file and a ~/ deny path are taken as the caller means them, from the checkout.
cp "$tmp/reviewers.json" "$repo/local-reviewers.json"
# shellcheck disable=SC2088 # the literal ~/ is what the script must expand
SANDBOX=ok PR_REVIEW_REVIEWERS=local-reviewers.json PR_REVIEW_DENY_READ="~/private-canary" \
  check "a relative reviewers file is read from the checkout" "reviewer: codex m high"
if grep -qF "\"$HOME/private-canary\"=\"deny\"" "$args"; then ok "Codex denies a ~/ path in the home directory"; else
  fail "Codex does not deny ~/private-canary"; fi
# shellcheck disable=SC2088
SANDBOX=broken PR_REVIEW_DENY_READ="~/private-canary" check "Claude runs" "reviewer: claude m high"
if grep -qxF "Read(/$HOME/private-canary/**)" "$tmp/scratch/claude.args"; then
  ok "Claude denies a ~/ path in the home directory"; else fail "Claude does not deny ~/private-canary"; fi
got=$(PR_REVIEW_DENY_READ=../private run; echo "exit $?")
if grep -q "not an absolute path: ../private" <<< "$got" && grep -q "exit 2" <<< "$got"; then
  ok "a relative deny path stops the round"; else fail "relative deny path: $got"; fi

got=$(PR_REVIEW_REVIEWERS=$tmp/agy.json run; echo "exit $?")
if grep -q "agy: cannot be kept from reading" <<< "$got" && grep -q "exit 3" <<< "$got"; then ok "agy does not run"; else
  fail "agy: $got"; fi

got=$(cd "$tmp" && PATH="$tmp/bin:$PATH" "$script" "$tmp/prompt.md" "$tmp/out.md" 2>&1; echo "exit $?")
if grep -q "run it from a git checkout" <<< "$got" && grep -q "exit 2" <<< "$got"; then
  ok "outside a checkout it stops"; else fail "outside a checkout: $got"; fi
exit $failed
