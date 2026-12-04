#!/usr/bin/env python3
"""Stand up a project's agent sessions, declared in <project>/.claude/sessions.json, as tabs of one cmux workspace.

Usage: cmux-up.py (or run-cmux-up, which finds PROJECT_DIR from the current directory)
       [--restart] [--dry-run] [PROJECT_DIR]

The workspace is the one titled with the manifest's "project"; else the one holding a role's tab, which is renamed to
it; else a new one in the project folder. Each role is a tab titled "<project> <role>", running claude with the same
arguments the Claude Sessions VS Code extension passes. cmux records a tab's launch arguments and replays them, with
the conversation's id, whenever it restores the tab, so a tab started here keeps its role prompt, model, effort and
Remote Control. A running tab started with other arguments is reported, and with --restart closed and reopened on
the same conversation. A missing tab resumes the role's newest conversation in the folder (titled "<project> <role>"
or "<role>"); only a role with none starts anew, with the stand-up message.
"""
import argparse
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from sessions_manifest import STAND_UP, by_machine, latest_conversation, read_manifest, role_prompt, this_machine, title_of, transcripts

ENV = {**os.environ, "CMUX_QUIET": "1"}  # Silence the legacy-command notices.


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


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project_dir", nargs="?", default=".")
    ap.add_argument("-r", "--restart", action="store_true",
                    help="close and reopen running tabs started with other arguments, on the same conversation")
    ap.add_argument("-n", "--dry-run", action="store_true", help="print the cmux commands without running them")
    opts = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)  # Keep stdout in order with the stderr lines.

    if not shutil.which("cmux"):
        # cmux is a macOS app; elsewhere there is nothing to stand up, so say so and leave it to run-deck-up.
        print("cmux is not installed on this machine (it runs on macOS only); use run-deck-up instead")
        return
    folder = Path(opts.project_dir).resolve()
    if not (folder / ".claude" / "sessions.json").is_file():
        sys.exit(f"no .claude/sessions.json in {folder}")
    project, specs = read_manifest(folder)
    # Sessions the manifest places on another machine are listed, never started here.
    specs, elsewhere = by_machine(specs, this_machine())
    for role, machine in elsewhere.items():
        print(f"{role}: runs on {machine}; skipped on this machine")
    tab_names = {f"{project} {s['role']}" for s in specs}
    history = {f.stem: f for f in transcripts(folder)}

    def run(*args):
        if opts.dry_run:
            print(shlex.join(["cmux", *args]))
            return ""
        return cmux(*args)

    # The project's workspace: titled with the project, else the one holding a role's tab, renamed to the project.
    all_ws = workspaces()
    ws = next((w for w in all_ws if w["title"] == project), None)
    if not ws:
        ws = next((w for w in all_ws if any(s.get("title") in tab_names for s in w["surfaces"])), None)
        if ws:
            run("workspace", "rename", ws["ref"], "--title", project)
            if not opts.dry_run:
                print(f"workspace {ws['ref']} renamed to {project}")

    failed = False
    width = max((len(s["role"]) for s in specs), default=0) + 1
    order = []  # The role tabs, in the manifest's order.

    # Each terminal tab once: what cmux recorded for it, and the title of that conversation.
    tabs = []
    for s in (ws or {}).get("surfaces", []):
        if s.get("type") == "terminal":
            sid, args = restore_record(ws["ref"], s)
            tabs.append({"surface": s, "sid": sid, "launched": args,
                         "conversation": title_of(history[sid]) if sid in history else None})

    for spec in specs:
        role = spec["role"]
        tag = f"{role}:".ljust(width)
        names = {f"{project} {role}", role}
        wanted = claude_args(project, spec)

        # The role's tab: titled with its full name, or recorded by cmux on one of the role's conversations.
        # A tab titled with the bare role alone may run anything, so it never counts.
        found = next((t for t in tabs if t["surface"].get("title") == f"{project} {role}"
                      or t["conversation"] in names), None)
        tab, session, launched = (found["surface"], found["sid"], found["launched"]) if found else (None, None, None)

        if tab:
            running = claude_running(tab)
            if running and launched == wanted:
                print(f"{tag} already running ({tab['ref']})")
                order.append(tab["ref"])
                continue
            if tab.get("here"):  # Closing the tab the script runs in would stop the script.
                print(f"{tag} needs reopening, but this script runs in its tab ({tab['ref']}); run again from "
                      "another tab", file=sys.stderr)
                order.append(tab["ref"])
                failed = True
                continue
            if running and not opts.restart:
                print(f"{tag} runs with other arguments ({tab['ref']}); run again with --restart to reopen it "
                      "on the same conversation", file=sys.stderr)
                order.append(tab["ref"])
                failed = True
                continue
            # Not running, or to be restarted: close the tab and reopen it below, on its conversation.
            run("close-surface", "--workspace", ws["ref"], "--surface", tab["ref"], "--force")

        # A conversation with no message yet has no transcript, and claude cannot resume it.
        resume = (session if tab and session in history else None) or latest_conversation(folder, names)
        command = shlex.join(["claude", *(["--resume", resume] if resume else []), *wanted])
        label = ("restarted" if tab else "resumed") + f" conversation {resume}" if resume else "launched"
        if ws:
            out = run("new-surface", "--workspace", ws["ref"], "--working-directory", str(folder),
                      "--command", command, "--focus", "false")
            ref = next((w for w in out.split() if w.startswith("surface:")), f"<{role}>")
        else:
            out = run("workspace", "create", "--name", project, "--cwd", str(folder), "--command", command,
                      "--focus", "false")
            ws_ref = next((w for w in out.split() if w.startswith("workspace:")), "<workspace>")
            ws = {"ref": ws_ref, "title": project, "surfaces": []}
            ref = f"<{role}>"
            for _ in range(0 if opts.dry_run else 20):  # The new workspace lists its tab only after a moment.
                created = next((w for w in workspaces() if w["ref"] == ws_ref), None)
                if created and created["surfaces"]:
                    ref = created["surfaces"][0]["ref"]
                    break
                time.sleep(0.5)
        order.append(ref)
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

    # Keep the role tabs first, in the manifest's order. A tab in another pane cannot move: leave it.
    for index, ref in enumerate(order):
        args = ["reorder-surface", "--workspace", ws["ref"], "--surface", ref, "--index", str(index)]
        if opts.dry_run:
            print(shlex.join(["cmux", *args]))
        elif ref.startswith("surface:"):
            cmux(*args, check=False)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
