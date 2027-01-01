"""What run-deck-up and run-cmux-up share: a project's .claude/sessions.json, its role prompts, and the
Claude conversations a role can resume."""
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, unquote

sys.path.append(str(Path(__file__).resolve().parent.parent / "background-status"))
from deck_count import plain  # noqa: E402
from owner_requests import TAIL  # noqa: E402

STAND_UP = ("Stand up: load your role's instructions as your system prompt says, confirm your role in one or two "
            "lines, then wait for instructions. Do not start any work yet.")


def read_manifest(folder: Path):
    return parse_manifest((folder / ".claude" / "sessions.json").read_text(), folder.name)


def parse_manifest(text, folder_name):
    """The project and its sessions from a sessions.json's text; the project defaults to the folder's name."""
    data = json.loads(text)
    project = data.get("project") or folder_name
    sessions = []
    for s in data.get("sessions") or []:
        skills = [k for k in (s.get("skills") or ([s["skill"]] if s.get("skill") else [])) if k]
        # A session with no role cannot be named: skip it, as the extension does.
        if s.get("role"):
            sessions.append({**s, "skills": skills})
    return project, sessions


def launcher(folder: Path):
    """The manifest's "launcher": "agent-deck" when this project's sessions here run in agent-deck, else None."""
    value = json.loads((folder / ".claude" / "sessions.json").read_text()).get("launcher")
    if value not in (None, "agent-deck"):
        raise ValueError(f'"launcher" is {value!r}; the only value is "agent-deck"')
    return value


def this_machine():
    """This machine's label, which a session's "machine" field names: $SOHOFFICE_MACHINE, else the first line of
    ${XDG_CONFIG_HOME:-~/.config}/sohoffice-claude/machine, else None (a machine with no label)."""
    label = os.environ.get("SOHOFFICE_MACHINE", "").strip()
    if not label:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        try:
            label = (config / "sohoffice-claude" / "machine").read_text().strip().splitlines()[0].strip()
        except (OSError, IndexError):
            label = ""
    return label or None


def by_machine(specs, machine):
    """The sessions to run on this machine, and {role: machine} for those that run on another. A session with no
    "machine" field runs on a machine with no label; one with the field runs only on the machine of that label."""
    here, elsewhere = [], {}
    for spec in specs:
        if (spec.get("machine") or None) == machine:
            here.append(spec)
        else:
            elsewhere[spec["role"]] = spec.get("machine") or "a machine with no label"
    return here, elsewhere


def alive(session):
    """Whether the session's tmux session exists. Its status cannot tell: a session added but never started is
    "idle" too."""
    name = session.get("tmux_session")
    if not name:
        return False
    # Ask the same tmux server, with the same client, that agent-deck runs the session on.
    socket = ["-L", session["tmux_socket_name"]] if session.get("tmux_socket_name") else []
    tmux = session.get("tmux_binary") or "tmux"
    return subprocess.run([tmux, *socket, "has-session", "-t", f"={name}"], capture_output=True).returncode == 0


def role_prompt(project, spec):
    """The role's system prompt: its first skill defines the role; without skills, the project's CLAUDE.md does."""
    description = f", {spec['description']}" if spec.get("description") else ""
    you_are = f"You are the {spec['role']} of the {project} project{description}. "
    if not spec["skills"]:
        return you_are + "Follow the project CLAUDE.md, which defines your role.\n"
    first, *rest = spec["skills"]
    return (you_are +
            "At session start, and whenever their content is no longer in your context (for example after a "
            f"compaction), follow the project CLAUDE.md and invoke the {first} skill, which defines your role"
            + "".join(f", and the {s} skill" for s in rest) + ".\n")


# What the role-context hook adds to the title of a conversation its session left (#190); the same as its LEFT.
LEFT = re.compile(r"（\d\d-\d\d \d\d:\d\d 前）$")
TITLE = re.compile(rb'"type":"custom-title".*?"customTitle":"((?:[^"\\]|\\.)*)"')


