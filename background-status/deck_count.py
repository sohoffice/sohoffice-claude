"""The number of requests a session leaves for the Owner, shown in front of its name in agent-deck's list, such as
"(3) orchestrator" (#159). In front, because the list is narrow and cuts the end off.

A session of this machine's agent-deck gets it from the fleet-status hook, a mirror of one on another machine from
scripts/remote_sessions.py. Whatever looks a session up by its name leaves the number out with plain(): a name that
itself starts with "(<n>) " is taken as one with a number.

It also keeps which reply's requests the Owner cleared from cmux's sidebar (#124), so both show the same.
"""
import contextlib
import fcntl
import json
import os
import re
import subprocess

COUNT = re.compile(r"^\(\d+\) (?=\S)")


def plain(title):
    """A session's name without the number."""
    return COUNT.sub("", title) if isinstance(title, str) else title


def number(title):
    """The number in front of a session's name, 0 for none."""
    found = COUNT.match(title) if isinstance(title, str) else None
    return int(found[0][1:-2]) if found else 0


def agent_deck(*args):
    return json.loads(subprocess.run(["agent-deck", "session", *args, "--json"], check=True, capture_output=True,
                                     text=True, stdin=subprocess.DEVNULL, timeout=10).stdout)


def show_count(session_id, count):
    """Put the number in front of the session's name, or take it off for 0; the rest of the name, which may have been
    changed since, stays."""
    title = agent_deck("show", session_id)["title"]
    want = (f"({count}) " if count else "") + plain(title)
    if want != title:
        agent_deck("set", session_id, "title", want)


@contextlib.contextmanager
def alone(session_id):
    """Hold the session's lock, which fleet-status takes for each hook too, waiting for whoever has it to let it go."""
    folder = os.path.expanduser("~/.local/state/sohoffice-claude/fleet-status")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"{os.path.basename(session_id)}.lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def cleared_path(session_id):
    return os.path.join(os.path.expanduser("~/.local/state/sohoffice-claude/cleared-requests"),
                        os.path.basename(session_id))


def cleared(session_id):
    """The digest (owner_requests.digest) of the reply whose requests the Owner cleared last, or None."""
    try:
        with open(cleared_path(session_id)) as f:
            return f.read().strip() or None
    except OSError:
        return None


def clear(session_id, reply):
    """Record that the Owner cleared the requests of the reply with this digest."""
    path = cleared_path(session_id)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(reply + "\n")
    os.replace(tmp, path)
