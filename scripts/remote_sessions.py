#!/usr/bin/env python3
"""Reaching a project's sessions on another machine over SSH, for run-cmux-up and run-deck-up.

The destination is always "<account>@<machine>": the account is $SOHOFFICE_REMOTE_USER, else "agent", never the
default user of the ssh config, which may map the machine to another account. Before connecting, the effective
ssh config (ssh -G) must have IdentitiesOnly yes and an identity file that is not the Claude key, so a session
never logs in with the key meant for the read-only claude account.

stand_up starts the sessions placed on another machine there, with that machine's run-deck-up, and finds them.

Run as `remote_sessions.py mirror <account>@<machine> <agent-deck session id> <own agent-deck session id>`, it is what
a mirror runs: a session of this machine's agent-deck that attaches to one on another machine, so agent-deck web here
shows both (#151). It is given its own ID since agent-deck does not put it in the program's environment when it
restarts a session. Nobody may be looking at it, so it never ends or prompts: whatever ends the attach, a dropped
connection, a detach or a session that is not running there, it attaches again after a while. While it runs, it
copies the session's `status` and `headline` annotations, which the web's Fleet shows, to its own session every 10
seconds, and puts the number of requests the session leaves for the Owner in front of its own name (#159). A value
someone else set on the mirror is left alone; a machine that cannot be reached changes nothing.

Run as `remote_sessions.py attach <account>@<machine> <agent-deck session id>`, it is what a cmux tab runs: it
attaches to the session and ends when the user detaches; when the connection drops, it says so and reconnects,
checking the key again, when Enter is pressed. While it runs, it also shows the session's agent-deck status at the end
of its own tab's title, as "<title> · <status>", for the agents-tree sidebar: cmux's hooks cannot see a session on another machine. While the
session's turn is over, it follows that with the requests its last reply leaves for the Owner, " · owner <n>"
(#90), and shows the background work it left going (#92) as the local tab's hook does, both read on the machine
by background-status/remote_status.py over the same connection, from the transcript of the conversation the
role-context hook recorded last for the session: agent-deck's own record misses a /clear (#77, #93). It reads the
status every 10 seconds over a shared SSH connection, every 60 while the machine cannot be reached. With
cmux's default socket setting (cmuxOnly), only a program started in a cmux terminal may rename a tab, which is
why the tab's own program does it rather than a background service.

With "-" in the destination's place, `attach` does the same for a session of this machine's own agent-deck, without
SSH (#154): cmux's hooks cannot see a claude that runs in agent-deck's tmux either.
"""
import json
import os
import re
import shlex
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

from sessions_manifest import by_machine, parse_manifest, plain

import deck_count  # in background-status, which sessions_manifest puts on the path

# No ssh-agent forwarding and no port forwarding, whatever the ssh config says.
SSH_OPTIONS = ["-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes"]
# A mirror's connection never prompts, and ends within a minute when the network is gone.
MIRROR_OPTIONS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=15",
                  "-o", "ServerAliveCountMax=3"]
# The destination that stands for this machine, reached without SSH.
HERE = "-"
CLAUDE_KEY = "sohoffice-claude_ed25519"
SESSION_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
# A machine is a host name and an account a user name; neither may look like an ssh option.
MACHINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]*$")
ACCOUNT = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")


def destination(machine):
    """"<account>@<machine>", or None when either is not a plain name."""
    account = os.environ.get("SOHOFFICE_REMOTE_USER") or "agent"
    return f"{account}@{machine}" if MACHINE.match(machine) and ACCOUNT.match(account) else None


