"""What run-deck-up and run-cmux-up share: a project's .claude/sessions.json, its role prompts, and the
Claude conversations a role can resume."""
import json
import os
import re
from pathlib import Path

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
        # A session with no role or no skill cannot be named or told its role: skip it, as the extension does.
        if s.get("role") and skills:
            sessions.append({**s, "skills": skills})
    return project, sessions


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


def role_prompt(project, spec):
    first, *rest = spec["skills"]
    description = f", {spec['description']}" if spec.get("description") else ""
    return (f"You are the {spec['role']} of the {project} project{description}. "
            "At session start, and whenever their content is no longer in your context (for example after a "
            f"compaction), follow the project CLAUDE.md and invoke the {first} skill, which defines your role"
            + "".join(f", and the {s} skill" for s in rest) + ".\n")


TITLE = re.compile(rb'"type":"custom-title".*?"customTitle":"((?:[^"\\]|\\.)*)"')


def transcripts(folder: Path):
    """The folder's Claude transcripts, newest first."""
    path = Path.home() / ".claude" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(folder))
    return sorted(path.glob("*.jsonl"), key=lambda f: f.stat().st_mtime, reverse=True)


def title_of(transcript: Path):
    """The latest title (--name or /rename) the transcript was given, if any."""
    try:
        titles = TITLE.findall(transcript.read_bytes())
    except OSError:
        return None  # Unreadable transcript.
    return json.loads(b'"' + titles[-1] + b'"') if titles else None


def latest_conversation(folder: Path, names):
    """The newest Claude conversation in the folder whose latest title is one of the names."""
    for f in transcripts(folder):
        if title_of(f) in names:
            return f.stem
    return None
