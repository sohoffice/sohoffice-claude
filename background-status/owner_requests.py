#!/usr/bin/env python3
"""The requests a session's reply leaves for the Owner (#90): the numbered items under its "需要你做的事" (or
"需要你處理的事項") or "Actions required from you" heading, the lettered options under an item not counted.

background-status imports it for a local session. scripts/remote_sessions.py sends this file to another machine
and runs it there as `python3 - <transcript path> [<stamp>]`, which prints the transcript's stamp (its mtime and
size) and the count for the session's last reply, 0 when the Owner has written since; when the stamp is the one
given, the transcript is unchanged and only the stamp is printed. It needs nothing but Python 3 there.
It sends this file after its CURRENT_TRANSCRIPT prelude, which runs first and rewrites sys.argv: the transcript
path is then that of the conversation role-context recorded for the session (#93), and the arguments are as above.
"""
import json
import os
import re
import sys

HEADING = re.compile(r"^#{0,6}\s*(?:\*\*)?\s*(?:需要你做的事|需要你處理的事項|Actions required from you)\s*[:：]?\s*(?:\*\*)?\s*[:：]?\s*$",
                     re.IGNORECASE)
ITEM = re.compile(r"^\d+[.)]\s")  # not indented: a request, not an option under one
END = re.compile(r"^(?:#{1,6}\s|(?:-{3,}|\*{3,}|_{3,})\s*$)")
TAIL = 4 * 1024 * 1024  # bytes of a transcript read from its end; the last reply is in them
# A user entry that is not the Owner writing: delivered work, another session's message.
NOT_OWNER = ("<task-notification>", "<cross-session-message")


def count(text):
    """The requests under the last such heading in text, up to the next heading or rule."""
    if not isinstance(text, str):
        return 0
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if HEADING.match(line.strip())]
    if not starts:
        return 0
    n = 0
    for line in lines[starts[-1] + 1:]:
        if END.match(line):
            break
        n += bool(ITEM.match(line))
    return n


def owner_wrote(entry):
    """Whether a user entry is the Owner's own message, not a tool result or delivered work."""
    if entry.get("isMeta") or entry.get("isCompactSummary"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return not content.lstrip().startswith(NOT_OWNER)
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)


def last_reply(lines):
    """The text of the session's last reply, from transcript lines, or None when the Owner has written since or
    there is none."""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain"):
            continue
        if entry.get("type") == "user" and owner_wrote(entry):
            return None
        if entry.get("type") == "assistant":
            content = (entry.get("message") or {}).get("content")
            texts = [b.get("text") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
            if texts:
                return "\n".join(t for t in texts if isinstance(t, str))
    return None


def from_transcript(path):
    """The requests the session's last reply leaves, read from the end of its transcript."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return 0
    return count(last_reply(lines[1:] if size > TAIL else lines))


def stamp(path):
    """What changes when the transcript does: its mtime and size, or "missing"."""
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return "missing"
    return f"{st.st_mtime_ns}-{st.st_size}"


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: owner_requests.py <transcript path> [<stamp>]")
    now = stamp(sys.argv[1])
    print(now if sys.argv[2:] == [now] else f"{now} {from_transcript(sys.argv[1])}")
