#!/usr/bin/env python3
"""Tests for background-status.

Run: python3 -B background-status/test-background-status.py

They run the hook against a fake `cmux` on PATH and a throwaway HOME holding cmux's record of the sessions; the
real cmux is never called.
"""

import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "background-status"
SURFACE = "11111111-2222-3333-4444-555555555555"
WORKSPACE = "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE"
SESSION = "9976af41-0000-0000-0000-000000000000"

loader = importlib.machinery.SourceFileLoader("background_status", str(HOOK))
bs = importlib.util.module_from_spec(importlib.util.spec_from_loader("background_status", loader))
loader.exec_module(bs)
import owner_requests  # noqa: E402  (beside the hook, which put its folder on sys.path)
import background_work  # noqa: E402

# The fake cmux: answers `tree` with one tab whose title it keeps in a state file, applies rename and clear-name to
# it, and logs every call.
FAKE_CMUX = r'''#!/usr/bin/env python3
import json, os, sys
state_path = os.environ["FAKE_CMUX_STATE"]
state = json.load(open(state_path))
args = sys.argv[1:]
with open(os.environ["FAKE_CMUX_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
if "tree" in args:
    surface = {"id": state["surface"], "ref": "surface:1", "title": state["title"], "type": "terminal"}
    ws = {"id": state["workspace"], "ref": "workspace:1", "panes": [{"surfaces": [surface]}]}
    print(json.dumps({"windows": [{"workspaces": [ws]}]}))
elif args[:1] == ["tab-action"]:
    action = args[args.index("--action") + 1]
    if action == "rename":
        state["title"] = args[args.index("--title") + 1]
    elif action == "clear-name":
        state["title"] = state["osc"]
    json.dump(state, open(state_path, "w"))
'''


def stamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# The notes of an agent's notifications, as Claude Code 2.1.358 writes them.
ENDED_NOTE = ("A task-notification fires each time this agent stops with no live background children of its own. The user "
              "can send it another message and resume it, so the same task-id may notify more than once.")
WAITS_NOTE = ("This agent stopped with background work of its own still running. It may resume on its own when that work "
              "completes or reports, and the same task-id notifies again if it does; the result below may be interim.")
RESUMED_NOTE = (ENDED_NOTE + " One or more messages sent to this agent arrived after this run's last step, too late for "
                "the result below. The agent is being resumed with them and will notify again. Wait for that notification "
                "before resending.")