def projects_dir(folder: Path):
    """The folder Claude keeps the project folder's transcripts in."""
    return Path.home() / ".claude" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(folder))


def transcripts(folder: Path):
    """The folder's Claude transcripts, newest first."""
    return sorted(projects_dir(folder).glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)


def title_of(transcript: Path):
    """The latest title (--name or /rename) the transcript was given, if any, without the time the role-context hook
    adds when the session leaves the conversation."""
    try:
        titles = TITLE.findall(transcript.read_bytes())
    except OSError:
        return None  # Unreadable transcript.
    return LEFT.sub("", json.loads(b'"' + titles[-1] + b'"')) if titles else None


def latest_conversation(folder: Path, names):
    """The newest Claude conversation in the folder whose latest title is one of the names. A claude that
    agent-deck restarted while its session's name carried a number of requests has it in its title too."""
    for f in transcripts(folder):
        if plain(title_of(f)) in names:
            return f.stem
    return None


def record_file(transcripts_dir: Path, name):
    """Where the role-context hook records the conversation a session named `name` is on, for the project whose
    transcripts are in `transcripts_dir`. role-context has the same function: keep the two the same."""
    return (Path.home() / ".local" / "state" / "sohoffice-claude" / "conversations" / transcripts_dir.name
            / quote(name, safe=" ").replace(".", "%2E"))


def recorded_conversation(folder: Path, names, resumable=True):
    """The conversation the role-context hook recorded last for a session in the folder named one of the names, at
    its start, /clear, /resume or compact; None if none is recorded or its transcript is gone. Unlike the newest
    transcript, it is not misled when a session resumes an old conversation by mistake and writes to it (#77). A name
    recorded with a number of requests in front, as above, counts as the name. With `resumable` False, for a session
    that is running, a conversation with no transcript counts too: after a /clear it has none until the first message."""
    found = []
    for record in record_file(projects_dir(folder), "x").parent.glob("*"):
        if plain(unquote(record.name)) not in names:
            continue
        try:
            conversation, at = record.read_text().strip(), record.stat().st_mtime
        except (OSError, ValueError):
            continue
        if re.fullmatch(r"[0-9a-f-]{36}", conversation) and (
                not resumable or (projects_dir(folder) / f"{conversation}.jsonl").is_file()):
            found.append((at, conversation))
    return max(found)[1] if found else None


SUMMARY = re.compile(r"^[#*\s]*(?:executive summary|執行摘要)[*\s:：]*$", re.IGNORECASE | re.MULTILINE)
PHASE = re.compile(r"^▸\s+(.+)$", re.MULTILINE)
PROGRESS_MAX = 120


def progress(text):
    """One line that tells what a reply is about: the first sentence of its executive summary, else its last phase
    line, else its first line."""
    summary, phases = SUMMARY.search(text), PHASE.findall(text)
    line = text[summary.end():].strip() if summary else phases[-1] if phases else text.strip()
    line = re.sub(r"\*\*|`", "", line.split("\n")[0]).strip()
    line = re.match(r".+?(?:。|[.!?](?=\s|$))|.*", line)[0]
    return line if len(line) <= PROGRESS_MAX else line[:PROGRESS_MAX - 1].rstrip() + "…"


def last_active(folder: Path, conversation):
    """"last active <MM-DD HH:MM>: <progress>" for the conversation, from the last reply in its transcript, so the
    Owner can tell whether it is the one they expect; None when it has no reply."""
    try:
        with open(projects_dir(folder) / f"{conversation}.jsonl", "rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - TAIL))
            lines = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return None
    for line in reversed(lines):
        try:
            entry = json.loads(line)
            if entry.get("type") != "assistant" or entry.get("isSidechain"):
                continue
            text = "\n".join(b["text"] for b in entry["message"]["content"] if b.get("type") == "text").strip()
            if text:
                at = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).astimezone()
                return f"last active {at:%m-%d %H:%M}: {progress(text)}"
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # The tail's first line may be cut.
    return None
