#!/usr/bin/env python3
"""The background work a session's turn left going, read from its transcript (#83, #92).

background-status imports it for a local session; scripts/remote_sessions.py sends it, with remote_status.py, to
another machine and runs it there for a session on that machine. It needs nothing but Python 3.

    "subagent"    a background Agent or Workflow
    "shell"       a background Bash, until it ends; one whose command is a long-lived program, such as a dev
                  server, only for its first 3 minutes, and then counts as none (#112)
    "monitoring"  a Monitor
"""
import json
import re
from datetime import datetime

KINDS = ("subagent", "shell", "monitoring")  # in order of precedence
SHELL_HOLD = 180  # seconds a long-lived background shell counts as work
# A shell's command splits into the commands it runs one after another: at a newline that does not end in "\", ";",
# "&&", "||" and a lone "&" (not "2>&1", "&>" or "|&"). The shell ends when the last of them ends, so only that one,
# the first program of its pipeline, tells a long-lived shell; a last "wait" waits on every command before it, except
# those started before the last "kill", "pkill" or "killall", which may have stopped them ("kill -0" only checks a
# program is still running).
STEPS = re.compile(r"\n|;|&&|\|\||(?<![<>&|])&(?![>&])")
KILL = re.compile(r"kill\b(?!\s+-0\b)|pkill\b|killall\b")
# Words before the program that only start it: variable settings, launchers, a path, "python -m".
PREFIX = re.compile(r"(?:\w+=\S*\s+|(?:exec|nohup|env|time|npx|bunx|uv\s+run|poetry\s+run|bundle\s+exec)\s+"
                    r"|python[\d.]*\s+-m\s+)*(?:\S*/)?")
# Programs that run until stopped: a session that leaves one going is not waiting for it to end.
LONG_LIVED = re.compile(
    r"gh-tickets-watch\b"
    r"|tail(?!.*\s--pid\b)\s+(?:\S+\s+)*?(?:-[a-zA-Z0-9]*[fF]|--follow(?:=\S*)?)(?:\s|$)"
    r"|(?:npm|pnpm|yarn|bun)(?:\s+-\S+(?:\s+[^-\s]\S*)?)*\s+(?:run\s+)?(?:dev|start|serve|watch|preview)(?![\w:-])"
    r"|(?:next|nuxt|astro)\s+dev\b"
    r"|vite(?![\w:.-])(?!\s+(?:build|optimize)\b)"
    r"|(?:uvicorn|gunicorn|hypercorn)\b"
    r"|flask\s+run\b|python[\d.]*\s+(?:\S*/)?manage\.py\s+runserver\b|http\.server\b|rails\s+s(?:erver)?\b"
    r"|docker[ -]compose\b.*\bup\b(?!.*\s(?:-d|--detach|--wait|--abort-on-container-exit|--exit-code-from)\b)")
# A later program of a tail pipeline that ends it: grep that stops at a match, head. A server's own output can stop
# before they end, so they end only the pipeline of a tail.
ENDS_PIPELINE = re.compile(r"(?:grep|egrep|rg)\b.*\s(?:-[a-zA-Z]*[mq]|--max-count\b|--quiet\b)|head\b")


def long_lived(command):
    """Whether a background shell running this command waits on a program that runs until stopped (#112)."""
    steps = [step.strip() for step in STEPS.split((command or "").replace("\\\n", " ")) if step.strip()]
    if len(steps) > 1 and steps[-1] == "wait":
        kills = [i for i, step in enumerate(steps) if KILL.match(step, PREFIX.match(step).end())]
        return any(long_lived_step(step) for step in steps[kills[-1] + 1 if kills else 0:] if step != "wait")
    return bool(steps) and long_lived_step(steps[-1])


def long_lived_step(step):
    program, *rest = (part.strip() for part in step.split("|"))
    start = PREFIX.match(program).end()
    if program.startswith("tail", start) and any(ENDS_PIPELINE.match(part, PREFIX.match(part).end()) for part in rest):
        return False
    return bool(LONG_LIVED.match(program, start))


# Only lines holding one of these can start or end background work.
MARKERS = ("backgroundTaskId", '"Bash"', "async_launched", '"taskId"', "<task-notification>", '"Workflow"', '"Monitor"',
           '"TaskStop"', '"task_id"', "resumedAgentId")
