#!/usr/bin/env python3
"""List the version of each component installed on this machine, and whether it is the latest on origin/main.

Usage: installed-versions.py     (or: just installed-versions)

The installed files carry no version, so a copied component's version is found by its content: the newest commit on
origin/main that changed the component's files and holds exactly what is installed. A linked command runs from the clone
it links to, so its version is that clone's HEAD. Nothing is installed or changed; only origin/main is fetched.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
REF = "refs/remotes/origin/main"

# (name, recipe that installs it, {path in the repo: installed path below the home folder}). A path that ends in "/"
# is a folder of folders, each installed whole beside others that are not ours.
COPIES = [
    ("skills", "deploy-skills", {"skills/": ".claude/skills/"}),
    ("rules (Claude Code)", "deploy-skills", {"global/AGENTS.md": ".claude/CLAUDE.md"}),
    ("rules (Codex)", "deploy-skills", {"global/AGENTS.md": ".codex/AGENTS.md"}),
    ("rules (Antigravity)", "deploy-skills", {"global/AGENTS.md": ".gemini/config/AGENTS.md"}),
    ("md-preview", "install-md-preview", {"md-preview/md-preview": ".claude/md-preview/md-preview"}),
    ("slides", "install-slides", {"slides/slides": ".claude/slides/slides"}),
    ("agent-deck-web", "install-agent-deck-web",
     {"agent-deck-web/config.toml": ".config/agent-deck-web/agent-deck/config.toml"}),
    ("role-context", "install-role-context", {"role-context/role-context": ".claude/role-context/role-context"}),
    ("compact-language", "install-compact-language",
     {"compact-language/compact-language": ".claude/compact-language/compact-language"}),
    ("idle-guard", "install-idle-guard", {"idle-guard/idle-guard": ".claude/idle-guard/idle-guard"}),
    ("background-status", "install-background-status",
     {f"background-status/{name}": f".claude/background-status/{name}"
      for name in ("background-status", "background_work.py", "owner_requests.py")}),
    ("fleet-status", "install-fleet-status",
     {"fleet-status/fleet-status": ".claude/fleet-status/fleet-status",
      "background-status/owner_requests.py": ".claude/fleet-status/owner_requests.py",
      "background-status/background_work.py": ".claude/fleet-status/background_work.py",
      "background-status/deck_count.py": ".claude/fleet-status/deck_count.py"}),
    ("skills-sync", "install-skills-sync", {"skills-sync/skills-sync": ".claude/skills-sync/skills-sync"}),
    ("session-watchdog", "install-session-watchdog",
     {"session-watchdog/session-watchdog": ".claude/session-watchdog/session-watchdog",
      "background-status/deck_count.py": ".claude/session-watchdog/deck_count.py"}),
    ("version-check", "install-version-check", {"version-check/version-check": ".claude/version-check/version-check"}),
    ("cmux-sidebar", "install-cmux-sidebar",
     {"cmux-sidebar/agents-tree.js": ".config/cmux/sidebars/agents-tree.js"}),
]

# (command in ~/.local/bin, recipe that links it)
LINKS = [
    ("run-deck-up", "install-run-deck-up"),
    ("run-cmux-up", "install-run-cmux-up"),
    ("outbox-pull", "install-outbox-pull"),
    ("gh-tickets", "install-gh-tickets"),
    ("gh-tickets-watch", "install-gh-tickets"),
    ("doc-items", "install-doc-items"),
    ("orchestrator-continue", "install-orchestrator-continue"),
]


def git(*args, repo=None):
    done = subprocess.run(["git", "-C", str(repo or REPO), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def fetch():
    """Bring origin/main up to date; returns why it could not, or None."""
    try:
        done = subprocess.run(["git", "-C", str(REPO), "fetch", "--quiet", "origin", "main"], capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, timeout=20,
                              env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except subprocess.TimeoutExpired:
        return "no answer within 20 s"
    # git says what went wrong first; over SSH its last lines are always the same advice.
    return None if done.returncode == 0 else (done.stderr.strip() or f"exit {done.returncode}").splitlines()[0]


def blob(path):
    """The ID git gives the file's content."""
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def tree(commit, paths):
    """{path in the repo: blob ID} of the files a commit holds at the paths."""
    files = {}
    for entry in git("ls-tree", "-r", "-z", commit, "--", *paths).split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            files[path] = meta.split()[2]
    return files


