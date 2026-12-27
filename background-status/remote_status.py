#!/usr/bin/env python3
"""What a session on another machine shows on its cmux tab once its turn is over, read on that machine (#90, #92):
the requests its last reply leaves for the Owner (owner_requests.py) and the background work it left going
(background_work.py), by the same rules as a local session's tab.

scripts/remote_sessions.py sends this file, after owner_requests.py and background_work.py, to the machine and runs
it there as `python3 - <transcript path> <tmux session> [<stamp>]`, the tmux session being the one agent-deck runs
the session's claude in ("-" when agent-deck names none). It prints the stamp, then the count ("?" when the
transcript cannot be read), the kind of work ("-" for none, "?" when it cannot tell: the transcript or the claude
process is not found) and when to read again because a timed work stops counting (an epoch, or "-"). The stamp changes with the transcript (its mtime and size) and with the claude process (its
start), so when it is the one given, nothing changed and only the stamp is printed; a timed work's end is the
caller's to watch. After its last ":" the stamp carries a digest of the last reply, "-" for none, which tells a new
reply from other lines added to the transcript, such as a recap written while the session is idle (#124). It is part
of the stamp, not a word of its own, because a tab opened before an update of the clone sends this file but reads
four words. Only work started since the claude process did counts: an earlier process's is gone.
It needs nothing but Python 3 and tmux there, and runs after remote_sessions.py's CURRENT_TRANSCRIPT prelude, which
puts the transcript of the conversation role-context recorded for the session in the transcript path's place (#93).
"""
import os
import subprocess
import sys
import time

if "owner_requests" not in sys.modules:  # run from its folder, not sent with the modules
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import owner_requests  # noqa: E402
from background_work import background_work  # noqa: E402


def is_claude(command):
    return bool(command) and os.path.basename(command.split()[0]) == "claude"


def started(tmux_session):
    """When the claude process in the tmux session's pane started (an epoch, to the second), or None when the session
    or a claude in it is not found.

    The session is matched by its exact name ("=<name>:"): tmux takes a bare name that matches none as a prefix or a
    pattern, and "-" as the last session used, either of which may be another session's. The claude is the nearest
    to the pane's process, the process itself included, so a shell wrapping it is skipped, and a claude it runs, such
    as a reviewer's `claude -p`, is not taken for it; two at the same depth are None. ps gives each start itself,
    which does not move between reads, as an elapsed time would by a second.
    """
    if tmux_session == "-":
        return None
    try:
        pane = subprocess.run(["tmux", "display", "-p", "-t", f"={tmux_session}:", "#{pane_pid}"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
        out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,ppid=,lstart=,command="], capture_output=True,
                             text=True, timeout=10, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    procs = {}  # pid: (ppid, start, command)
    for line in out.splitlines():
        fields = line.split(None, 7)
        if len(fields) >= 7 and fields[0].isdigit() and fields[1].isdigit():
            procs[int(fields[0])] = (int(fields[1]), " ".join(fields[2:7]), fields[7] if len(fields) == 8 else "")
    level, seen = [int(pane)] if pane.isdigit() and int(pane) in procs else [], set()
    while level:
        found = [pid for pid in level if is_claude(procs[pid][2])]
        if found:
            if len(found) > 1:
                return None
            try:
                return int(time.mktime(time.strptime(procs[found[0]][1], "%a %b %d %H:%M:%S %Y")))
            except ValueError:
                return None
        seen.update(level)
        level = [pid for pid, (ppid, _, _) in procs.items() if ppid in level and pid not in seen]
    return None


def main(path, tmux_session, known=None):
    now = time.time()
    since = started(tmux_session)
    stamp = f"{owner_requests.stamp(path)}:{since}"
    if known and known.rpartition(":")[0] == stamp:
        return known
    kind, until = "?", None
    if since is not None:
        try:
            with open(path, errors="replace") as f:
                kind, until = background_work(f, since, now)
        except (OSError, TypeError):
            pass
    reply, uuid = owner_requests.reply_in(path)
    digest = owner_requests.digest(reply, uuid) or "-"
    count = owner_requests.count(reply) if os.access(path, os.R_OK) else "?"
    return f"{stamp}:{digest} {count} {kind or '-'} {until if until is not None else '-'}"


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: remote_status.py <transcript path> <tmux session> [<stamp>]")
    print(main(*sys.argv[1:]))
