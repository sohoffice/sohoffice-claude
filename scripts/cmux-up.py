#!/usr/bin/env python3
"""Stand up a project's agent sessions, declared in <project>/.claude/sessions.json, as tabs of one cmux workspace.

Usage: cmux-up.py (or run-cmux-up, which finds PROJECT_DIR from the current directory)
       [--restart] [--dry-run] [PROJECT_DIR]

The workspace is the one titled with the manifest's "project"; else the one holding a role's tab, which is renamed to
it; else a new one in the project folder. Each role is a tab titled "<project> <role>", running claude with the same
arguments the Claude Sessions VS Code extension passes. cmux records a tab's launch arguments and replays them, with
the conversation's id, whenever it restores the tab, so a tab started here keeps its role prompt, model, effort and
Remote Control. A running tab started with other arguments is reported, and with --restart closed and reopened on
the same conversation. A missing tab resumes the role's conversation in the folder (titled "<project> <role>"
or "<role>"): the one the role-context hook recorded last, else the newest; only a role with none starts anew, with
the stand-up message.

A role whose "machine" names another host runs there: after checking the ssh key (see remote_sessions.py), the
script runs that host's run-deck-up over SSH, then gives the role a tab titled "<project> <role> @<machine>" that
attaches to its agent-deck session. Remote sessions are never stopped or restarted; --restart is for local tabs.
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from remote_sessions import (SESSION_ID, SSH_OPTIONS, connect_problem, destination, key_problem, login_shell,
                             plain_title)
from sessions_manifest import (STAND_UP, by_machine, latest_conversation, parse_manifest, read_manifest,
                               recorded_conversation, role_prompt, this_machine, title_of, transcripts)

ENV = {**os.environ, "CMUX_QUIET": "1"}  # Silence the legacy-command notices.
# What the background-status hook appends to a local session's tab title: its background work (#83), then the
# Owner's requests (#90).
BACKGROUND_SUFFIX = re.compile(r"(?: · (?:subagent|shell|monitoring))?(?: · owner \d+)?$")


def cmux(*args, check=True):
    return subprocess.run(["cmux", *args], check=check, capture_output=True, text=True, env=ENV).stdout


def workspaces():
    """Every workspace of every window, with its surfaces."""
    tree = json.loads(cmux("--json", "tree", "--all"))
    found = []
    for window in tree.get("windows") or []:
        for ws in window.get("workspaces") or []:
            surfaces = [s for pane in ws.get("panes") or [] for s in pane.get("surfaces") or []]
            found.append({"ref": ws["ref"], "title": ws.get("title") or "", "surfaces": surfaces})
    return found


def tab_title(surface):
    """The tab's title without what the background-status hook appends to it."""
    return BACKGROUND_SUFFIX.sub("", surface.get("title") or "")


def claude_running(surface):
    """Whether a claude process runs on the tab's terminal."""
    tty = surface.get("tty")
    if not tty:
        return False
    out = subprocess.run(["ps", "-t", tty, "-o", "comm="], capture_output=True, text=True).stdout
    return any(Path(line.strip()).name == "claude" for line in out.splitlines())


def restore_record(ws, surface):
    """The conversation id and launch arguments cmux recorded for the tab, if any."""
    out = cmux("surface", "resume", "show", "--json", "--workspace", ws, "--surface", surface["ref"], check=False)
    try:
        record = json.loads(out).get("restore_record") or {}
    except json.JSONDecodeError:
        return None, None
    launch = (record.get("launch_command") or {}).get("arguments")
    return record.get("checkpoint_id"), (launch[1:] if launch else None)


def claude_args(project, spec):
    """The claude arguments for a role, as the Claude Sessions extension passes them."""
    name = f"{project} {spec['role']}"
    args = ["--name", name, "--append-system-prompt", role_prompt(project, spec).strip()]
    if spec.get("model"):
        args += ["--model", spec["model"]]
    if spec.get("effort"):
        args += ["--effort", spec["effort"]]
    if spec.get("remoteControl"):
        # One argument: cmux records "--remote-control <name>" without the name, so restores lose it.
        args += [f"--remote-control={name}"]
    return args + ["--permission-mode", "auto"]


def wait_ready(ws, surface):
    """Wait until claude shows its prompt in the tab, so cmux has recorded it and the tab carries its title."""
    for _ in range(90):
        if "⏵⏵" in cmux("read-screen", "--workspace", ws, "--surface", surface, "--lines", "40", check=False):
            return True
        time.sleep(1)
    return False


