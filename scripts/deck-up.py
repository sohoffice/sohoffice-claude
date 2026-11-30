#!/usr/bin/env python3
"""Stand up a project's agent sessions, declared in <project>/.claude/sessions.json, as agent-deck sessions.

Usage: deck-up.py (or run-deck-up, which finds PROJECT_DIR from the current directory) [--group NAME] [--dry-run] [PROJECT_DIR]

Each declared session becomes an agent-deck Claude session titled with its role, in the group named by
--group (default: the one group this folder's agent-deck sessions are already in, else the manifest's "project"). A session that is already running is left alone; a stopped one is
started again, resuming its conversation. A missing one is launched resuming the role's newest conversation in the
folder (titled with the role, or "<project> <role>" as the Claude Sessions extension names it); only a role with no
such conversation is launched anew, with the stand-up message. The role prompt
(the same one the Claude Sessions VS Code extension appends as system prompt) is written to a file that
agent-deck appends at every start, restart and resume, so editing sessions.json and re-running updates it.
Every session runs in auto mode (claude --permission-mode auto), whatever agent-deck's own default is.
"""
import argparse
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

STAND_UP = ("Stand up: load your role's instructions as your system prompt says, confirm your role in one or two "
            "lines, then wait for instructions. Do not start any work yet.")


def read_manifest(folder: Path):
    data = json.loads((folder / ".claude" / "sessions.json").read_text())
    project = data.get("project") or folder.name
    sessions = []
    for s in data.get("sessions") or []:
        skills = [k for k in (s.get("skills") or ([s["skill"]] if s.get("skill") else [])) if k]
        # A session with no role or no skill cannot be named or told its role: skip it, as the extension does.
        if s.get("role") and skills:
            sessions.append({**s, "skills": skills})
    return project, sessions


def role_prompt(project, spec):
    first, *rest = spec["skills"]
    description = f", {spec['description']}" if spec.get("description") else ""
    return (f"You are the {spec['role']} of the {project} project{description}. "
            "At session start, and whenever their content is no longer in your context (for example after a "
            f"compaction), follow the project CLAUDE.md and invoke the {first} skill, which defines your role"
            + "".join(f", and the {s} skill" for s in rest) + ".\n")


TITLE = re.compile(rb'"type":"custom-title".*?"customTitle":"((?:[^"\\]|\\.)*)"')


