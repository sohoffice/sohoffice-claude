#!/usr/bin/env python3
"""The requests a session's reply leaves for the Owner (#90): the numbered items under its "需要你做的事" or
"需要你處理的事項" (either also with 您) or "Actions required from you" heading, the lettered options under an item not
counted.

background-status imports it for a local session, remote_status.py for a session on another machine (#92), and
fleet-status for a session agent-deck runs (#147), which also shows the first one (#149).
"""
import hashlib
import json
import os
import re

HEADING = re.compile(r"^#{0,6}\s*(?:\*\*)?\s*(?:需要[你您](?:做的事|處理的事項)|Actions required from you)"
                     r"\s*[:：]?\s*(?:\*\*)?\s*[:：]?\s*$", re.IGNORECASE)
ITEM = re.compile(r"^\d+[.)]\s")  # not indented: a request, not an option under one
END = re.compile(r"^(?:#{1,6}\s|(?:-{3,}|\*{3,}|_{3,})\s*$)")
LINK = re.compile(r"\[([^\]]+)\]\([^)\s]*\)")  # shown as its text
TAIL = 4 * 1024 * 1024  # bytes of a transcript read from its end; the last reply is in them
# A user entry that is not the Owner writing: delivered work, another session's message.
NOT_OWNER = ("<task-notification>", "<cross-session-message")


def requests(text):
    """The requests under the last such heading in text, up to the next heading or rule: each one's first line, as
    plain text."""
    if not isinstance(text, str):
        return []
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if HEADING.match(line.strip())]
    if not starts:
        return []
    found = []
    for line in lines[starts[-1] + 1:]:
        if END.match(line):
            break
        if ITEM.match(line):
            found.append(LINK.sub(r"\1", ITEM.sub("", line)).replace("**", "").replace("`", "").strip())
    return found


def count(text):
    """How many requests text leaves."""
    return len(requests(text))


def owner_wrote(entry):
    """Whether a user entry is the Owner's own message, not a tool result or delivered work."""
    if entry.get("isMeta") or entry.get("isCompactSummary"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, str):
        return not content.lstrip().startswith(NOT_OWNER)
    return isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "text" for b in content)


def last_reply(lines):
    """(text, uuid) of the session's last reply, from transcript lines; (None, None) when the Owner has written
    since or there is none."""
    for line in reversed(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain"):
            continue
        if entry.get("type") == "user" and owner_wrote(entry):
            return None, None
        if entry.get("type") == "assistant":
            content = (entry.get("message") or {}).get("content")
            texts = [b.get("text") for b in content or [] if isinstance(b, dict) and b.get("type") == "text"]
            if texts:
                return "\n".join(t for t in texts if isinstance(t, str)), entry.get("uuid")
    return None, None


def reply_in(path):
    """last_reply of the transcript, read from its end; (None, None) when it cannot be read."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return None, None
    return last_reply(lines[1:] if size > TAIL else lines)


def digest(text, uuid):
    """What tells a session's reply from its others, or None for no reply."""
    return hashlib.sha256(f"{uuid} {text}".encode("utf-8", "replace")).hexdigest()[:16] if text else None


def from_transcript(path):
    """The requests the session's last reply leaves."""
    return count(reply_in(path)[0])


def stamp(path):
    """What changes when the transcript does: its mtime and size, or "missing"."""
    try:
        st = os.stat(path)
    except (OSError, TypeError):
        return "missing"
    return f"{st.st_mtime_ns}-{st.st_size}"