def tty_commands(surface):
    """The command lines of the processes on the tab's terminal."""
    tty = surface.get("tty")
    if not tty:
        return []
    return subprocess.run(["ps", "-t", tty, "-o", "args="], capture_output=True, text=True).stdout.splitlines()


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("-r", "--restart", action="store_true",
                    help="close and reopen running local tabs started with other arguments, on the same conversation")
    ap.add_argument("-n", "--dry-run", action="store_true",
                    help="print the cmux and ssh commands without running them; only read-only checks run")
    opts = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # Keep stdout in order with the stderr lines.

    if not shutil.which("cmux"):
        # cmux is a macOS app; elsewhere there is nothing to stand up, so say so and leave it to run-deck-up.
        print("cmux is not installed on this machine (it runs on macOS only); use run-deck-up instead")
        return
    folder = Path(opts.project_dir).resolve()
    if not (folder / ".claude" / "sessions.json").is_file():
        sys.exit(f"no .claude/sessions.json in {folder}")
    project, all_specs = read_manifest(folder)
    machine_label = this_machine()
    specs, elsewhere = by_machine(all_specs, machine_label)
    # Sessions placed on a named machine run there and get a tab here over SSH; those that run on a machine with
    # no label, when this one has a label, are listed and left alone.
    remote = {}
    for spec in all_specs:
        if spec["role"] in elsewhere and spec.get("machine"):
            remote.setdefault(spec["machine"], []).append(spec)
        elif spec["role"] in elsewhere:
            print(f"{spec['role']}: runs on {elsewhere[spec['role']]}; skipped on this machine")
    tab_names = {f"{project} {s['role']}" for s in specs}
    history = {f.stem: f for f in transcripts(folder)}
    width = max((len(s["role"]) for s in all_specs), default=0) + 1

    def run(*args):
        if opts.dry_run:
            print(shlex.join(["cmux", *args]))
            return ""
        return cmux(*args)

    # The project's workspace: titled with the project, else the one holding a role's tab, renamed to the project.
    all_ws = workspaces()
    ws = next((w for w in all_ws if w["title"] == project), None)
    if not ws:
        ws = next((w for w in all_ws if any(tab_title(s) in tab_names for s in w["surfaces"])), None)
        if ws:
            run("workspace", "rename", ws["ref"], "--title", project)
            if not opts.dry_run:
                print(f"workspace {ws['ref']} renamed to {project}")

    def new_tab(role, command):
        """Open a tab running the command in the project's workspace, creating the workspace if there is none."""
        nonlocal ws
        if ws:
            out = run("new-surface", "--workspace", ws["ref"], "--working-directory", str(folder),
                      "--command", command, "--focus", "false")
            return next((w for w in out.split() if w.startswith("surface:")), f"<{role}>")
        out = run("workspace", "create", "--name", project, "--cwd", str(folder), "--command", command,
                  "--focus", "false")
        ws_ref = next((w for w in out.split() if w.startswith("workspace:")), "<workspace>")
        ws = {"ref": ws_ref, "title": project, "surfaces": []}
        for _ in range(0 if opts.dry_run else 20):  # The new workspace lists its tab only after a moment.
            created = next((w for w in workspaces() if w["ref"] == ws_ref), None)
            if created and created["surfaces"]:
                return created["surfaces"][0]["ref"]
            time.sleep(0.5)
        return f"<{role}>"

    failed = False
    placed = {}  # The role tabs, by role, to put in the manifest's order.

    # Each terminal tab once: what cmux recorded for it, and the title of that conversation.
    tabs = []
    for s in (ws or {}).get("surfaces", []):
        if s.get("type") == "terminal":
            sid, args = restore_record(ws["ref"], s)
            tabs.append({"surface": s, "sid": sid, "launched": args,
                         "conversation": title_of(history[sid]) if sid in history else None})

    def local_tab(role):
        """The tab of a role's local session: titled with its full name, or recorded by cmux on one of the role's
        conversations. A tab titled with the bare role alone may run anything, so it never counts."""
        names = {f"{project} {role}", role}
        return next((t for t in tabs if tab_title(t["surface"]) == f"{project} {role}"
                     or t["conversation"] in names), None)

    for spec in specs:
        role = spec["role"]
        tag = f"{role}:".ljust(width)
        names = {f"{project} {role}", role}
        wanted = claude_args(project, spec)

        found = local_tab(role)
        tab, session, launched = (found["surface"], found["sid"], found["launched"]) if found else (None, None, None)

        if tab:
            running = claude_running(tab)
            if running and launched == wanted:
                print(f"{tag} already running ({tab['ref']})")
                placed[role] = tab["ref"]
                continue
            if tab.get("here"):  # Closing the tab the script runs in would stop the script.
                print(f"{tag} needs reopening, but this script runs in its tab ({tab['ref']}); run again from "
                      "another tab", file=sys.stderr)
                placed[role] = tab["ref"]
                failed = True
                continue
            if running and not opts.restart:
                print(f"{tag} runs with other arguments ({tab['ref']}); run again with --restart to reopen it "
                      "on the same conversation", file=sys.stderr)
                placed[role] = tab["ref"]
                failed = True
                continue
            # Not running, or to be restarted: close the tab and reopen it below, on its conversation.
            run("close-surface", "--workspace", ws["ref"], "--surface", tab["ref"], "--force")

        # A conversation with no message yet has no transcript, and claude cannot resume it.
        resume = ((session if tab and session in history else None) or recorded_conversation(folder, names)
                  or latest_conversation(folder, names))
        command = shlex.join(["claude", *(["--resume", resume] if resume else []), *wanted])
        label = ("restarted" if tab else "resumed") + f" conversation {resume}" if resume else "launched"
        ref = new_tab(role, command)
        placed[role] = ref
        if not opts.dry_run:
            if not wait_ready(ws["ref"], ref):
                print(f"{tag} claude did not show its prompt within 90 seconds ({ref}); check the tab",
                      file=sys.stderr)
                failed = True
            elif not resume:
                cmux("send", "--workspace", ws["ref"], "--surface", ref, STAND_UP)
                time.sleep(1)  # An Enter sent while claude still takes in the text is lost.
                cmux("send-key", "--workspace", ws["ref"], "--surface", ref, "enter")
        print(f"{tag} {label} ({ref})")

    local_roles = set(placed)  # The local roles, running or just started.
    for machine, mspecs in remote.items():
        failed |= not remote_machine(machine, mspecs, project, folder, opts, width, run, new_tab, local_roles,
                                     history, lambda: ws, placed)

    # Keep the role tabs first, in the manifest's order. A tab in another pane cannot move: leave it.
    order = [placed[s["role"]] for s in all_specs if s["role"] in placed]
    for index, ref in enumerate(order):
        args = ["reorder-surface", "--workspace", ws["ref"], "--surface", ref, "--index", str(index)]
        if opts.dry_run:
            print(shlex.join(["cmux", *args]))
        elif ref.startswith("surface:"):
            cmux(*args, check=False)
    sys.exit(1 if failed else 0)


