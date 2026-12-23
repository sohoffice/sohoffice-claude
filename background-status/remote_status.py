#!/usr/bin/env python3
"""What a session on another machine shows on its cmux tab once its turn is over, read on that machine (#90, #92):
the requests its last reply leaves for the Owner (owner_requests.py) and the background work it left going
(background_work.py), by the same rules as a local session's tab.

scripts/remote_sessions.py sends this file, after owner_requests.py and background_work.py, to the machine and runs
it there as `python3 - <transcript path> <tmux session> [<stamp>]`, the tmux session being the one agent-deck runs
the session's claude in. It prints the stamp, then the count, the kind of work ("-" for none, "?" when it cannot
tell: the transcript or the claude process is not found) and when to read again because a timed work stops counting
(an epoch, or "-"). The stamp changes with the transcript (its mtime and size) and with the claude process (its
start), so when it is the one given, nothing changed and only the stamp is printed; a timed work's end is the
caller's to watch. Only work started since the claude process did counts: an earlier process's is gone.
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


def started(tmux_session):
    """When the process in the tmux session's pane started (an epoch, to the second), or None when it is not
    found. ps gives the start itself, which does not move between reads, as an elapsed time would by a second."""
    try:
        pid = subprocess.run(["tmux", "display", "-p", "-t", tmux_session, "#{pane_pid}"], capture_output=True,
                             text=True, timeout=10).stdout.strip()
        if not pid.isdigit():
            return None
        out = subprocess.run(["ps", "-o", "lstart=", "-p", pid], capture_output=True, text=True, timeout=10,
                             env={**os.environ, "LC_ALL": "C"})
        return int(time.mktime(time.strptime(" ".join(out.stdout.split()), "%a %b %d %H:%M:%S %Y")))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def main(path, tmux_session, known=None):
    now = time.time()
    since = started(tmux_session)
    stamp = f"{owner_requests.stamp(path)}:{since}"
    if stamp == known:
        return stamp
    kind, until = "?", None
    if since is not None:
        try:
            with open(path, errors="replace") as f:
                kind, until = background_work(f, since, now)
        except (OSError, TypeError):
            pass
    return f"{stamp} {owner_requests.from_transcript(path)} {kind or '-'} {until if until is not None else '-'}"


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: remote_status.py <transcript path> <tmux session> [<stamp>]")
    print(main(*sys.argv[1:]))
