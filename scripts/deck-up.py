#!/usr/bin/env python3
"""Stand up a project's agent sessions, declared in <project>/.claude/sessions.json, as agent-deck sessions.

Usage: deck-up.py (or run-deck-up, which finds PROJECT_DIR from the current directory) [--group NAME] [--skip ROLE]...
       [--dry-run] [PROJECT_DIR]

Each declared session becomes an agent-deck Claude session titled with its role, in the group named by
--group (default: the one group this folder's agent-deck sessions are already in, else the manifest's "project"). A session that is already running is left alone; a stopped one is
started again, resuming its conversation. A missing one is launched resuming the role's conversation in the folder
(titled with the role, or "<project> <role>" as the Claude Sessions extension names it); only a role with no such
conversation is launched anew, with the stand-up message. The role's conversation is the one the role-context hook
recorded last, at the session's start, /clear, /resume or compact; a stopped session whose agent-deck record names
another is pointed at it before it starts. With no record, a stopped session keeps agent-deck's conversation, and a
missing one takes the role's newest. For each role it prints the conversation, when it was last active and the
progress its last reply tells. The role prompt
(the same one the Claude Sessions VS Code extension appends as system prompt) is written to a file that
agent-deck appends at every start, restart and resume, so editing sessions.json and re-running updates it.
Every session runs in auto mode (claude --permission-mode auto), whatever agent-deck's own default is.
A session with a "machine" field runs only on the machine of that label ($SOHOFFICE_MACHINE, else
~/.config/sohoffice-claude/machine); one without runs only on a machine with no label. A machine with a label lists
the others as skipped. A machine with none, the Mac, starts them on their machine over SSH, with run-deck-up there, and
gives each a mirror here: an agent-deck session titled "<role> @<machine>" that attaches to it with remote_sessions.py,
so agent-deck web here shows it too.
A session or mirror that agent-deck only queues, because the group is at its max_concurrent cap, is reported as such and
the script exits 1; the cap is the user's setting and is never changed here.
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

from remote_sessions import stand_up
from sessions_manifest import (STAND_UP, alive, by_machine, last_active, latest_conversation, plain, read_manifest,
                               recorded_conversation, role_prompt, this_machine)


def resolve_group(selector, groups):
    """The full path of the group the selector names: its exact path, else the one group whose last path segment
    it is. A selector naming no group is a new group, used as given."""
    if selector in groups:
        return selector
    matches = [g for g in groups if g.split("/")[-1] == selector]
    if len(matches) > 1:
        sys.exit(f"group '{selector}' is ambiguous: {', '.join(sorted(matches))}; give its full path")
    return matches[0] if matches else selector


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


def report_start(tag, label, sid, group, result):
    """Print how a start went, given agent-deck's JSON answer to it. Returns False when the session only queued:
    agent-deck does that, with exit 0, when the group already runs as many sessions as its cap allows."""
    if result.get("status") != "queued":
        print(f"{tag} {label} ({sid})")
        return True
    raise_cap = shlex.join(["agent-deck", "group", "update", group, "--max-concurrent"])
    print(f"{tag} queued, not started ({sid}); group {group} is at its cap of {result.get('max_concurrent', '?')} "
          f"running sessions: raise it with `{raise_cap} <N>`, then run again", file=sys.stderr)
    return False


def is_mirror(session):
    """Whether the session runs `remote_sessions.py mirror`, from whichever checkout."""
    try:
        words = shlex.split(session.get("command") or "")
    except ValueError:
        return False
    return any(Path(a).name == "remote_sessions.py" and b == "mirror" for a, b in zip(words, words[1:]))


def mirror(tag, title, dest, remote_id, folder, group, existing, dry_run):
    """Stand up the agent-deck session that mirrors the session remote_id on dest. One that already does is left
    alone. Returns False when another session has the title, or when the mirror only queued."""
    current = existing.get(title)
    if current and not is_mirror(current):
        print(f"{tag} not mirrored; session {current['id']} has the title {title} but is no mirror", file=sys.stderr)
        return False
    running = bool(current) and alive(current)

    def command(sid):
        """What the mirror with this ID runs."""
        return "exec " + shlex.join(["python3", str(Path(__file__).resolve().with_name("remote_sessions.py")),
                                     "mirror", dest, remote_id, sid])

    if running and current["command"] == command(current["id"]) and current.get("tool") == "shell":
        print(f"{tag} already mirrored ({current['id']})")
        return True

    def run(*cmd):
        if dry_run:
            print(quoted(cmd))
            return None
        return deck(*cmd)

    if not current:
        added = run("add", str(folder), "-t", title, "-g", group, "--no-parent", "--json")
        current = json.loads(added) if added else {"id": f"<{title}>"}
    sid = current["id"]
    run("session", "set", sid, "command", command(sid))
    # agent-deck takes a command whose path contains "claude", as this repository's does, for a claude session, whose
    # flags and resume do not fit it. Only `session set` corrects that, so the session is not made with `launch`.
    run("session", "set", sid, "tool", "shell")
    answer = run("session", *(["restart", "--force"] if running else ["start"]), sid, "--json")
    return dry_run or report_start(tag, "mirrored", sid, group, json.loads(answer))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("-g", "--group", help="agent-deck group (default: the one group this folder's sessions are in, else the manifest's project)")
    ap.add_argument("-n", "--dry-run", action="store_true", help="print the agent-deck commands without running them")
    ap.add_argument("--skip", action="append", default=[], metavar="ROLE",
                    help="leave this role alone, for example because it runs elsewhere now (repeatable)")
    opts = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # Keep stdout in order with the stderr lines.

    folder = Path(opts.project_dir).resolve()
    if not (folder / ".claude" / "sessions.json").is_file():
        sys.exit(f"no .claude/sessions.json in {folder}")
    project, specs = read_manifest(folder)
    # Sessions the manifest places on another machine never run here: they are listed, or mirrored below.
    labelled, declared = this_machine(), specs
    specs, elsewhere = by_machine(declared, labelled)
    if labelled:
        for role, machine in elsewhere.items():
            print(f"{role}: runs on {machine}; skipped on this machine")
    for role in opts.skip:
        print(f"{role}: skipped (--skip)")
    specs = [s for s in specs if s["role"] not in opts.skip]
    # Titles without the number of requests the session leaves for the Owner (#159).
    here = [{**s, "title": plain(s["title"])} for s in json.loads(deck("list", "--json"))
            if s.get("path") == str(folder) and not s.get("archived")]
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
        # The names a role's session goes by: agent-deck's title (the role), and the Claude Sessions extension's.
        names = {role, f"{project} {role}", f"{group} {role}"}
        recorded = recorded_conversation(folder, names)

        def about(conversation):
            """Print which conversation this is, under the role's line."""
            line = conversation and last_active(folder, conversation)
            if line:
                print(f"{'':{width}} {line}")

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
            # A parent that now runs on another machine is unlinked: agent-deck links parent and child on one machine only.
            parent = spec.get("parent")
            if parent in elsewhere and shown.get("parent_session_id"):
                unset_cmd = ["session", "unset-parent", current["id"]]
                print(f"{tag} parent '{parent}' runs on {elsewhere[parent]}; unlinking it ({current['id']})")
                if opts.dry_run:
                    print(quoted(unset_cmd))
                else:
                    deck(*unset_cmd)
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
            resume = recorded_conversation(folder, names, resumable=False) or shown.get("claude_session_id")
            print(f"{tag} already running{f' on conversation {resume}' if resume else ''} ({current['id']})")
            about(resume)
            continue
        if current:
            cmd = ["session", "start", current["id"], "--json"]
            if shown.get("title") not in (None, role):
                # agent-deck names the claude it starts after the title: take the number of requests off first. The
                # fleet-status hook puts it back.
                set_cmd = ["session", "set", current["id"], "title", role]
                if opts.dry_run:
                    print(quoted(set_cmd))
                else:
                    deck(*set_cmd)
            # agent-deck resumes the conversation it recorded, which a /clear or /resume in the session does not
            # update (#77): point it at the one role-context recorded last, when that is another.
            stored = shown.get("claude_session_id")
            resume = recorded or stored
            other = f", not agent-deck's {stored or 'none'}" if recorded and recorded != stored else ""
            label = f"started on conversation {resume}{other}" if resume else "started"
            if opts.dry_run and resume:
                print(f"{tag} conversation {resume}{other}")
            if other:
                set_cmd = ["session", "set", current["id"], "claude-session-id", recorded]
                if opts.dry_run:
                    print(quoted(set_cmd))
                else:
                    deck(*set_cmd)
        else:
            cmd = ["launch", str(folder), "-c", "claude", "-t", role, "-g", group,
                   "--instructions-file", str(prompt_file), "--no-assert-done", "--no-tag", "--json",
                   # Auto mode, with skip-permissions off: agent-deck's dangerous_mode default would override it.
                   "--auto-mode", "--skip-permissions=false"]
            # Resume the role's previous conversation in this folder: the one role-context recorded last, else the
            # newest one named for the role. Only a role with none stands up anew.
            resume = recorded or latest_conversation(folder, names)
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
            if parent in elsewhere:
                # agent-deck links parent and child on one machine only.
                print(f"{tag} parent '{parent}' runs on {elsewhere[parent]}; launched without a parent")
                cmd += ["--no-parent"]
            elif parent and parent in existing:
                cmd += ["--parent", existing[parent]["id"]]
            elif parent in opts.skip:
                print(f"{tag} parent '{parent}' is skipped and has no session here; launched without a parent")
                cmd += ["--no-parent"]
            elif parent and not opts.dry_run:
                sys.exit(f"{role}: parent session '{parent}' not found; list it before {role} in sessions.json")
            else:
                cmd += ["--no-parent"]

        if opts.dry_run:
            print(quoted(cmd))
            about(resume)
            existing.setdefault(role, {"id": f"<{role}>", "tool": "claude"})
            continue
        result = json.loads(deck(*cmd))
        if not current:
            current = result.get("session", result)
            existing[role] = current
        if report_start(tag, label, current.get("id", "?"), group, result):
            about(resume)
        else:
            failed = True

    own = {s["role"] for s in specs}

    def running_here(role):
        """Where the role's claude runs on this machine, or None."""
        if role in own:  # Started above, so not in the list read before that.
            return "agent-deck, as this machine's sessions.json says"
        ids = [s["id"] for s in here if s.get("title") == role and s.get("tool") == "claude" and alive(s)]
        return f"agent-deck session ({ids[0]})" if ids else None

    # A machine with a label never connects to another: only the Mac holds a key for the others.
    for machine in [] if labelled else dict.fromkeys(elsewhere.values()):
        mspecs = [s for s in declared if s.get("machine") == machine]
        width = max(len(s["role"]) for s in mspecs) + 1
        ok, _, dest, sessions = stand_up(machine, mspecs, project, folder, opts.dry_run, width, running_here, opts.skip)
        for role, sid in sessions.items():
            ok = mirror(f"{role}:".ljust(width), f"{role} @{machine}", dest, sid, folder, group, existing,
                        opts.dry_run) and ok
        failed = failed or not ok
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