TASK_ID = re.compile(r"<task-id>([^<]+)</task-id>")
STATUS = re.compile(r"<status>([^<]+)</status>")
# A background agent that goes on after its turn ended: background work of its own still runs, or messages came too late
# for that turn. Its notification says "completed" all the same, and only the note tells that it notifies again (#126).
AGENT_GOES_ON = re.compile(r"<note>(?:(?!</note>).)*(?:This agent stopped with background work of its own still running"
                           r"|The agent is being resumed with them and will notify again)", re.S)


def epoch(stamp):
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def notifications(entry):
    """The task notifications an entry delivers: queued, attached or sent to the model as a user message."""
    texts = []
    if entry.get("type") == "queue-operation":
        texts.append(entry.get("content"))
    elif entry.get("type") == "attachment":
        attachment = entry.get("attachment") or {}
        if attachment.get("commandMode") == "task-notification":
            texts.append(attachment.get("prompt"))
    elif entry.get("type") == "user":
        texts.append((entry.get("message") or {}).get("content"))
    return [t for t in texts if isinstance(t, str) and t.startswith("<task-notification>")]


def background_work(lines, since, now):
    """The kind of background work still going, and when to check again (an epoch), from transcript lines.

    Only work started at or after `since`, the process's start, counts: work of an earlier process is gone."""
    def end(task, at):
        # An end with no time ends the task whenever it started.
        ended[task] = max(ended.get(task, at), at) if at is not None else float("inf")

    tools = {}  # tool_use id -> name, for the tools a result's fields do not tell apart, and TaskStop
    commands = {}  # tool_use id -> a Bash command, to tell a long-lived shell
    # task id -> (kind, until, woken): until is when it stops counting, or None; woken is when SendMessage woke the
    # agent again, so that only a later end ends it, or None for a start, which any end ends
    started = {}
    ended = {}  # task id -> when it last ended

    for line in lines:
        if not any(m in line for m in MARKERS):
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("isSidechain"):
            continue
        for text in notifications(entry):
            if AGENT_GOES_ON.search(text.partition("<result>")[0]):  # the result is the agent's own words
                continue
            task = TASK_ID.search(text)
            status = STATUS.search(text)
            # A Monitor event carries no status; its last one says it expired.
            if task and ((status and status.group(1) != "running") or "Monitor expired" in text):
                end(task.group(1), epoch(entry.get("timestamp")))
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        at = epoch(entry.get("timestamp"))
        result = entry.get("toolUseResult")
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") in ("Workflow", "Monitor", "TaskStop"):
                tools[block.get("id")] = block["name"]
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                commands[block.get("id")] = str((block.get("input") or {}).get("command") or "")
            if block.get("type") != "tool_result" or not isinstance(result, dict):
                continue
            tool = tools.get(block.get("tool_use_id"))
            # A task stopped with TaskStop gets no notification; its result names it.
            if tool == "TaskStop" and result.get("task_id"):
                end(result["task_id"], at)
            if at is None or at < since:
                continue
            if tool == "Workflow":
                task = next((result[k] for k in ("taskId", "task_id", "runId", "backgroundTaskId") if result.get(k)),
                            None)
                if task:
                    started[task] = ("subagent", None, None)
            elif tool == "Monitor" and result.get("taskId"):
                timeout = result.get("timeoutMs")
                until = None if result.get("persistent") or not timeout else at + timeout / 1000
                started[result["taskId"]] = ("monitoring", until, None)
            elif result.get("backgroundTaskId"):
                hold = long_lived(commands.get(block.get("tool_use_id")))
                started[result["backgroundTaskId"]] = ("shell", at + SHELL_HOLD if hold else None, None)
            elif result.get("status") == "async_launched" and result.get("agentId"):
                started[result["agentId"]] = ("subagent", None, None)
            elif result.get("resumedAgentId"):  # SendMessage woke a background agent that had finished
                started[result["resumedAgentId"]] = ("subagent", None, at)
    going = {}
    for task, (kind, until, woken) in started.items():
        if (task in ended and (woken is None or ended[task] >= woken)) or (until is not None and until <= now):
            continue
        going.setdefault(kind, []).append(until)
    kind = next((k for k in KINDS if k in going), None)
    # Check again when the first of the timed works that are going stops counting.
    times = [u for us in going.values() for u in us if u is not None]
    return kind, (min(times) if times else None)
