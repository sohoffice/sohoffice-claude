#!/usr/bin/env bash
# Deploys the global skills in skills/ to ~/.claude/skills and global/user-CLAUDE.md to ~/.claude/CLAUDE.md, or checks the
# deployed copies for changes made there.
# Usage: skills.sh check            report changes made to the deployed copies since the last deploy; exit 1 if any
#        skills.sh deploy [force]   copy skills/ and CLAUDE.md over; stop on changes made there unless "force"
#        skills.sh hook             like check, but print a Claude Code hook message and always exit 0
set -euo pipefail
# The hashes sort file names, and the order depends on the locale: skills-sync runs in launchd's C locale, a terminal
# often in another, such as zh_TW.UTF-8, where SKILL.md sorts elsewhere. Without one locale a deploy from the terminal
# would read a skill skills-sync deployed as changed outside this repo (#86).
export LC_ALL=C

repo=$(cd "$(dirname "$0")/.." && pwd)
src="$repo/skills"
dest="${CLAUDE_SKILLS_DIR:-$HOME/.claude/skills}"
# The global CLAUDE.md, deployed like a skill. Its source is not named CLAUDE.md, which Claude Code would load as the
# instructions of global/ for a session that reads a file there.
md_src="$repo/global/user-CLAUDE.md"
md_dest="${CLAUDE_MD:-$HOME/.claude/CLAUDE.md}"
# One line per skill this repo deployed: "<name> <content hash>", and one for the global CLAUDE.md, under the name
# CLAUDE.md, which no skill folder takes.
record="$dest/.sohoffice-claude-deployed"
md_key=CLAUDE.md
# Skill folders Claude Code manages itself; never ours.
unmanaged=(synced)

hash() { (cd "$1" && find . -type f ! -name .DS_Store -print0 | sort -z | xargs -0 shasum -a 256 | shasum -a 256 | cut -d' ' -f1); }
file_hash() { shasum -a 256 "$1" | cut -d' ' -f1; }
recorded() { [ -f "$record" ] && awk -v n="$1" '$1 == n { print $2 }' "$record"; }
repo_skills() { for dir in "$src"/*/; do basename "$dir"; done; }

# Problems made outside this repo, one per line: "edited <name>" (a deployed skill changed since its deploy, or,
# never deployed, differs from the repo; one identical to the repo is no problem, since deploying loses nothing), "deleted <name>" (a deployed skill is gone), "unknown <name>" (a skill
# folder this repo never deployed and does not hold). The global CLAUDE.md is checked the same way, as "CLAUDE.md".
problems() {
  local name target expected actual
  expected=$(recorded "$md_key")
  if [ ! -f "$md_dest" ]; then
    [ -z "$expected" ] || echo "deleted $md_key"
  else
    actual=$(file_hash "$md_dest")
    if [ "$actual" != "$(file_hash "$md_src")" ]; then
      [ -n "$expected" ] || expected=$(file_hash "$md_src")
      [ "$actual" = "$expected" ] || echo "edited $md_key"
    fi
  fi
  for name in $(repo_skills); do
    target="$dest/$name"
    expected=$(recorded "$name")
    if [ ! -d "$target" ]; then
      [ -z "$expected" ] || echo "deleted $name"
      continue
    fi
    actual=$(hash "$target")
    [ "$actual" = "$(hash "$src/$name")" ] && continue
    [ -n "$expected" ] || expected=$(hash "$src/$name")
    [ "$actual" = "$expected" ] || echo "edited $name"
  done
  [ -d "$dest" ] || return 0
  for target in "$dest"/*/; do
    [ -d "$target" ] || continue
    name=$(basename "$target")
    [ -d "$src/$name" ] && continue
    [ -n "$(recorded "$name")" ] && continue
    [[ " ${unmanaged[*]} " == *" $name "* ]] && continue
    echo "unknown $name"
  done
}

show() {
  local kind name
  while read -r kind name; do
    if [ "$name" = "$md_key" ]; then
      case $kind in
        edited) diff -u "$md_src" "$md_dest" || true ;;
        deleted) echo "Only in $md_src (deleted from $md_dest)" ;;
      esac
      continue
    fi
    case $kind in
      edited) diff -ru -x .DS_Store "$src/$name" "$dest/$name" || true ;;
      deleted) echo "Only in $src: $name (deleted from $dest)" ;;
      unknown) echo "Only in $dest: $name (not in $src)" ;;
    esac
  done <<<"$1"
}

deploy() {
  local found name
  found=$(problems)
  if [ -n "$found" ] && [ "${1:-}" != force ]; then
    echo "Changed in $dest or $md_dest outside sohoffice-claude since the last deploy:" >&2
    show "$found" >&2
    echo "Bring the changes into $src or $md_src and run again, or discard them with: just deploy-skills force" >&2
    exit 1
  fi
  mkdir -p "$dest"
  local new_record
  new_record=$(mktemp)
  for name in $(repo_skills); do
    # --delete removes files deleted from the skill in the repo.
    rsync -a --delete --exclude .DS_Store "$src/$name/" "$dest/$name/"
    echo "$name $(hash "$dest/$name")" >>"$new_record"
    echo "deployed $name"
  done
  mkdir -p "$(dirname "$md_dest")"
  cp "$md_src" "$md_dest"
  echo "$md_key $(file_hash "$md_dest")" >>"$new_record"
  echo "copied CLAUDE.md to $md_dest"
  # Remove skills this repo deployed before but no longer holds. The CLAUDE.md line names no folder, so it is passed by.
  if [ -f "$record" ]; then
    while read -r name _; do
      if [ -n "$name" ] && [ ! -d "$src/$name" ] && [ -d "$dest/$name" ]; then
        rm -rf "${dest:?}/$name"
        echo "removed $name"
      fi
    done <"$record"
  fi
  mv "$new_record" "$record"
  echo "Running sessions load skills and CLAUDE.md at start: tell them to reread the changed files."
}

case "${1:-}" in
  check)
    found=$(problems)
    [ -z "$found" ] && { echo "$dest and $md_dest match the last deploy."; exit 0; }
    echo "Changed in $dest or $md_dest outside sohoffice-claude since the last deploy:"
    show "$found"
    exit 1
    ;;
  hook)
    found=$(problems 2>/dev/null || true)
    [ -z "$found" ] && exit 0
    list=$(echo "$found" | tr '\n' ',' | sed 's/,$//; s/,/, /g')
    msg="Global skills or CLAUDE.md changed outside sohoffice-claude ($list). Bring the changes into $src or $md_src, or run: just -f $repo/justfile check-skills"
    jq -n --arg m "$msg" '{systemMessage: $m}'
    ;;
  deploy) deploy "${2:-}" ;;
  *) echo "usage: skills.sh check | deploy [force] | hook" >&2; exit 2 ;;
esac