def key_problem(dest):
    """Why the effective ssh config for dest must not be used, or None when it may."""
    out = subprocess.run(["ssh", "-G", *SSH_OPTIONS, dest], capture_output=True, text=True)
    if out.returncode != 0:
        return f"ssh -G {dest} failed: {out.stderr.strip()}"
    config = [line.split(None, 1) for line in out.stdout.splitlines() if line.strip()]
    only = any(k.lower() == "identitiesonly" and v.strip() == "yes" for k, v in config)
    files = [v.strip() for k, v in config if k.lower() == "identityfile"]
    user, _, host = dest.partition("@")
    fix = (f"In ~/.ssh/config, give {dest} its own key, and keep {CLAUDE_KEY} in a block limited to user claude:\n"
           f"    Match originalhost {host} user {user}\n"
           f"      IdentityFile ~/.ssh/<a key that logs in as {user}>\n"
           f"      IdentitiesOnly yes\n"
           f"Check with: ssh -G {dest} | grep -iE '^(identityfile|identitiesonly) '")
    if not only:
        return f"ssh -G {dest} has no 'identitiesonly yes', so ssh may offer any key it holds.\n{fix}"
    if not files:
        return f"ssh -G {dest} lists no identity file.\n{fix}"
    claude = [f for f in files if Path(f).name == CLAUDE_KEY]
    if claude:
        # IdentityFile adds up: a Host block without "user claude" gives the Claude key to every account.
        return f"ssh -G {dest} uses the Claude key ({', '.join(claude)}), which is only for claude@{host}.\n{fix}"
    return None