def live_local_names(history):
    """The names of claude sessions running in any local cmux tab, in any workspace or window: each tab's title as
    ("title", <title>), and the title of the conversation cmux recorded for it as ("conversation", <title>)."""
    names = {}
    for w in workspaces():
        for s in w["surfaces"]:
            if s.get("type") != "terminal" or not claude_running(s):
                continue
            if tab_title(s):
                names.setdefault(("title", tab_title(s)), s["ref"])
            sid, _ = restore_record(w["ref"], s)
            if sid in history:
                names.setdefault(("conversation", title_of(history[sid])), s["ref"])
    return names


def remote_machine(machine, mspecs, project, folder, opts, width, run, new_tab, local_roles, history, current_ws,
                   placed):
    """Start the sessions placed on another machine there with its run-deck-up, and give each a tab here that
    attaches to it over SSH. Returns False when something failed; local sessions are handled either way."""
    def fail(message):
        print(f"{machine}: {message}", file=sys.stderr)
        return False

    dest = destination(machine)
    if not dest:
        return fail(f"'{machine}' or the account '{os.environ.get('SOHOFFICE_REMOTE_USER')}' is not a plain name; "
                    "not connecting")
    try:
        rel = folder.relative_to(Path.home())
    except ValueError:
        return fail(f"{folder} is not under your home folder, so its folder on {machine} is unknown")
    problem = key_problem(dest)
    if problem:
        return fail(f"not connecting to {dest}:\n{problem}")
    problem = connect_problem(dest)
    if problem:
        return fail(f"cannot reach {dest}; its sessions are left as they are:\n{problem}")

    cd = 'cd "$HOME"/' + shlex.quote(str(rel))

    def remote(command):
        """Run a read-only command in the project folder there; its output, or None with the error printed."""
        out = subprocess.run(["ssh", *SSH_OPTIONS, "-o", "BatchMode=yes", dest, login_shell(f"{cd} && {command}")],
                             capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if out.returncode != 0:
            fail(f"reading the project on {dest} failed:\n{out.stderr.strip()}")
            return None
        return out.stdout

    # The other machine's sessions.json decides what its run-deck-up starts; a difference, as before a pull
    # there, is listed.
    out = remote("printf '%s\\0' \"$PWD\" && cat .claude/sessions.json")
    if out is None:
        return False
    try:
        remote_dir, manifest = out.split("\0")
        rproject, rspecs = parse_manifest(manifest, Path(remote_dir).name)
    except ValueError:
        return fail(f"cannot read .claude/sessions.json on {dest}")
    there = [s["role"] for s in by_machine(rspecs, machine)[0]]
    here = [s["role"] for s in mspecs]
    if set(there) != set(here) or rproject != project:
        print(f"{machine}: its sessions.json differs from this one (here: {project}: {', '.join(here) or 'none'}; "
              f"there: {rproject}: {', '.join(there) or 'none'}); following {machine}'s", file=sys.stderr)

    # A role whose claude runs here, in any tab or started by this run, would show twice under one Remote Control
    # name: it is not started there.
    live = live_local_names(history)
    skip = []
    for role in there:
        ref = next((live[k] for k in [("title", f"{project} {role}"), ("conversation", f"{project} {role}"),
                                       ("conversation", role)] if k in live), None)
        if role in local_roles or ref:
            print(f"{role}:".ljust(width) + f" runs in a local tab ({ref or placed.get(role)}); "
                  f"not started on {machine}", file=sys.stderr)
            skip.append(role)
    ok = not skip
    there = [r for r in there if r not in skip]

    deck = ["run-deck-up", *(["-n"] if opts.dry_run else []), *[a for r in skip for a in ("--skip", r)]]
    up = ["ssh", *SSH_OPTIONS, dest, login_shell(f"{cd} && {shlex.join(deck)}")]
    print(f"{machine}: {shlex.join(up)}")
    if subprocess.run(up, stdin=subprocess.DEVNULL).returncode != 0:
        ok = fail(f"run-deck-up on {dest} failed")

    listing = remote("agent-deck list --json")
    if listing is None:
        return False
    try:
        sessions = [s for s in json.loads(listing) if s.get("path") == remote_dir and not s.get("archived")]
    except ValueError:
        return fail(f"cannot read agent-deck's sessions on {dest}")
    # The group run-deck-up used, chosen as it chooses without -g: the one group of this folder's sessions,
    # else the project.
    groups = {s.get("group") for s in sessions}
    group = groups.pop() if len(groups) == 1 else rproject

    ws = current_ws()
    surfaces = [s for s in (ws or {}).get("surfaces", []) if s.get("type") == "terminal"]
    for role in there:
        tag = f"{role}:".ljust(width)
        matches = [s for s in sessions if s.get("group") == group and s.get("title") == role]
        if not matches:
            if opts.dry_run:
                print(f"{tag} gets a tab on {machine} once run-deck-up there has launched it")
            else:
                ok = fail(f"{role} has no agent-deck session in group {group} of {remote_dir}; no tab opened")
            continue
        if len(matches) > 1 or matches[0].get("tool") != "claude":
            ok = fail(f"{role}: {len(matches)} agent-deck sessions titled {role} in group {group}, or not claude; "
                      "no tab opened")
            continue
        sid = matches[0]["id"]
        if not SESSION_ID.match(sid):
            ok = fail(f"{role}: unexpected agent-deck session id {sid!r}; no tab opened")
            continue
        title = f"{rproject} {role} @{machine}"
        # The role's tab is the one whose processes attach to its session; a title proves nothing.
        attach_line = " ".join(["session", "attach", sid])
        tab, connected = None, False
        for s in surfaces:
            lines = [l for l in tty_commands(s) if sid in l and dest in l]
            if lines:
                tab, connected = s, any(l.split()[0] == "ssh" and attach_line in l for l in lines)
                break
        if tab and connected:
            if plain_title(tab.get("title") or "") != title:  # The tab's own program appends the status.
                run("rename-tab", "--workspace", ws["ref"], "--surface", tab["ref"], title)
            print(f"{tag} attached on {machine} ({tab['ref']})")
            placed[role] = tab["ref"]
            continue
        if tab:  # Disconnected: open it again.
            run("close-surface", "--workspace", ws["ref"], "--surface", tab["ref"], "--force")
        command = "exec " + shlex.join(["python3", str(Path(__file__).resolve().with_name("remote_sessions.py")),
                                        "attach", dest, sid])
        ref = new_tab(role, command)
        ws = current_ws()
        run("rename-tab", "--workspace", ws["ref"], "--surface", ref, title)
        placed[role] = ref
        print(f"{tag} {'reattached' if tab else 'attached'} to session {sid} on {machine} ({ref})")
    return ok


if __name__ == "__main__":
    main()