def latest_conversation(folder: Path, names):
    """The newest Claude conversation in the folder whose latest title (--name or /rename) is one of the names."""
    transcripts = Path.home() / ".claude" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(folder))
    files = sorted(transcripts.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files:
        try:
            titles = TITLE.findall(f.read_bytes())
        except OSError:
            continue  # Unreadable transcript: skip it.
        if titles and json.loads(b'"' + titles[-1] + b'"') in names:
            return f.stem
    return None


def resolve_group(selector, groups):
    """The full path of the group the selector names: its exact path, else the one group whose last path segment
    it is. A selector naming no group is a new group, used as given."""
    if selector in groups:
        return selector
    matches = [g for g in groups if g.split("/")[-1] == selector]
    if len(matches) > 1:
        sys.exit(f"group '{selector}' is ambiguous: {', '.join(sorted(matches))}; give its full path")
    return matches[0] if matches else selector


def alive(session):
    """Whether the session's tmux session exists. Its status cannot tell: a session added but never started is
    "idle" too."""
    name = session.get("tmux_session")
    if not name:
        return False
    # Ask the same tmux server, with the same client, that agent-deck runs the session on.
    socket = ["-L", session["tmux_socket_name"]] if session.get("tmux_socket_name") else []
    tmux = session.get("tmux_binary") or "tmux"
    return subprocess.run([tmux, *socket, "has-session", "-t", f"={name}"], capture_output=True).returncode == 0


def with_auto_mode(args):
    """The extra claude arguments with any --permission-mode replaced by auto mode."""
    kept, skip = [], False
    for a in args:
        if skip or a.startswith("--permission-mode="):
            skip = False
            continue
        if a == "--permission-mode":
            skip = True
            continue
        kept.append(a)
    return kept + ["--permission-mode", "auto"]


def quoted(cmd):
    return shlex.join(["agent-deck", *cmd])


def deck(*args):
    return subprocess.run(["agent-deck", *args], check=True, capture_output=True, text=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("-g", "--group", help="agent-deck group (default: the one group this folder's sessions are in, else the manifest's project)")
    ap.add_argument("-n", "--dry-run", action="store_true", help="print the agent-deck commands without running them")
    opts = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # Keep stdout in order with the stderr lines.

    folder = Path(opts.project_dir).resolve()
    if not (folder / ".claude" / "sessions.json").is_file():
        sys.exit(f"no .claude/sessions.json in {folder}")
    project, specs = read_manifest(folder)
    here = [s for s in json.loads(deck("list", "--json")) if s.get("path") == str(folder) and not s.get("archived")]
    if opts.group:
        known, todo = set(), list(json.loads(deck("group", "list", "--json")).get("groups", []))
        while todo:  # Nested groups, empty ones included, are under "children".
            g = todo.pop()
            known.add(g["path"])
            todo += g.get("children") or []
        group = resolve_group(opts.group, known)
    else:
        # Keep the group this folder's sessions are already in, so a re-run never splits the team.
        groups = {s.get("group") for s in here}
        group = groups.pop() if len(groups) == 1 else project
    # One folder of role prompts per project folder, one file per exact role: never shared, stable across runs.
    # The folder keeps its first name, so sessions already pointing at their prompt files stay matched.
    state = (Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local" / "state")) / "deck-standup"
             / f"{re.sub(r'[^a-zA-Z0-9]', '-', str(folder))}-{hashlib.sha1(str(folder).encode()).hexdigest()[:8]}")

    # Sessions of this group and folder, by title.
    existing = {s["title"]: s for s in here if s.get("group") == group}
    failed = False
    dangerous_default = None  # agent-deck's [claude] dangerous_mode, read when first needed.
    # Pad "<role>:" to the longest role, so every line's status starts in the same column.
    width = max((len(s["role"]) for s in specs), default=0) + 1

    for spec in specs:
        role = spec["role"]
        tag = f"{role}:".ljust(width)
        slug = re.sub(r"[^A-Za-z0-9]+", "-", role).strip("-").lower()
        prompt_file = state / f"{slug}-{hashlib.sha1(role.encode()).hexdigest()[:8]}.md"
        if not opts.dry_run:
            prompt_file.parent.mkdir(parents=True, exist_ok=True)
            prompt_file.write_text(role_prompt(project, spec))

        current = existing.get(role)
        if current and current.get("tool") != "claude":
            print(f"{tag} skipped; session {current['id']} has this title but runs {current.get('tool')}, not claude",
                  file=sys.stderr)
            existing.pop(role)  # Never a parent for a child role either.
            failed = True
            continue
        if current:
            # A reused session gets the role prompt too, replacing any earlier prompt of this folder
            # and keeping its other instruction files; a running one picks it up at its next restart.
            shown = json.loads(deck("session", "show", "--json", current["id"]))
            files = [f["path"] for f in shown.get("instructions_files") or []]
            wanted = [f for f in files if not f.startswith(str(state) + os.sep)] + [str(prompt_file)]
            if files != wanted:
                set_cmd = ["session", "set", current["id"], "instructions-file", ",".join(wanted)]
                if opts.dry_run:
                    print(quoted(set_cmd))
                else:
                    deck(*set_cmd)
                    print(f"{tag} role prompt attached ({current['id']})")
            # Permission options are fixed when a session is created, and agent-deck cannot change them afterwards.
            # Skip-permissions takes precedence over auto mode, and nothing here can turn it off: report it, never start it.
            # A session that shows neither option may have none stored, and then takes agent-deck's dangerous_mode.
            skip = shown.get("skip_permissions")
            if not skip and not shown.get("auto_mode"):
                if dangerous_default is None:
                    dangerous_default = json.loads(deck("config", "get", "claude.dangerous_mode", "--json"))["value"] is True
                skip = dangerous_default
            if skip:
                print(f"{tag} may run with --dangerously-skip-permissions, which agent-deck cannot turn off; remove "
                      f"session {current['id']} and run again to relaunch it in auto mode, resuming its conversation",
                      file=sys.stderr)
                failed = True
                continue  # Never start it as it is.
            # A session created without auto mode gets the flag as an extra claude argument, also from its next start.
            args = current.get("extra_args") or []
            wanted_args = with_auto_mode(args)
            if shown.get("auto_mode") is not True and wanted_args != args:
                set_cmd = ["session", "set", current["id"], "extra-args", "--", *wanted_args]
                if opts.dry_run:
                    print(quoted(set_cmd))
                else:
                    deck(*set_cmd)
                    print(f"{tag} auto mode set ({current['id']})")
        if current and alive(current):
            print(f"{tag} already running ({current['id']})")
            continue
        if current:
            cmd = ["session", "start", current["id"]]
            label = "started"
        else:
            cmd = ["launch", str(folder), "-c", "claude", "-t", role, "-g", group,
                   "--instructions-file", str(prompt_file), "--no-assert-done", "--no-tag", "--json",
                   # Auto mode, with skip-permissions off: agent-deck's dangerous_mode default would override it.
                   "--auto-mode", "--skip-permissions=false"]
            # Resume the role's previous conversation in this folder: named by agent-deck (the role) or by the
            # Claude Sessions extension ("<project> <role>"). Only a role with none stands up anew.
            resume = latest_conversation(folder, {role, f"{project} {role}", f"{group} {role}"})
            if resume:
                cmd += ["--resume-session", resume]
                label = f"resumed conversation {resume}"
            else:
                cmd += ["-m", STAND_UP]
                label = "launched"
            if spec.get("model"):
                cmd += ["--model", spec["model"]]
            if spec.get("effort"):
                cmd += ["--effort", spec["effort"]]
            if spec.get("remoteControl"):
                cmd += ["--extra-arg", "--remote-control", "--extra-arg", f"{project} {role}"]
            parent = spec.get("parent")
            if parent and parent in existing:
                cmd += ["--parent", existing[parent]["id"]]
            elif parent and not opts.dry_run:
                sys.exit(f"{role}: parent session '{parent}' not found; list it before {role} in sessions.json")
            else:
                cmd += ["--no-parent"]

        if opts.dry_run:
            print(quoted(cmd))
            existing.setdefault(role, {"id": f"<{role}>", "tool": "claude"})
            continue
        out = deck(*cmd)
        if not current:
            current = json.loads(out)
            current = current.get("session", current)
            existing[role] = current
        print(f"{tag} {label} ({current.get('id', '?')})")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