def installed(paths):
    """{path in the repo: blob ID} of what is installed at the paths; in a folder of folders, only the folders that main
    has or once had, so one that main deleted counts and one that is not ours does not."""
    files = {}
    for source, target in paths.items():
        base = Path.home() / target
        if not source.endswith("/"):
            if base.is_file():
                files[source] = blob(base)
            continue
        ever = git("log", "--format=", "--name-only", "--no-renames", "-z", REF, "--", source).split("\0")
        for folder in {path.strip()[len(source):].split("/")[0] for path in ever if path.strip()}:
            for path in (base / folder).rglob("*"):
                if path.is_file() and path.name != ".DS_Store":
                    files[source + path.relative_to(base).as_posix()] = blob(path)
    return files


def describe(commit, repo=None):
    return git("log", "-1", "--abbrev=7", "--format=%h %cs", commit, repo=repo)


def copy_version(recipe, paths):
    """(version, status) of a copied component."""
    commits = git("log", "--format=%H", REF, "--", *paths).split()
    found = installed(paths)
    if not found:
        return "-", "not installed"
    if not commits:
        return "unknown", "not on main yet"
    for behind, commit in enumerate(commits):
        if tree(commit, paths) == found:
            if not behind:
                return describe(commit), "latest"
            return describe(commit), f"outdated, {behind} behind {describe(commits[0])}: just {recipe}"
    return "unknown", f"matches no version on main; latest is {describe(commits[0])}"


def link_version(name, recipe):
    """(version, status) of a command linked into ~/.local/bin."""
    link = Path.home() / ".local/bin" / name
    if not link.is_symlink():
        return ("unknown", "not a link to a clone") if link.exists() else ("-", "not installed")
    target = link.resolve()
    if not target.exists():
        return "unknown", f"broken link to {target}: just {recipe}"
    try:
        clone = git("rev-parse", "--show-toplevel", repo=target.parent)
        version = describe("HEAD", repo=clone)
        branch = git("rev-parse", "--abbrev-ref", "HEAD", repo=clone)
        changed = git("status", "--porcelain", "--untracked-files=no", repo=clone)
    except subprocess.CalledProcessError:
        return "unknown", f"linked to {target}, which is not in a git clone"
    # git pull brings main only to a clone that is on it.
    hint = ": git pull there" if branch == "main" else ""
    try:
        ahead, behind = git("rev-list", "--left-right", "--count", f"HEAD...{git('rev-parse', REF)}",
                            repo=clone).split()
        notes = [f"{behind} behind main{hint}"] if behind != "0" else []
        notes += [f"{ahead} not on main"] if ahead != "0" else []
    except subprocess.CalledProcessError:
        # A clone of its own, which has not fetched the commit main is at.
        notes = [f"behind main, which it has not fetched{hint}"]
    if notes and branch != "main":
        notes += ["on no branch" if branch == "HEAD" else f"on branch {branch}"]
    notes += ["uncommitted changes"] if changed else []
    return version, f"{', '.join(notes) or 'latest'} (runs from {clone})"


def main():
    problem = fetch()
    try:
        print(f"origin/main: {describe(REF)}" + (f" (as last fetched; fetch failed: {problem})" if problem else ""))
    except subprocess.CalledProcessError:
        sys.exit(f"{REPO} has no origin/main to compare with")
    rows = [(name, *copy_version(recipe, paths)) for name, recipe, paths in COPIES]
    rows += [(name, *link_version(name, recipe)) for name, recipe in LINKS]
    for name, version, status in rows:
        print(f"{name:<22} {version:<19} {status}")


if __name__ == "__main__":
    main()