def connect_problem(dest):
    """Why dest cannot be reached now, or None when it can."""
    out = subprocess.run(["ssh", *SSH_OPTIONS, "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", dest, "true"],
                         capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return None if out.returncode == 0 else (out.stderr.strip() or f"ssh exited with status {out.returncode}")


def login_shell(command):
    """A remote command run in a login shell, so ~/.local/bin is on PATH."""
    return shlex.join(["bash", "-lc", command])


def attach_command(session_id):
    return login_shell(shlex.join(["agent-deck", "session", "attach", session_id]))


def stand_up(machine, mspecs, project, folder, dry_run, width, running_here, skip=()):
    """Start the sessions placed on another machine there with its run-deck-up, and find them in its agent-deck.
    Returns (ok, project there, destination, {role: session id}); ok is False when something failed, which is printed.

    running_here gives where a role's claude runs on this machine, or None: it would show twice under one Remote
    Control name, so it is not started there. The roles in skip are left alone."""
    def fail(message):
        print(f"{machine}: {message}", file=sys.stderr)
        return False

    dest = destination(machine)
    failed = (False, project, dest, {})
    if not dest:
        fail(f"'{machine}' or the account '{os.environ.get('SOHOFFICE_REMOTE_USER')}' is not a plain name; "
             "not connecting")
        return failed
    try:
        rel = folder.relative_to(Path.home())
    except ValueError:
        fail(f"{folder} is not under your home folder, so its folder on {machine} is unknown")
        return failed
    problem = key_problem(dest)
    if problem:
        fail(f"not connecting to {dest}:\n{problem}")
        return failed
    problem = connect_problem(dest)
    if problem:
        fail(f"cannot reach {dest}; its sessions are left as they are:\n{problem}")
        return failed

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
        return failed
    try:
        remote_dir, manifest = out.split("\0")
        rproject, rspecs = parse_manifest(manifest, Path(remote_dir).name)
    except ValueError:
        fail(f"cannot read .claude/sessions.json on {dest}")
        return failed
    there = [s["role"] for s in by_machine(rspecs, machine)[0]]
    here = [s["role"] for s in mspecs]
    if set(there) != set(here) or rproject != project:
        print(f"{machine}: its sessions.json differs from this one (here: {project}: {', '.join(here) or 'none'}; "
              f"there: {rproject}: {', '.join(there) or 'none'}); following {machine}'s", file=sys.stderr)

    ok = True
    left = [r for r in there if r in skip]
    for role in there:
        where = None if role in skip else running_here(role)
        if where:
            print(f"{role}:".ljust(width) + f" runs in a local {where}; not started on {machine}", file=sys.stderr)
            left.append(role)
            ok = False
    there = [r for r in there if r not in left]

    deck = ["run-deck-up", *(["-n"] if dry_run else []), *[a for r in left for a in ("--skip", r)]]
    up = ["ssh", *SSH_OPTIONS, dest, login_shell(f"{cd} && {shlex.join(deck)}")]
    print(f"{machine}: {shlex.join(up)}")
    if subprocess.run(up, stdin=subprocess.DEVNULL).returncode != 0:
        ok = fail(f"run-deck-up on {dest} failed")

    listing = remote("agent-deck list --json")
    if listing is None:
        return failed
    try:
        sessions = [s for s in json.loads(listing) if s.get("path") == remote_dir and not s.get("archived")]
    except ValueError:
        fail(f"cannot read agent-deck's sessions on {dest}")
        return failed
    # The group run-deck-up used, chosen as it chooses without -g: the one group of this folder's sessions,
    # else the project.
    groups = {s.get("group") for s in sessions}
    group = groups.pop() if len(groups) == 1 else rproject
    found = {}
    for role in there:
        matches = [s for s in sessions if s.get("group") == group and plain(s.get("title")) == role]
        if not matches and dry_run:
            print(f"{role}:".ljust(width) + f" gets attached once run-deck-up on {machine} has launched it")
        elif not matches:
            ok = fail(f"{role} has no agent-deck session in group {group} of {remote_dir}; not attached")
        elif len(matches) > 1 or matches[0].get("tool") != "claude":
            ok = fail(f"{role}: {len(matches)} agent-deck sessions titled {role} in group {group}, or not claude; "
                      "not attached")
        elif not SESSION_ID.match(matches[0]["id"]):
            ok = fail(f"{role}: unexpected agent-deck session id {matches[0]['id']!r}; not attached")
        else:
            found[role] = matches[0]["id"]
    return ok, rproject, dest, found


# The statuses a tab title can end with: agent-deck's own, "not running" when agent-deck does not list the
# session, "offline" when the machine cannot be reached or read, and "unknown" for a status agent-deck adds later.
# A turn that has ended while work it started in the background goes on is shown by that work instead: "subagent",
# "shell" or "monitoring" (#83), read from the transcript as for a local session (#92), else from agent-deck.
STATES = ("running", "waiting", "idle", "stopped", "error", "not running", "offline", "unknown",
          "subagent", "shell", "monitoring")
# agent-deck substates that keep a "waiting" session waiting for someone; any other "waiting" is shown as "idle".
STALLED = ("interactive-menu", "usage-limit", "model-limit", "account-blocked")
# agent-deck's background_work kinds, as the states above: used only when the transcript cannot be read, since
# agent-deck misses some (#92).
BACKGROUND = {"agent": "subagent", "workflow": "subagent", "bash": "shell", "monitor": "monitoring",
              "watcher": "monitoring"}
STATUS_SUFFIX = re.compile(r" · (?:" + "|".join(STATES) + r")$")
OWNER_SUFFIX = re.compile(r" · owner \d+$")
# The states of a session whose turn is over, so its last reply may be waiting for the Owner.
TURN_OVER = ("idle", "waiting", "subagent", "shell", "monitoring")
BACKGROUND_STATUS = Path(__file__).resolve().parent.parent / "background-status"
# The modules remote_status.py imports, sent ahead of it.
REMOTE_MODULES = ("owner_requests", "background_work", "deck_count")
# Sent after them, run as `python3 - <name>... -- <transcript> <tmux session> [<stamp>]`: it puts in the
# transcript's place that of the conversation role-context recorded last under one of the names in the
# transcript's project, as sessions_manifest.recorded_conversation picks it, so remote_status.py reads that one.
CURRENT_TRANSCRIPT = '''
import os as _os, re as _re, sys as _sys
from urllib.parse import unquote as _unquote
from deck_count import plain as _plain
def _current(path, names):
    folder, found = _os.path.dirname(path), []
    records = _os.path.join(_os.path.expanduser("~/.local/state/sohoffice-claude/conversations"),
                            _os.path.basename(folder))
    for name in _os.listdir(records) if _os.path.isdir(records) else []:
        if _plain(_unquote(name)) not in names:
            continue
        record = _os.path.join(records, name)
        try:
            with open(record) as f:
                conversation, at = f.read().strip(), _os.stat(record).st_mtime
        except OSError:
            continue
        if _re.fullmatch(r"[0-9a-f-]{36}", conversation) and _os.path.isfile(_os.path.join(folder, conversation + ".jsonl")):
            found.append((at, conversation))
    return _os.path.join(folder, max(found)[1] + ".jsonl") if found else path
_at = _sys.argv.index("--")
_sys.argv = [_sys.argv[0], _current(_sys.argv[_at + 1], _sys.argv[1:_at]), *_sys.argv[_at + 2:]]
'''
POLL_SECONDS = 10
OFFLINE_POLL_SECONDS = 60
CMUX_ENV = {**os.environ, "CMUX_QUIET": "1"}  # Silence the legacy-command notices.


# A Unix socket path holds at most 103 bytes on macOS (107 on Linux). OpenSSH binds the shared connection's socket
# at "<ControlPath>.<16 random characters>" first, and %C is a 40-character hash.
SOCKET_PATH_MAX = 103


def control_folder():
    """The folder of the shared connections' sockets, or None when a socket in it would be too long to bind."""
    folder = Path.home() / ".ssh" / "sohoffice-cm"
    return folder if len(os.fsencode(f"{folder}/")) + 40 + 17 <= SOCKET_PATH_MAX else None


def control_options():
    """SSH options that share one connection to a machine between the status reads of all its tabs, or none when
    the socket path would be too long, so each read then logs in on its own."""
    folder = control_folder()
    if not folder:
        return []
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return ["-o", f"ControlPath={folder}/%C"]


def read_options(control):
    """SSH options for a read that never prompts and gives up in about 5 seconds, with control_options()."""
    return [*SSH_OPTIONS, "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", *control]


def shared_read(dest, command):
    """The result of a read-only command on dest over the shared connection, or None when it did not answer. Never
    prompts, and gives up on an unreachable machine in about 5 seconds."""
    if dest == HERE:
        try:
            return subprocess.run(["sh", "-c", command], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                  timeout=30)
        except (OSError, subprocess.TimeoutExpired):
            return None
    if key_problem(dest):
        return None
    control = control_options()
    options = read_options(control)
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        # A shared connection is started on its own, with no pipes: one started by a command whose output is
        # captured keeps the pipe open after the command ends. When it cannot start, the read below logs in on
        # its own (ControlMaster=no falls back to a direct connection).
        if control and subprocess.run(["ssh", *options, "-O", "check", dest], timeout=15, **quiet).returncode != 0:
            subprocess.run(["ssh", *options, "-o", "ControlMaster=yes", "-o", "ControlPersist=60", "-f", "-N", dest],
                           timeout=15, **quiet)
        return subprocess.run(["ssh", *options, "-o", "ControlMaster=no", dest, login_shell(command)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None


def deck_status(dest, session_id):
    """The session's status on dest, one of STATES. Never prompts, and gives up on an unreachable machine in about
    5 seconds."""
    return deck_read(dest, session_id)[0]


def deck_read(dest, session_id):
    """(status, transcript path, names, tmux session, number) of the session on dest: the status as deck_status gives
    it, the path agent-deck lists for its transcript on that machine, or None, the names the session may run under
    there, its title without the number of requests, alone and after its group, as run-deck-up names it, the tmux
    session agent-deck runs it in, or None, and the number of requests in its title."""
    out = shared_read(dest, "agent-deck list --json")
    if out is None or out.returncode != 0:
        return "offline", None, [], None, 0
    try:
        sessions = [s for s in json.loads(out.stdout) if isinstance(s, dict)]
    except ValueError:
        return "offline", None, [], None, 0
    session = next((s for s in sessions if s.get("id") == session_id and not s.get("archived")), None)
    if session is None:
        return "not running", None, [], None, 0
    path, title, group, tmux = (session.get(k) for k in ("transcript_path", "title", "group", "tmux_session"))
    number, title = deck_count.number(title), plain(title)
    names = [n for n in (title, f"{group} {title}" if group and title else None) if isinstance(n, str) and n]
    tmux = tmux if isinstance(tmux, str) and SESSION_ID.match(tmux) else None
    return session_status(session), (path if isinstance(path, str) and path else None), names, tmux, number


def session_status(session):
    """One of STATES for agent-deck's record of a session."""
    status, substate = session.get("status"), session.get("substate")
    work = session.get("background_work")
    work = BACKGROUND.get(work.get("kind")) if isinstance(work, dict) else None
    # A finished turn whose background work goes on: agent-deck keeps it "running" for a subagent, a workflow or a
    # shell, and reads an armed monitor as "watching" at the prompt.
    if status == "running" and substate == "background-work" and work:
        return work
    if status in ("waiting", "idle") and substate not in STALLED and work == "monitoring":
        return work
    # agent-deck's "waiting" also covers a finished turn at an empty prompt that nobody has looked at in agent-deck
    # yet. Only these substates need someone: a question or a permission prompt, or a session stopped by a usage
    # limit, an unavailable model or a blocked account.
    if status == "waiting" and substate not in STALLED:
        return "idle"
    return status if status in STATES else "unknown"


def this_tab():
    """(workspace id, surface id, title) of the cmux tab this program runs in, or None outside cmux or when cmux
    does not answer."""
    surface = os.environ.get("CMUX_SURFACE_ID")
    if not surface:
        return None
    try:
        out = subprocess.run(["cmux", "--json", "--id-format", "both", "tree", "--all"], capture_output=True,
                             text=True, env=CMUX_ENV, stdin=subprocess.DEVNULL, timeout=10)
        tree = json.loads(out.stdout) if out.returncode == 0 else {}
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    for window in tree.get("windows") or []:
        for ws in window.get("workspaces") or []:
            for pane in ws.get("panes") or []:
                for s in pane.get("surfaces") or []:
                    if s.get("id") == surface:
                        return ws.get("id"), surface, s.get("title") or ""
    return None


def remote_script():
    """The program remote_read runs on the machine: the REMOTE_MODULES, the CURRENT_TRANSCRIPT prelude, then
    remote_status.py."""
    load = ["import sys as _sys, types as _types"]
    for name in REMOTE_MODULES:
        source = (BACKGROUND_STATUS / f"{name}.py").read_text()
        load.append(f"_module = _types.ModuleType({name!r}); _sys.modules[{name!r}] = _module; "
                    f"exec(compile({source!r}, {name + '.py'!r}, 'exec'), _module.__dict__)")
    return "\n".join(load) + CURRENT_TRANSCRIPT + (BACKGROUND_STATUS / "remote_status.py").read_text()


def remote_read(dest, path, last=None, names=(), tmux=None):
    """(stamp, requests, work, until) of the session on dest, read there by remote_status.py from its transcript:
    the requests its last reply leaves for the Owner, 0 when the Owner has written since; the kind of background
    work it left going, "" for none, or None when that cannot be told, as when the transcript or the claude process
    in the tmux session is not found; and when a timed work stops counting (an epoch), or None. (None, 0, None,
    None) when the machine or the transcript cannot be read. The transcript is that of the conversation role-context recorded last
    for one of the session's names in path's project, else path. last is the result of the previous read: while
    its stamp is unchanged and no timed work has stopped counting, dest does not read the transcript again."""
    known = [last[0]] if last and last[0] and (last[3] is None or last[3] > time.time()) else []
    command = ["python3", "-", *names, "--", path, tmux or "-", *known]
    if dest != HERE:
        command = ["ssh", *read_options(control_options()), "-o", "ControlMaster=no", dest,
                   login_shell(shlex.join(command))]
    try:
        out = subprocess.run(command,
                             input=remote_script(), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None, 0, None, None
    words = out.stdout.split()
    if out.returncode != 0 or not words:
        return None, 0, None, None
    if len(words) == 1 and words == known:
        return last
    if len(words) != 4 or not words[1].isdigit():
        return None, 0, None, None
    work = {"-": "", "?": None}.get(words[2], words[2])
    try:
        until = None if words[3] == "-" else float(words[3])
    except ValueError:
        return None, 0, None, None
    return words[0], int(words[1]), (work if work in ("", None, *BACKGROUND.values()) else None), until


def reply_digest(stamp):
    """The digest of the last reply that remote_status.py ends its stamp with, or None."""
    digest = (stamp or "").rpartition(":")[2]
    return None if digest in ("", "-") else digest


def plain_title(title):
    """A tab's title without the status and the Owner's requests show_status ends it with."""
    return STATUS_SUFFIX.sub("", OWNER_SUFFIX.sub("", title))


def show_status(state, owner=0, reply=None, badge=None):
    """End this tab's title with " · <state>", then " · owner <n>" while the Owner has requests, or with nothing
    when state is None. The title is read each time, so a rename by run-cmux-up or by hand is kept.

    reply is the digest of the reply that leaves the requests. badge is a dict the caller keeps between calls: under
    "shown", the reply whose requests the title carries; under "cleared", the one whose requests were taken off it
    since, from the sidebar (#124), which are not put back. The sidebar leaves the state on the title; a title
    without either was renamed whole, as run-cmux-up does, and gets both back."""
    badge = {} if badge is None else badge
    tab = this_tab()
    if not tab:
        return
    ws, surface, title = tab
    if badge.get("shown") and not OWNER_SUFFIX.search(title) and STATUS_SUFFIX.search(title):
        badge["cleared"] = badge.pop("shown")
    if reply and reply == badge.get("cleared"):
        owner = 0
    base = plain_title(title)
    want = (f"{base} · {state}" if state else base) + (f" · owner {owner}" if state and owner else "")
    if not base or not ws:
        return
    if want != title:
        try:
            if subprocess.run(["cmux", "rename-tab", "--workspace", ws, "--surface", surface, want],
                              capture_output=True, env=CMUX_ENV, stdin=subprocess.DEVNULL, timeout=10).returncode:
                return
        except (OSError, subprocess.TimeoutExpired):
            return
    badge["shown"] = reply if state and owner else None


def read_state(dest, session_id, last):
    """(state, requests, reply, last): the state the session's tab shows, one of STATES, the requests its last reply
    leaves for the Owner while its turn is over, the digest of that reply, and last, remote_read's result for its
    transcript, given the one before. A conversation whose last reply leaves none has the number in the session's
    name there, which orchestrator-continue sets when it is stuck or could not send a cleared session its next work
    (#170, #188), with the transcript's stamp for the digest."""
    state, path, names, tmux, number = deck_read(dest, session_id)
    owner, reply = 0, None
    if state in TURN_OVER and not path:
        last = {}
    elif state in TURN_OVER:
        last = {path: remote_read(dest, path, last.get(path), names, tmux)}
        stamp, owner, work, _ = last[path]
        reply = reply_digest(stamp)
        if stamp and not owner and number:
            owner, reply = number, stamp
        # The transcript tells the background work, as on a local tab; a session waiting for someone stays so.
        if work is not None and state != "waiting":
            state = work or "idle"
    return state, owner, reply, last


def unread(state, last):
    """Whether read_state could not tell the session's requests, so the 0 it gave says nothing."""
    return state == "offline" or (state in TURN_OVER and not (last and all(read[0] for read in last.values())))


def report_status(dest, session_id, stop):
    """Show the session's status on this tab every 10 seconds, every 60 while it is offline, until stop is set."""
    last = {}  # transcript path -> remote_read's result for it
    told = deck_count.cleared(session_id)
    badge = {"cleared": told}  # show_status's record of the requests on the title
    while not stop.is_set():
        state, owner, reply, last = read_state(dest, session_id, last)
        if stop.is_set():
            break
        show_status(state, owner, reply, badge)
        if badge.get("cleared") != told:
            try:
                if clear_count(dest, session_id, badge["cleared"]):
                    told = badge["cleared"]
            except (OSError, subprocess.SubprocessError, ValueError):
                pass  # The next round tries again.
        stop.wait(OFFLINE_POLL_SECONDS if state == "offline" else POLL_SECONDS)


def clear_count(dest, session_id, cleared):
    """Take the requests of the reply cleared from the sidebar off agent-deck's list too (#159); False when the
    session cannot be read, to be tried again. A mirror reads the record itself. For a session here, its last reply is
    read again while the fleet-status hook waits: once it is another, the number in the list is that one's."""
    if dest != HERE:
        deck_count.clear(session_id, cleared)
        return True
    with deck_count.alone(session_id):
        deck_count.clear(session_id, cleared)
        state, _, reply, last = read_state(dest, session_id, {})
        if unread(state, last):
            return False
        if reply == cleared:
            deck_count.show_count(session_id, 0)
    return True


# The annotations a mirror copies: the column of the web's Fleet the session is in, and what its card shows.
MIRRORED = ("status", "headline")
# Seconds a mirror waits before it attaches again: doubled each time up to the last, and back to the first after an
# attach that lasted longer than that.
RETRY_SECONDS, RETRY_MAX_SECONDS = 5, 60


def annotate(own_id, *args):
    """Run `agent-deck session annotate` on the mirror's own session; returns its hints after the edit."""
    out = subprocess.run(["agent-deck", "session", "annotate", own_id, *args, "--json"], check=True,
                         capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=10).stdout
    return json.loads(out).get("hints") or {}


def remote_hints(dest, session_id):
    """The annotations of the session on dest, {} when agent-deck there has no such session, or None when they
    cannot be read."""
    out = shared_read(dest, shlex.join(["agent-deck", "session", "annotate", session_id, "--json"]))
    try:
        answer = json.loads(out.stdout) if out else None
    except ValueError:
        return None
    if not isinstance(answer, dict):
        return None
    if answer.get("success"):
        return answer.get("hints") or {}
    return {} if answer.get("code") == "NOT_FOUND" else None


def mirror_record(own_id):
    """Where a mirror keeps the values it set: {annotation: [value, ...]}. They outlast the program, which may
    start again on the same agent-deck session."""
    return (Path.home() / ".local" / "state" / "sohoffice-claude" / "mirrors" / own_id)


def copy_hints(own_id, hints):
    """Give the mirror's session the MIRRORED annotations of the one it attaches to, but leave alone a value that
    this program did not set."""
    now, path = annotate(own_id), mirror_record(own_id)
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        record = {}
    edits, kept = [], {}
    for key in MIRRORED:
        value, current = hints.get(key), now.get(key)
        if current is not None and current not in record.get(key, []):
            continue
        kept[key] = sorted({current, value} - {None})
        if value != current:
            edits += ["--unset", key] if value is None else ["--hint", f"{key}={value}"]
    if kept != record:
        # Written before the edit, with the value it replaces, so the one shown is known whether the edit works or not.
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps(kept))
        tmp.replace(path)
    if edits:
        annotate(own_id, *edits)


def request_count(dest, session_id, last):
    """(count, last): the requests the session on dest leaves for the Owner, without those cleared from the sidebar,
    or None when they cannot be read, and read_state's last."""
    state, owner, reply, last = read_state(dest, session_id, last)
    if unread(state, last):
        return None, last
    return 0 if reply and reply == deck_count.cleared(session_id) else owner, last


def report_hints(dest, session_id, own_id, stop):
    """Copy the session's annotations to the mirror, and put the number of requests it leaves for the Owner in front
    of the mirror's name, every 10 seconds, every 60 while they cannot be read, until stop is set."""
    last = {}
    while not stop.is_set():
        hints = remote_hints(dest, session_id)
        try:
            if hints is not None and not stop.is_set():
                copy_hints(own_id, hints)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass  # agent-deck did not answer here; the next round tries again.
        try:
            count, last = (None, last) if hints is None else request_count(dest, session_id, last)
            if count is not None and not stop.is_set():
                deck_count.show_count(own_id, count)
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        stop.wait(OFFLINE_POLL_SECONDS if hints is None else POLL_SECONDS)


def mirror_loop(dest, session_id):
    """Attach to the session again and again, whatever ends the attach, until interrupted."""
    # The session's own tmux on the other machine already shows a status line.
    subprocess.run(["tmux", "set-option", "status", "off"], capture_output=True)
    wait = RETRY_SECONDS
    while True:
        problem = key_problem(dest)
        if problem:
            message = f"Not connecting to {dest}:\n{problem}"
        else:
            if sys.stdin.isatty():
                # What was typed while it was disconnected must not reach the session.
                termios.tcflush(sys.stdin, termios.TCIFLUSH)
            began = time.monotonic()
            status = subprocess.run(["ssh", "-t", *SSH_OPTIONS, *MIRROR_OPTIONS, dest,
                                     attach_command(session_id)]).returncode
            if time.monotonic() - began > RETRY_MAX_SECONDS:
                wait = RETRY_SECONDS
            message = (f"Disconnected from {dest}." if status == 255 else
                       f"agent-deck session attach {session_id} on {dest} ended with status {status}.")
            print("\033c", end="")  # A dropped connection leaves the remote screen and its mouse mode behind.
        print(f"{message}\nTrying again in {wait} seconds.", flush=True)
        time.sleep(wait)
        wait = min(wait * 2, RETRY_MAX_SECONDS)


def mirror(dest, session_id, own_id):
    """Run as a mirror of the session: attach to it and copy its annotations, until interrupted."""
    stop = threading.Event()
    threading.Thread(target=report_hints, args=(dest, session_id, own_id, stop), daemon=True).start()
    try:
        mirror_loop(dest, session_id)
    except KeyboardInterrupt:
        return 1
    finally:
        stop.set()


def attach(dest, session_id):
    """Attach to the session until the user detaches; on a dropped connection, reconnect when Enter is pressed."""
    stop = threading.Event()
    reporter = threading.Thread(target=report_status, args=(dest, session_id, stop), daemon=True)
    if os.environ.get("CMUX_SURFACE_ID"):
        reporter.start()
    try:
        return attach_loop(dest, session_id)
    finally:
        # Not waited for: the tab closes when this program ends, title and all.
        stop.set()


def attach_loop(dest, session_id):
    if dest == HERE:
        status = subprocess.run(["agent-deck", "session", "attach", session_id]).returncode
        if status:
            print(f"\nagent-deck session attach {session_id} ended with status {status}.")
            input("Press Enter to close this tab. ")
        return status
    while True:
        problem = key_problem(dest)
        if problem:
            print(f"Not connecting to {dest}:\n{problem}")
        else:
            status = subprocess.run(["ssh", "-t", *SSH_OPTIONS, dest, attach_command(session_id)]).returncode
            if status == 0:  # Detached.
                return 0
            if status != 255:  # ssh connected and the attach failed, such as for a session that is gone.
                print(f"\nagent-deck session attach {session_id} on {dest} ended with status {status}.")
                input("Press Enter to close this tab. ")
                return status
            print(f"\nDisconnected from {dest}.")
        try:
            input("Press Enter to reconnect (Ctrl-C closes this tab). ")
        except (KeyboardInterrupt, EOFError):
            return 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["attach"] and len(sys.argv) == 4:
        run = attach
    elif sys.argv[1:2] == ["mirror"] and len(sys.argv) == 5:
        run = mirror
    else:
        sys.exit("usage: remote_sessions.py attach <account>@<machine>|- <agent-deck session id>\n"
                 "       remote_sessions.py mirror <account>@<machine> <agent-deck session id> "
                 "<own agent-deck session id>")
    dest, *ids = sys.argv[2:]
    user, _, machine = dest.partition("@")
    reachable = (MACHINE.match(machine) and ACCOUNT.match(user)) or (dest == HERE and run is attach)
    if not (all(map(SESSION_ID.match, ids)) and reachable):
        sys.exit(f"invalid destination or session id: {' '.join(sys.argv[2:])}")
    sys.exit(run(dest, *ids))
