#!/usr/bin/env bash
# Runs one review round with the first reviewer in reviewers.json that can run it, in the file's order.
# Usage: ~/.claude/skills/pr-review/run-review.sh <prompt file> <output file> [effort]
# Run it from the repository; the reviewer runs in a copy of its committed files (#62).
# The effort defaults to reviewers.json's; PR_REVIEW_REVIEWERS names another file.
# Prints "reviewer: <tool> <model> <effort>" for the reviewer that ran the round.
# Exit 0: a reviewer ran the round. 2: it started but failed. 3: no reviewer could run it; the reasons follow.
set -uo pipefail

here=$(cd "$(dirname "$0")" && pwd)
# In a cmux terminal, cmux's claude, codex and agy wrappers would add its hooks to the reviewer and record it as the newest
# agent of the author's tab, so the cmux sidebar would show the reviewer's status in place of the author's (#81).
# These are the wrappers' own switches to pass the command through unchanged.
export CMUX_CLAUDE_HOOKS_DISABLED=1 CMUX_CODEX_HOOKS_DISABLED=1 CMUX_ANTIGRAVITY_HOOKS_DISABLED=1
abs() { case $1 in /*) printf '%s\n' "$1" ;; *) printf '%s\n' "$PWD/$1" ;; esac; }
config=$(abs "${PR_REVIEW_REVIEWERS:-$here/reviewers.json}")
prompt=$(abs "${1:?usage: run-review.sh <prompt file> <output file> [effort]}")
out=$(abs "${2:?usage: run-review.sh <prompt file> <output file> [effort]}")
effort=${3:-$(jq -r '.effort' "$config")}
logs=${out%.md}

# The reviewer runs in a copy that holds only the checkout's committed, tracked files, with its origin branches and
# tags, so nothing the checkout ignores or does not track, such as backups or keys, is in the reviewer's working
# directory (#62). The copy is removed when the round ends.
src=$(git rev-parse --show-toplevel) || { echo "run-review.sh: run it from a git checkout"; exit 2; }
copy=$(mktemp -d "${TMPDIR:-/tmp}/pr-review.XXXXXX") || exit 2
trap 'rm -rf "$copy"' EXIT
{ git -C "$copy" init -q && git -C "$copy" fetch -q --tags "$src" '+refs/remotes/origin/*:refs/remotes/origin/*' &&
  git -C "$copy" fetch -q "$src" HEAD && git -C "$copy" checkout -q --detach FETCH_HEAD; } ||
  { echo "run-review.sh: could not copy $src for the reviewer"; exit 2; }
if url=$(git -C "$src" remote get-url origin 2> /dev/null); then git -C "$copy" remote add origin "$url"; fi

# What no reviewer may read, by path: every working tree of this repository, where the untracked files are; the
# user's keys and the reviewer tools' own sign-ins; and the paths in PR_REVIEW_DENY_READ, separated by colons (#62).
# The rest of the disk stays readable, since gh, git and the review scripts need their configuration and the login
# keychain. Codex gets them as a permission profile, Claude as Read deny rules, which Claude Code also applies to
# the paths a shell command names.
deny=()
while read -r key path; do [[ $key == worktree ]] && deny+=("$path"); done < <(git -C "$src" worktree list --porcelain)
deny+=("$HOME/.ssh" "$HOME/.gnupg" "$HOME/.aws" "$HOME/.claude/.credentials.json" "$HOME/.codex/auth.json")
# Each added path is absolute, or starts with ~/ for the home directory; anything else stops the round, as a path
# the reviewer could still read.
if [[ -n ${PR_REVIEW_DENY_READ:-} ]]; then
  IFS=: read -r -a extra <<< "$PR_REVIEW_DENY_READ"
  for path in "${extra[@]}"; do
    # shellcheck disable=SC2088 # a literal ~/ in the value
    [[ $path == "~/"* ]] && path=$HOME/${path#"~/"}
    [[ $path == /* ]] || { echo "run-review.sh: PR_REVIEW_DENY_READ: not an absolute path: $path"; exit 2; }
    deny+=("$path")
  done
fi
toml() { local s=${1//\\/\\\\}; printf '"%s"' "${s//\"/\\\"}"; }
fs='":root"="read"'
for path in "${deny[@]}"; do fs+=", $(toml "$path")=\"deny\""; done
codex_permissions=(-c 'default_permissions="review"' -c "permissions.review.filesystem={$fs}"
  -c permissions.review.network.enabled=true)

# Each reviewer may read, run gh and read-only git, post as the App and reply in Slack; none may write files or merge.
# Only the two scripts the review prompt uses are allowed, never the directory: this script is in it too.
# They are named as the permission rules spell them, with a literal ~.
# gh is limited to the subcommands in reviewer-gh-commands.txt, as others write files (gh release download, gh repo
# clone) or run any command (gh alias set), and git's --output, which writes a file, is denied (#197).
claude_allow=("Bash(git diff *)" "Bash(git log *)" "Bash(git show *)" "Bash(git merge-base *)"
  "Bash(git rev-parse *)" "Bash(git cat-file *)" "Bash(jq *)" "Bash(cat *)"
  "Bash(~/.claude/skills/pr-review/reviewer-gh.sh *)" "Bash(~/.claude/skills/pr-review/slack-post.sh *)" Read Grep Glob)
while read -r command; do claude_allow+=("Bash(gh $command *)"); done < "$here/reviewer-gh-commands.txt"
claude_deny=("Bash(git * --output*)" "Bash(gh pr merge *)" "Bash(gh * pr merge *)" "Bash(~/.claude/skills/pr-review/reviewer-gh.sh * pr merge *)")
for path in "${deny[@]}"; do claude_deny+=("Read(/$path)" "Read(/$path/**)"); done
agy_settings='{"permissions":{
  "allow":["command(gh)","command(git diff)","command(git log)","command(git show)","command(git merge-base)",
    "command(git rev-parse)","command(git cat-file)","command(jq)","command(~/.claude/skills/pr-review/reviewer-gh.sh)",
    "command(~/.claude/skills/pr-review/slack-post.sh)","read_file(*)"],
  "deny":["command(gh pr merge)","command(~/.claude/skills/pr-review/reviewer-gh.sh .* .* pr merge)","write_file(*)"]}}'

# Codex gets codex-hook.py as a PreToolUse hook for this run alone, which denies file edits and merging (#19);
# --dangerously-bypass-hook-trust runs a hook given with -c without a trust record. Its sandbox follows the review
# permission profile: read all but the denied paths, write nothing, network on. --ignore-user-config leaves out the
# user's config.toml, whose sandbox_mode would otherwise take the place of the profile.
run_codex() {
  codex exec --ignore-user-config -m "$1" -c model_reasoning_effort="\"$2\"" --approve-for-me \
    --dangerously-bypass-hook-trust "${codex_permissions[@]}" \
    -c "hooks.PreToolUse=[{matcher=\"^(Bash|apply_patch)\$\",hooks=[{type=\"command\",command=\"$here/codex-hook.py\"}]}]" \
    -o "$out" - < "$prompt" > "$logs.codex.log" 2>&1
}
# Claude gets no settings file and no MCP server, so these rules are all it is allowed: a user's own allow rules, such as
# Edit(//tmp/**) or Bash(git fetch *), would let it write files and run any command (#197).
run_claude() {
  claude -p --model "$1" --effort "$2" --setting-sources "" --strict-mcp-config --allowedTools "${claude_allow[@]}" \
    --disallowedTools "${claude_deny[@]}" --output-format text < "$prompt" > "$out" 2> "$logs.claude.log"
}
run_agy() {
  agy --model "$1-$2" --output-format text --settings "$agy_settings" -p="$(cat "$prompt")" > "$out" 2> "$logs.agy.log"
}

# Codex cannot run the round when its sandbox cannot start, as on Linux where unprivileged user namespaces are
# restricted: codex exec would still exit 0, with a review made of failed commands. Probe it with the run's
# permission profile first, and print the first error line. Never run Codex without its sandbox instead.
codex_sandbox_fails() {
  local err
  err=$(codex sandbox "${codex_permissions[@]}" -P review -- true 2>&1) && return 1
  printf 'sandbox cannot start: %s\n' "${err%%$'\n'*}"
}

# The line that says a reviewer cannot run the round: a usage limit, or not signed in. Codex logs the review too,
# so only its own ERROR lines count; Claude and agy are checked only when they fail or print nothing.
unavailable() {
  case $1 in
    codex) grep -m1 -E '^ERROR: .*(usage limit|log ?in|sign(ed)? in)' "$logs.codex.log" ;;
    claude) grep -h -m1 -i -E 'usage limit|limit reached|hit your limit|/login|not logged in|invalid api key' "$out" "$logs.claude.log" ;;
    agy) grep -h -m1 -i -E 'exhausted your quota|quota|sign in|log ?in|unauthenticated' "$out" "$logs.agy.log" ;;
  esac
}

cd "$copy" || exit 2
reasons=()
count=$(jq '.reviewers | length' "$config")
for ((i = 0; i < count; i++)); do
  tool=$(jq -r ".reviewers[$i].tool" "$config")
  model=$(jq -r ".reviewers[$i].model" "$config")
  level=$effort
  # A model with a fixed set of efforts takes the highest it has when the one asked for is not among them.
  if jq -e ".reviewers[$i].efforts" "$config" > /dev/null && ! jq -e --arg e "$level" ".reviewers[$i].efforts | index(\$e)" "$config" > /dev/null; then
    level=$(jq -r ".reviewers[$i].efforts[-1]" "$config")
  fi
  if ! command -v "$tool" > /dev/null; then reasons+=("$tool: not installed"); continue; fi
  # agy's permission rules did not keep it from reading a denied path (#62), so it does not run until they do.
  if [[ $tool == agy ]]; then reasons+=("agy: cannot be kept from reading the denied paths (#62)"); continue; fi
  if [[ $tool == codex ]] && line=$(codex_sandbox_fails); then reasons+=("codex: $line"); continue; fi
  rm -f "$out"
  "run_$tool" "$model" "$level"; rc=$?
  if [[ $tool == codex || $rc -ne 0 || ! -s $out ]] && line=$(unavailable "$tool"); then
    reasons+=("$tool: $line"); continue
  fi
  if [[ $rc -ne 0 || ! -s $out ]]; then
    echo "reviewer: $tool $model $level failed (exit $rc); see $logs.$tool.log"; exit 2
  fi
  echo "reviewer: $tool $model $level"; exit 0
done
echo "no reviewer could run the round:"; printf '  %s\n' "${reasons[@]}"; exit 3
