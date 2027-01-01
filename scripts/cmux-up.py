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
the stand-up message. A reopened tab does the same, with the conversation cmux recorded for it before the newest. For
each role it prints the conversation, when it was last active and the progress its last reply tells.

A role whose "machine" names another host runs there: after checking the ssh key (see remote_sessions.py), the
script runs that host's run-deck-up over SSH, then gives the role a tab titled "<project> <role> @<machine>" that
attaches to its agent-deck session. Remote sessions are never stopped or restarted; --restart is for local tabs.

A role of this machine whose claude runs in this machine's agent-deck gets the same kind of tab, titled "<project>
<role> @agent-deck", instead of a claude of its own (#154). An agent-deck record that is not running does not count,
unless the manifest says "launcher": "agent-deck": then run-deck-up starts the roles first, so none of them starts in
a tab, as after a reboot.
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

from remote_sessions import HERE, plain_title, stand_up
from sessions_manifest import (STAND_UP, alive, by_machine, last_active, latest_conversation, launcher, plain, read_manifest,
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


def deck_sessions(folder):
    """{role: [session, ...]}: the claude sessions of this folder that run in this machine's agent-deck, by title,
    without the number of requests in front of it."""
    if not shutil.which("agent-deck"):
        return {}
    out = subprocess.run(["agent-deck", "list", "--json"], capture_output=True, text=True)
    if out.returncode != 0:  # Not {}: a role that runs there would get a second claude.
        sys.exit(f"agent-deck list failed, so what it runs is unknown:\n{out.stderr.strip()}")
    found = {}
    for s in json.loads(out.stdout):
        if s.get("path") == str(folder) and s.get("tool") == "claude" and not s.get("archived") and alive(s):
            found.setdefault(plain(s.get("title")), []).append(s)
    return found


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
    try:
        in_deck = launcher(folder) == "agent-deck"
    except ValueError as e:
        sys.exit(f"{folder / '.claude' / 'sessions.json'}: {e}")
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

    started = {}  # The roles whose claude runs in this machine's agent-deck.
    if specs or in_deck:  # With every role on another machine, run-deck-up still mirrors them here.
        started = deck_sessions(folder)
        live = live_local_names(history) if in_deck or started else {}
        in_tabs = {s["role"]: ref for s in all_specs if (ref := role_tab(live, project, s["role"]))}
        if in_deck:
            # A role that runs, in a tab or in agent-deck, is not started a second time: run-deck-up looks at one group
            # and one record per title, so it could take a stopped record of the role, or none, for the role.
            running = [*in_tabs, *(s["role"] for s in specs if s["role"] in started and s["role"] not in in_tabs)]
            up = [str(Path(__file__).resolve().with_name("deck-up.py")), *(["-n"] if opts.dry_run else []),
                  *[a for role in running for a in ("--skip", role)], str(folder)]
            print(shlex.join(["run-deck-up", *up[1:]]))
            failed |= subprocess.run([sys.executable, *up]).returncode != 0
            started = deck_sessions(folder)
            # A stopped session's tab closes by itself after a moment, and the workspace with its last tab.
            ws = ws and next((w for w in workspaces() if w["ref"] == ws["ref"]), None)

    for spec in specs:
        role = spec["role"]
        tag = f"{role}:".ljust(width)
        if in_deck or role in started:
            ids = [s["id"] for s in started.get(role, [])]
            if role in in_tabs:
                also = f" and in agent-deck ({', '.join(ids)}); close one of them" if ids else \
                    "; close it to run it in agent-deck"
                print(f"{tag} runs in a tab ({in_tabs[role]}){also}, then run again", file=sys.stderr)
            elif len(ids) == 1:
                placed[role] = attach_tab(tag, f"{project} {role} @agent-deck", HERE, ids[0], "in agent-deck", run,
                                          new_tab, lambda: ws)
                # The tab the role's claude ran in before: cmux would resume that claude when it reopens.
                old = local_tab(role)
                if old and not old["surface"].get("here"):
                    run("close-surface", "--workspace", ws["ref"], "--surface", old["surface"]["ref"], "--force")
                continue
            elif opts.dry_run and not ids:
                print(f"{tag} gets attached once run-deck-up has started it")
                continue
            elif ids:
                print(f"{tag} runs more than once in agent-deck ({', '.join(ids)}); stop all but one, then run again",
                      file=sys.stderr)
            else:
                print(f"{tag} does not run in agent-deck, so there is nothing to attach to", file=sys.stderr)
            failed = True
            continue

        def about(conversation):
            """Print which conversation this is, under the role's line."""
            line = conversation and last_active(folder, conversation)
            if line:
                print(f"{'':{width}} {line}")

        names = {f"{project} {role}", role}
        wanted = claude_args(project, spec)

        found = local_tab(role)
        spare = None  # The tab that keeps the workspace open while its only tab is replaced.
        tab, session, launched = (found["surface"], found["sid"], found["launched"]) if found else (None, None, None)

        # What role-context recorded comes first: cmux can miss a /clear, and then still has the conversation before it.
        kept = recorded_conversation(folder, names) or (session if session in history else None)
        if tab:
            running = claude_running(tab)
            if running and launched == wanted:
                current = recorded_conversation(folder, names, resumable=False) or kept
                print(f"{tag} already running{f' on conversation {current}' if current else ''} ({tab['ref']})")
                about(current)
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
            # Not running, or to be restarted: close the tab and reopen it below, on its conversation. cmux refuses to
            # close a workspace's only tab, so a plain shell holds its place meanwhile: opening claude first would
            # run the conversation twice at once.
            now = next((w for w in workspaces() if w["ref"] == ws["ref"]), ws)
            if len(now["surfaces"]) == 1:
                out = run("new-surface", "--workspace", ws["ref"], "--focus", "false")
                spare = next((w for w in out.split() if w.startswith("surface:")), "<spare>")
            run("close-surface", "--workspace", ws["ref"], "--surface", tab["ref"], "--force")

        # A conversation with no message yet has no transcript, and claude cannot resume it.
        resume = kept or latest_conversation(folder, names)
        command = shlex.join(["claude", *(["--resume", resume] if resume else []), *wanted])
        label = ("restarted" if tab else "resumed") + f" conversation {resume}" if resume else "launched"
        ref = new_tab(role, command)
        placed[role] = ref
        if spare:
            run("close-surface", "--workspace", ws["ref"], "--surface", spare, "--force")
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
        about(resume)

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


def role_tab(live, project, role):
    """The tab a role's claude runs in, from live_local_names, or None."""
    return next((live[k] for k in [("title", f"{project} {role}"), ("conversation", f"{project} {role}"),
                                   ("conversation", role)] if k in live), None)


def attach_tab(tag, title, dest, sid, where, run, new_tab, current_ws):
    """Give the agent-deck session sid on dest a tab that attaches to it, unless one does; returns the tab."""
    ws = current_ws()
    # The session's tab is the one whose processes attach to it; a title proves nothing.
    program, attach_line = "agent-deck" if dest == HERE else "ssh", " ".join(["session", "attach", sid])
    tab, connected = None, False
    for s in (ws or {}).get("surfaces", []):
        lines = [l for l in tty_commands(s) if sid in l and dest in l] if s.get("type") == "terminal" else []
        if lines:
            tab, connected = s, any(Path(l.split()[0]).name == program and attach_line in l for l in lines)
            break
    if tab and connected:
        if plain_title(tab.get("title") or "") != title:  # The tab's own program appends the status.
            run("rename-tab", "--workspace", ws["ref"], "--surface", tab["ref"], title)
        print(f"{tag} attached {where} ({tab['ref']})")
        return tab["ref"]
    command = "exec " + shlex.join(["python3", str(Path(__file__).resolve().with_name("remote_sessions.py")),
                                    "attach", dest, sid])
    ref = new_tab(tag.strip().rstrip(":"), command)
    run("rename-tab", "--workspace", current_ws()["ref"], "--surface", ref, title)
    if tab:  # The disconnected one, closed last: cmux refuses to close a workspace's only tab.
        run("close-surface", "--workspace", ws["ref"], "--surface", tab["ref"], "--force")
    print(f"{tag} {'reattached' if tab else 'attached'} to session {sid} {where} ({ref})")
    return ref


def remote_machine(machine, mspecs, project, folder, opts, width, run, new_tab, local_roles, history, current_ws,
                   placed):
    """Start the sessions placed on another machine there with its run-deck-up, and give each a tab here that
    attaches to it over SSH. Returns False when something failed; local sessions are handled either way."""
    live = {}

    def running_here(role):
        """The local tab a role's claude runs in, any tab or one started by this run, or None."""
        if not live:
            live.update(live_local_names(history) or {None: None})
        ref = role_tab(live, project, role)
        return f"tab ({ref or placed.get(role)})" if role in local_roles or ref else None

    ok, rproject, dest, sessions = stand_up(machine, mspecs, project, folder, opts.dry_run, width, running_here)
    for role, sid in sessions.items():
        placed[role] = attach_tab(f"{role}:".ljust(width), f"{rproject} {role} @{machine}", dest, sid, f"on {machine}",
                                  run, new_tab, current_ws)
    return ok


if __name__ == "__main__":
    main()