class Transcript:
    """Transcript lines as Claude Code writes them, for the entries the hook reads."""

    def __init__(self):
        self.lines = []
        self.n = 0

    def add(self, entry):
        self.lines.append(json.dumps(entry))

    def tool(self, at, name, result, text="started", tool_input=None):
        self.n += 1
        tid = f"toolu_{self.n}"
        self.add({"type": "assistant", "timestamp": stamp(at - 0.5), "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": tid, "name": name, "input": tool_input or {}}]}})
        self.add({"type": "user", "timestamp": stamp(at), "toolUseResult": result, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": text}]}})

    def shell(self, at, task, command="just test"):
        self.tool(at, "Bash", {"stdout": "", "backgroundTaskId": task}, f"Command running in background with ID: {task}",
                  {"command": command, "run_in_background": True} if command is not None else None)

    def agent(self, at, task):
        self.tool(at, "Agent", {"agentId": task, "isAsync": True, "status": "async_launched"})

    def resumed(self, at, task):
        self.tool(at, "SendMessage", {"success": True, "message": f"Resuming agent {task}", "resumedAgentId": task})

    def monitor(self, at, task, timeout_ms=300000, persistent=False):
        self.tool(at, "Monitor", {"taskId": task, "timeoutMs": timeout_ms, "persistent": persistent},
                  f"Monitor started (task {task}, expires in 5m unless the source ends first)")

    def workflow(self, at, task):
        self.tool(at, "Workflow", {"taskId": task})

    def ended(self, at, task, status="completed", how="user", summary='Agent "x" finished', note=ENDED_NOTE,
              result="Done."):
        text = (f"<task-notification>\n<task-id>{task}</task-id>\n<status>{status}</status>\n"
                f"<summary>{summary}</summary>\n<note>{note}</note>\n<result>{result}</result>\n</task-notification>")
        self.notify(at, text, how)

    def stopped(self, at, task, kind="local_agent"):
        self.tool(at, "TaskStop", {"message": f"Successfully stopped task: {task}", "task_id": task, "task_type": kind})

    def monitor_event(self, at, task, event):
        text = (f"<task-notification>\n<task-id>{task}</task-id>\n<summary>Monitor event: x</summary>\n"
                f"<event>{event}</event>\n</task-notification>")
        self.notify(at, text, "queue")

    def notify(self, at, text, how):
        if how == "queue":
            self.add({"type": "queue-operation", "operation": "enqueue", "timestamp": stamp(at), "content": text})
        elif how == "attachment":
            self.add({"type": "attachment", "timestamp": stamp(at),
                      "attachment": {"type": "queued_command", "commandMode": "task-notification", "prompt": text}})
        else:
            self.add({"type": "user", "timestamp": stamp(at), "message": {"role": "user", "content": text}})


class WorkTest(unittest.TestCase):
    """background_work: which work is still going."""

    def setUp(self):
        self.now = round(time.time(), 3)  # transcript times are in milliseconds
        self.start = self.now - 3600
        self.t = Transcript()

    def work(self):
        return bs.background_work(self.t.lines, self.start, self.now)

    def test_nothing(self):
        self.assertEqual(self.work(), (None, None))

    def test_background_shell_counts_until_it_ends(self):
        self.t.shell(self.now - 1800, "b1", "~/.claude/skills/pr-review/run-review.sh p.md out.md")
        self.assertEqual(self.work(), ("shell", None))

    def test_shell_whose_command_is_unknown_counts_until_it_ends(self):
        self.t.shell(self.now - 1800, "b1", command=None)
        self.assertEqual(self.work(), ("shell", None))

    def test_long_lived_shell_counts_for_three_minutes(self):
        self.t.shell(self.now - 60, "b1", "npm run dev")
        self.assertEqual(self.work(), ("shell", self.now - 60 + 180))

    def test_old_long_lived_shell_no_longer_counts(self):
        self.t.shell(self.now - 200, "b1", "gh-tickets-watch -- --project o/1")
        self.assertEqual(self.work(), (None, None))

    def test_long_lived_commands(self):
        for command in ("gh-tickets-watch -- --project o/1", "~/.local/bin/gh-tickets-watch -- --project o/1",
                        "tail -f app.log", "tail -n 50 -F app.log", "tail -100f app.log", "tail --follow app.log",
                        "npm run dev", "pnpm dev", "yarn start", "pnpm --filter web dev", "npm --prefix web run dev",
                        "cd web && npm run dev", "PORT=3001 npm run dev 2>&1 | tee dev.log", "next dev", "npx vite",
                        "vite --port 3000", "uvicorn app:app", "python -m uvicorn app:app",
                        "python3 -m http.server 8000", "flask run", "python manage.py runserver",
                        "bin/rails server", "docker compose up", "docker-compose up web", "npm run dev &",
                        "gh-tickets-watch -- --project o/1 --label harness \\\n  -- --project o/1 --type Bug",
                        "uvicorn app:app \\\n  --port 8000", "npx vite > vite.log 2>&1", "vite dev 2>&1 | tee vite.log",
                        "npm run api & npm run dev & wait", "tail -f app.log | grep error",
                        "npm run dev 2>&1 | head -50", "npm run dev | grep -q ready",
                        "npm run dev &\nsleep 5; curl -s localhost:3000\nwait", "pkill -f vite; npm run dev & wait",
                        "npm run dev &\nsleep 5\nkill -0 $! && echo up\nwait"):
            self.assertTrue(background_work.long_lived(command), command)
        for command in ("~/.claude/skills/pr-review/run-review.sh p.md out.md", "gh pr checks 74 --watch", "npm test",
                        "npm run build", "npm run dev:build", "npm run start:ci", "vite build", "docker compose up -d",
                        "tail -3 x", "tail -n 20 a | grep -f b", "just test > log 2>&1\ntail -3 log\nrm -f log",
                        "npm run dev & npx playwright test", "python3 gh-tickets/test-gh-tickets-watch.py",
                        "uv pip install uvicorn && pytest", "claude -p 'review the uvicorn app'",
                        "tail --pid=123 -f build.log", "tail -f app.log | grep -m1 ready", "tail -f a.log | grep -q ready",
                        "tail -f a.log | head -5", "docker compose up --abort-on-container-exit",
                        "docker compose up --exit-code-from tests", "docker compose up --wait", "npx vite build",
                        "while kill -0 1; do sleep 5; done", "pytest", "wait", "npm test & npm run lint & wait",
                        "npm run dev &\nnpx playwright test\nkill %1\nwait", "", None):
            self.assertFalse(background_work.long_lived(command), command)

    def test_shell_that_ended_does_not_count(self):
        for how in ("user", "queue", "attachment"):
            self.t = Transcript()
            self.t.shell(self.now - 60, "b1")
            self.t.ended(self.now - 30, "b1", how=how)
            self.assertEqual(self.work(), (None, None), how)

    def test_task_stopped_with_task_stop_does_not_count(self):
        self.t.agent(self.now - 60, "a1")
        self.t.monitor(self.now - 60, "m1", persistent=True)
        self.t.shell(self.now - 60, "b1")
        self.t.stopped(self.now - 30, "a1")
        self.t.stopped(self.now - 30, "b1", kind="local_bash")
        self.assertEqual(self.work(), ("monitoring", None))
        self.t.stopped(self.now - 20, "m1", kind="monitor")
        self.assertEqual(self.work(), (None, None))

    def test_running_status_is_not_an_end(self):
        self.t.agent(self.now - 60, "a1")
        self.t.ended(self.now - 30, "a1", status="running")
        self.assertEqual(self.work(), ("subagent", None))

    def test_agent_that_goes_on_after_its_turn_has_not_ended(self):
        cases = [('Agent "x" is waiting on its own background work', WAITS_NOTE),
                 ('Agent "x" stopped at its 200-turn limit (partial result)', WAITS_NOTE),
                 ('Agent "x" finished', RESUMED_NOTE)]
        for summary, note in cases:
            for how in ("user", "queue", "attachment"):
                with self.subTest(summary=summary, how=how):
                    self.t = Transcript()
                    self.t.agent(self.now - 60, "a1")
                    self.t.ended(self.now - 30, "a1", how=how, summary=summary, note=note)
                    self.assertEqual(self.work(), ("subagent", None))
                    # The result of an agent that did end may hold the same words.
                    self.t.ended(self.now - 10, "a1", how=how, result=f"<note>{note}</note>")
                    self.assertEqual(self.work(), (None, None))

    def test_agent_waiting_on_its_own_background_work_can_be_stopped(self):
        self.t.agent(self.now - 60, "a1")
        self.t.ended(self.now - 30, "a1", note=WAITS_NOTE)
        self.t.stopped(self.now - 10, "a1")
        self.assertEqual(self.work(), (None, None))

    def test_failed_and_killed_are_ends(self):
        for status in ("failed", "killed"):
            self.t = Transcript()
            self.t.agent(self.now - 60, "a1")
            self.t.ended(self.now - 30, "a1", status=status)
            self.assertEqual(self.work(), (None, None), status)

    def test_background_agent_has_no_time_limit(self):
        self.t.agent(self.now - 3000, "a1")
        self.assertEqual(self.work(), ("subagent", None))

    def test_agent_resumed_after_it_ended_counts_until_it_ends_again(self):
        self.t.agent(self.now - 600, "a1")
        self.t.ended(self.now - 400, "a1")
        self.t.resumed(self.now - 300, "a1")
        self.assertEqual(self.work(), ("subagent", None))
        self.t.ended(self.now - 100, "a1")
        self.assertEqual(self.work(), (None, None))

    def test_end_written_after_a_resume_but_dated_before_it_does_not_end_it(self):
        self.t.agent(self.now - 600, "a1")
        self.t.ended(self.now - 400, "a1", how="queue")
        self.t.resumed(self.now - 300, "a1")
        self.t.ended(self.now - 400, "a1", how="attachment")
        self.assertEqual(self.work(), ("subagent", None))

    def test_end_dated_just_before_the_start_still_ends_work_that_was_not_resumed(self):
        self.t.agent(self.now - 60, "a1")
        self.t.shell(self.now - 60, "b1")
        self.t.ended(self.now - 61, "a1", how="queue")
        self.t.ended(self.now - 61, "b1", how="queue")
        self.assertEqual(self.work(), (None, None))

    def test_agent_resumed_before_the_process_started_does_not_count(self):
        self.t.agent(self.start - 600, "a1")
        self.t.ended(self.start - 400, "a1")
        self.t.resumed(self.start - 300, "a1")
        self.assertEqual(self.work(), (None, None))

    def test_workflow_is_a_subagent(self):
        self.t.workflow(self.now - 60, "w1")
        self.assertEqual(self.work(), ("subagent", None))

    def test_monitor_counts_until_it_expires(self):
        self.t.monitor(self.now - 60, "m1", timeout_ms=300000)
        self.assertEqual(self.work(), ("monitoring", self.now - 60 + 300))
        self.t = Transcript()
        self.t.monitor(self.now - 400, "m1", timeout_ms=300000)
        self.assertEqual(self.work(), (None, None))

    def test_persistent_monitor_has_no_time_limit(self):
        self.t.monitor(self.now - 400, "m1", timeout_ms=300000, persistent=True)
        self.assertEqual(self.work(), ("monitoring", None))

    def test_monitor_event_is_not_an_end_but_expiry_is(self):
        self.t.monitor(self.now - 60, "m1", persistent=True)
        self.t.monitor_event(self.now - 50, "m1", "line 1")
        self.assertEqual(self.work(), ("monitoring", None))
        self.t.monitor_event(self.now - 40, "m1", "Monitor expired after 10m with no events delivered")
        self.assertEqual(self.work(), (None, None))

    def test_work_from_before_the_process_started_does_not_count(self):
        self.t.agent(self.start - 10, "a1")
        self.assertEqual(self.work(), (None, None))

    def test_subagent_comes_before_shell_before_monitoring(self):
        self.t.monitor(self.now - 60, "m1", persistent=True)
        self.assertEqual(self.work()[0], "monitoring")
        self.t.shell(self.now - 60, "b1")
        self.assertEqual(self.work()[0], "shell")
        self.t.agent(self.now - 60, "a1")
        self.assertEqual(self.work()[0], "subagent")

    def test_next_check_is_the_first_timed_work_to_stop_counting(self):
        self.t.shell(self.now - 100, "b1", "npm run dev")
        self.t.shell(self.now - 20, "b2", "npm run dev")
        self.t.monitor(self.now - 60, "m1", timeout_ms=150000)
        self.assertEqual(self.work(), ("shell", self.now - 100 + 180))
        self.t.monitor(self.now - 60, "m2", timeout_ms=120000)  # a lower kind still going is checked at its end too
        self.assertEqual(self.work(), ("shell", self.now - 60 + 120))

    def test_sidechain_and_bad_lines_are_ignored(self):
        self.t.agent(self.now - 60, "a1")
        entry = json.loads(self.t.lines[-1])
        self.t.lines = [self.t.lines[0], json.dumps({**entry, "isSidechain": True}), "not json backgroundTaskId", "[1]"]
        self.assertEqual(self.work(), (None, None))


REPLY = """Done.

---

**Summary:** it works.

---

### 需要你做的事

1. **Choose a colour:**
   a. amber (recommended)
   b. red
2. **Approve the design:**
   a. yes
   b. no
"""


class OwnerRequestsTest(unittest.TestCase):
    """owner_requests: the requests under the reply's heading, and the last reply in a transcript."""

    def test_counts_requests_not_options(self):
        self.assertEqual(owner_requests.count(REPLY), 2)

    def test_english_heading_and_bold_heading(self):
        self.assertEqual(owner_requests.count("## Actions required from you\n\n1. **Merge**\n"), 1)
        self.assertEqual(owner_requests.count("**需要你做的事：**\n1. a\n2. b\n3. c\n"), 3)
        self.assertEqual(owner_requests.count("### 需要你處理的事項\n1. a\n"), 1)
        self.assertEqual(owner_requests.count("### 需要您做的事\n1. a\n"), 1)
        self.assertEqual(owner_requests.count("**需要您處理的事項**\n\n1. a\n2. b\n"), 2)

    def test_no_heading_or_no_items_is_zero(self):
        self.assertEqual(owner_requests.count("1. one\n2. two\n"), 0)
        self.assertEqual(owner_requests.count("### 需要你做的事\n\nNothing.\n"), 0)
        self.assertEqual(owner_requests.count(None), 0)

    def test_stops_at_the_next_heading_or_rule(self):
        self.assertEqual(owner_requests.count("### 需要你做的事\n1. a\n---\n2. b\n"), 1)
        self.assertEqual(owner_requests.count("### 需要你做的事\n1. a\n## Notes\n2. b\n"), 1)

    def test_a_request_is_its_first_line_as_plain_text(self):
        text = "### 需要你做的事\n\n1. **核准 `#1`**：見 [PR](https://example.com/1)\n   a. one\n2. b\n"
        self.assertEqual(owner_requests.requests(text), ["核准 #1：見 PR", "b"])
        self.assertEqual(owner_requests.requests(None), [])

    def test_last_heading_counts(self):
        self.assertEqual(owner_requests.count("### 需要你做的事\n1. a\n2. b\n\n### 需要你做的事\n1. c\n"), 1)

    def transcript(self, *entries):
        return [json.dumps(e) for e in entries]

    def reply(self, text):
        return {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}

    def test_last_reply_until_the_owner_writes(self):
        reply = self.reply(REPLY)
        tool = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t", "content": "x"}]}}
        task = {"type": "user", "message": {"content": "<task-notification>\n<task-id>b1</task-id>"}}
        meta = {"type": "user", "isMeta": True, "message": {"content": "reminder"}}
        side = {"type": "user", "isSidechain": True, "message": {"content": "brief"}}
        self.assertEqual(owner_requests.last_reply(self.transcript(reply, tool, task, meta, side))[0], REPLY)
        owner = {"type": "user", "message": {"content": "1. a 2. a"}}
        self.assertIsNone(owner_requests.last_reply(self.transcript(reply, owner))[0])
        image = {"type": "user", "message": {"content": [{"type": "image"}, {"type": "text", "text": "[Image #1]"}]}}
        self.assertIsNone(owner_requests.last_reply(self.transcript(reply, image))[0])


class HookTest(unittest.TestCase):
    """The hook as Claude Code runs it, against a fake cmux."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        root = Path(self.dir.name)
        self.home = root / "home"
        (self.home / ".cmuxterm").mkdir(parents=True)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        (bin_dir / "cmux").write_text(FAKE_CMUX.replace("/usr/bin/env python3", sys.executable, 1))
        (bin_dir / "cmux").chmod(0o755)
        self.state = root / "state.json"
        self.log = root / "cmux.log"
        self.set_title("sohoffice-claude harness")
        self.transcript = root / "t.jsonl"
        self.t = Transcript()
        self.start = time.time() - 3600
        self.record(SESSION)
        self.environ = {"HOME": str(self.home), "PATH": f"{bin_dir}:/usr/bin:/bin", "CMUX_SURFACE_ID": SURFACE,
                        "CMUX_WORKSPACE_ID": WORKSPACE, "FAKE_CMUX_STATE": str(self.state),
                        "FAKE_CMUX_LOG": str(self.log)}

    def tearDown(self):
        self.dir.cleanup()

    def set_title(self, title, osc="sohoffice-claude harness"):
        self.state.write_text(json.dumps({"surface": SURFACE, "workspace": WORKSPACE, "title": title, "osc": osc}))

    def title(self):
        return json.loads(self.state.read_text())["title"]

    def calls(self):
        return [json.loads(l) for l in self.log.read_text().splitlines()] if self.log.exists() else []

    def actions(self):
        return [c[c.index("--action") + 1] for c in self.calls() if c[:1] == ["tab-action"]]

    def record(self, active, pid=None):
        hooks = {"activeSessionsBySurface": {SURFACE: {"sessionId": active}},
                 "sessions": {SESSION: {"sessionId": SESSION, "surfaceId": SURFACE, "pid": pid or os.getpid(),
                                        "pidStartSeconds": int(self.start), "pidStartMicroseconds": 0}}}
        (self.home / ".cmuxterm" / "claude-hook-sessions.json").write_text(json.dumps(hooks))

    def run_hook(self, event="Stop", env=None, **extra):
        self.transcript.write_text("\n".join(self.t.lines) + "\n")
        payload = {"session_id": SESSION, "transcript_path": str(self.transcript), "hook_event_name": event, **extra}
        r = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True,
                           env={**self.environ, **(env or {})}, check=False)
        self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
        return r

    def wait_for(self, condition, seconds):
        deadline = time.time() + seconds
        while time.time() < deadline:
            if condition():
                return True
            time.sleep(0.2)
        return False

    def test_subagent_is_put_on_the_title(self):
        self.t.agent(time.time() - 10, "a1")
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness · subagent")
        rename = next(c for c in self.calls() if "rename" in c)
        self.assertEqual(rename[rename.index("--tab") + 1], SURFACE)
        self.assertEqual(rename[rename.index("--workspace") + 1], WORKSPACE)

    def test_same_state_does_not_rename_again(self):
        self.t.agent(time.time() - 10, "a1")
        self.run_hook()
        self.run_hook()
        self.assertEqual(self.actions(), ["rename"])

    def test_state_change_replaces_the_suffix(self):
        self.set_title("sohoffice-claude harness · subagent")
        self.t.monitor(time.time() - 10, "m1", persistent=True)
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness · monitoring")

    def test_work_ended_clears_the_title(self):
        self.set_title("sohoffice-claude harness · subagent")
        self.t.agent(time.time() - 10, "a1")
        self.t.ended(time.time() - 5, "a1")
        self.run_hook()
        self.assertEqual(self.actions(), ["clear-name"])
        self.assertEqual(self.title(), "sohoffice-claude harness")

    def test_no_work_and_no_suffix_changes_nothing(self):
        self.set_title("my own name")
        self.run_hook()
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.title(), "my own name")

    def test_long_lived_shell_title_is_cleared_when_its_three_minutes_end(self):
        self.t.shell(time.time() - 178, "b1", "npm run dev")
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness · shell")
        self.assertTrue(self.wait_for(lambda: self.title() == "sohoffice-claude harness", 10), self.calls())

    def test_session_start_checks_again_shortly_after(self):
        self.set_title("sohoffice-claude harness · shell")  # left by an earlier process
        self.run_hook("SessionStart", source="resume")
        self.assertEqual(self.actions(), [])
        self.assertTrue(self.wait_for(lambda: self.title() == "sohoffice-claude harness", 10), self.calls())

    def test_owner_requests_are_put_on_the_title(self):
        self.run_hook(last_assistant_message=REPLY)
        self.assertEqual(self.title(), "sohoffice-claude harness · owner 2")

    def test_owner_requests_come_after_the_background_work(self):
        self.t.agent(time.time() - 10, "a1")  # no time limit, so no check is left running after the test
        self.run_hook(last_assistant_message=REPLY)
        self.assertEqual(self.title(), "sohoffice-claude harness · subagent · owner 2")

    def test_a_reply_with_no_requests_takes_the_count_off(self):
        self.set_title("sohoffice-claude harness · owner 2")
        self.run_hook(last_assistant_message="Done.")
        self.assertEqual(self.title(), "sohoffice-claude harness")
        self.assertEqual(self.actions(), ["clear-name"])

    def test_without_the_reply_in_its_input_it_reads_the_transcript(self):
        self.t.add({"type": "assistant", "message": {"content": [{"type": "text", "text": REPLY}]}})
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness · owner 2")
        self.t.add({"type": "user", "message": {"content": "1. a 2. a"}})
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness")

    def test_a_turn_starting_takes_the_work_and_the_count_off(self):
        self.t.agent(time.time() - 10, "a1")  # still going, and shown again when the turn ends
        for suffix in (" · subagent", " · owner 1", " · subagent · owner 2"):
            self.set_title("sohoffice-claude harness" + suffix)
            self.run_hook("UserPromptSubmit", prompt="1. a")
            self.assertEqual(self.title(), "sohoffice-claude harness")
        self.run_hook()
        self.assertEqual(self.title(), "sohoffice-claude harness · subagent")

    def test_a_turn_ending_in_an_error_or_an_interrupt_shows_the_work_again(self):
        self.t.agent(time.time() - 10, "a1")
        for event, extra in (("StopFailure", {"error": "rate_limit",
                                              "last_assistant_message": "API Error: Rate limit reached"}),
                             ("Interrupt", {"source": "user", "reason": "stop"})):
            self.set_title("sohoffice-claude harness · subagent")
            self.run_hook("UserPromptSubmit", prompt="go on")
            self.assertEqual(self.title(), "sohoffice-claude harness")
            self.run_hook(event, **extra)
            self.assertEqual(self.title(), "sohoffice-claude harness · subagent")

    def test_a_turn_starting_with_no_suffix_changes_nothing(self):
        self.run_hook("UserPromptSubmit", prompt="go on")
        self.assertEqual(self.actions(), [])

    def run_again(self, event_name="Stop"):
        """The check a hook leaves for later, run now."""
        self.transcript.write_text("\n".join(self.t.lines) + "\n")
        event = {"session_id": SESSION, "transcript_path": str(self.transcript), "hook_event_name": event_name}
        r = subprocess.run([sys.executable, str(HOOK), "--again", "0", json.dumps(event)], capture_output=True,
                           text=True, env=self.environ, check=False)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_a_later_check_during_a_turn_puts_no_work_on_the_title(self):
        self.t.agent(time.time() - 10, "a1")
        self.run_again()
        self.assertEqual(self.title(), "sohoffice-claude harness")
        self.assertEqual(self.actions(), [])

    def test_a_later_check_after_the_turn_changes_the_work(self):
        self.set_title("sohoffice-claude harness · shell")
        self.t.monitor(time.time() - 10, "m1", persistent=True)
        self.run_again()
        self.assertEqual(self.title(), "sohoffice-claude harness · monitoring")

    def test_a_later_check_does_not_put_back_requests_the_owner_cleared(self):
        self.t.add({"type": "assistant", "message": {"content": [{"type": "text", "text": REPLY}]}})
        self.t.agent(time.time() - 10, "a1")
        self.set_title("sohoffice-claude harness · shell")  # cleared from the sidebar, the work's kind kept
        self.run_again()
        self.assertEqual(self.title(), "sohoffice-claude harness · subagent")

    def test_a_later_check_keeps_requests_still_on_the_title(self):
        self.t.add({"type": "assistant", "message": {"content": [{"type": "text", "text": REPLY}]}})
        self.set_title("sohoffice-claude harness · shell · owner 2")
        self.run_again()
        self.assertEqual(self.title(), "sohoffice-claude harness · owner 2")

    def test_the_check_after_a_start_puts_the_requests_on(self):
        self.t.add({"type": "assistant", "message": {"content": [{"type": "text", "text": REPLY}]}})
        self.run_hook("SessionStart", source="resume")
        self.assertTrue(self.wait_for(lambda: self.title() == "sohoffice-claude harness · owner 2", 10), self.calls())

    def test_session_end_clears_the_title(self):
        self.set_title("sohoffice-claude harness · subagent")
        self.t.agent(time.time() - 10, "a1")
        self.run_hook("SessionEnd", reason="exit")
        self.assertEqual(self.title(), "sohoffice-claude harness")

    def test_guards_change_nothing(self):
        self.t.agent(time.time() - 10, "a1")
        self.run_hook(agent_id="sub1")
        self.run_hook(env={"CMUX_CLAUDE_HOOKS_DISABLED": "1"})
        self.run_hook(env={"CMUX_SURFACE_ID": ""})
        self.record("another-session")  # another claude run in the tab, such as `claude -p` from a tool
        self.run_hook()
        self.assertEqual(self.calls(), [])

    def test_record_of_a_process_that_is_gone_changes_nothing(self):
        proc = subprocess.Popen(["/usr/bin/true"])
        proc.wait()
        self.record(SESSION, pid=proc.pid)
        self.t.agent(time.time() - 10, "a1")
        self.run_hook()
        self.assertEqual(self.calls(), [])

    def test_errors_go_to_stderr_and_exit_zero(self):
        self.t.agent(time.time() - 10, "a1")
        (Path(self.environ["PATH"].split(":")[0]) / "cmux").write_text("#!/bin/sh\nexit 1\n")
        r = self.run_hook()
        self.assertIn("background-status:", r.stderr)

    def test_bad_input_exits_zero(self):
        r = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True,
                           env=self.environ, check=False)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


class InstallTest(unittest.TestCase):
    """install.sh registers the hook in a throwaway HOME."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.home = Path(self.dir.name)
        (self.home / ".claude").mkdir()
        self.settings = self.home / ".claude" / "settings.json"

    def tearDown(self):
        self.dir.cleanup()

    def install(self):
        r = subprocess.run([str(HERE / "install.sh")], capture_output=True, text=True,
                           env={**os.environ, "HOME": str(self.home)}, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(self.settings.read_text())

    @unittest.skipUnless(sys.platform == "darwin", "the installer is for macOS")
    def test_registers_four_hooks_once_and_keeps_the_rest(self):
        other = {"hooks": [{"type": "command", "command": "other"}]}
        self.settings.write_text(json.dumps({"language": "x", "hooks": {"Stop": [other]}}))
        self.settings.chmod(0o600)
        self.install()
        settings = self.install()
        self.assertEqual(settings["language"], "x")
        command = f"/usr/bin/python3 {self.home}/.claude/background-status/background-status"
        for event in ("Stop", "StopFailure", "Interrupt", "SessionStart", "SessionEnd", "UserPromptSubmit"):
            commands = [h["command"] for g in settings["hooks"][event] for h in g["hooks"]]
            self.assertEqual(commands.count(command), 1, event)
        self.assertIn(other, settings["hooks"]["Stop"])
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)
        self.assertTrue(os.access(self.home / ".claude" / "background-status" / "background-status", os.X_OK))
        self.assertTrue((self.home / ".claude" / "background-status" / "owner_requests.py").is_file())
        self.assertTrue((self.home / ".claude" / "background-status" / "background_work.py").is_file())


if __name__ == "__main__":
    unittest.main()
