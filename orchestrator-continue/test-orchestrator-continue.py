#!/usr/bin/env python3
"""Tests for orchestrator-continue, run against a stub cmux and a stand-in claude process.

Run: python3 orchestrator-continue/test-orchestrator-continue.py
"""

import datetime
import importlib.machinery
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "orchestrator-continue"

# Logs each call to $STUB_DIR/calls.jsonl; `send` fails, as cmux does over a draft, while $STUB_DIR/draft exists;
# `/clear` moves the session record to a new conversation unless $STUB_DIR/no-clear exists; `paste` fails while
# $STUB_DIR/paste-fails exists.
STUB = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    from pathlib import Path
    stub = Path(os.environ["STUB_DIR"])
    stdin = sys.stdin.read() if "-" in sys.argv[1:] else ""
    with open(stub / "calls.jsonl", "a") as f:
        f.write(json.dumps({"args": sys.argv[1:], "stdin": stdin}) + "\\n")
    if sys.argv[1] == "send" and (stub / "draft").exists():
        print("the agent prompt holds text someone is typing, so nothing was sent", file=sys.stderr)
        sys.exit(1)
    if sys.argv[1] == "send" and sys.argv[-1] == "/clear\\\\n" and not (stub / "no-clear").exists():
        record = Path(os.environ["STUB_RECORD"])
        state = json.loads(record.read_text())
        state["sessionId"] = "after-clear"
        record.write_text(json.dumps(state))
    if sys.argv[1] == "paste" and (stub / "paste-fails").exists():
        print("prompt holds a draft", file=sys.stderr)
        sys.exit(1)
""")


def load_module():
    loader = importlib.machinery.SourceFileLoader("orchestrator_continue", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Units(unittest.TestCase):
    def setUp(self):
        self.m = load_module()

    def test_quiet_hours_across_midnight(self):
        window = self.m.quiet_window({"quietHours": ["22:00", "08:00"]})
        at = lambda h, mi=0: datetime.datetime(2026, 12, 14, h, mi)
        self.assertTrue(self.m.in_quiet_hours(window, at(23)))
        self.assertTrue(self.m.in_quiet_hours(window, at(7, 59)))
        self.assertFalse(self.m.in_quiet_hours(window, at(8)))
        self.assertFalse(self.m.in_quiet_hours(window, at(21, 59)))

    def test_quiet_hours_within_a_day(self):
        window = self.m.quiet_window({"quietHours": ["12:00", "13:30"]})
        self.assertTrue(self.m.in_quiet_hours(window, datetime.datetime(2026, 12, 14, 13, 0)))
        self.assertFalse(self.m.in_quiet_hours(window, datetime.datetime(2026, 12, 14, 13, 30)))

    def test_no_quiet_hours(self):
        self.assertIsNone(self.m.quiet_window({}))
        self.assertFalse(self.m.in_quiet_hours(None))

    def test_claude_ancestor(self):
        me = os.getppid()
        procs = {me: (500, "/bin/zsh -c source ~/.claude/shell-snapshots/x.sh"),
                 500: (400, "/Users/x/.local/bin/claude --resume abc"), 400: (1, "cmux")}
        self.assertEqual(self.m.claude_ancestor(procs), 500)
        self.assertIsNone(self.m.claude_ancestor({me: (1, "bash")}))

    def test_bash_commands(self):
        procs = {10: (5, "/bin/zsh -c source /h/.claude/shell-snapshots/s.sh && ls"), 11: (5, "caffeinate"),
                 12: (6, "/bin/zsh -c source /h/.claude/shell-snapshots/s.sh")}
        self.assertEqual(self.m.bash_commands(5, procs), [10])

    def test_acted_since(self):
        with tempfile.NamedTemporaryFile("wb", delete=False) as f:
            f.write(b'{"type":"system","subtype":"away_summary"}\n{"type":"user"}\n{"type":"assi')
        size = os.path.getsize(f.name)
        first = len(b'{"type":"system","subtype":"away_summary"}\n')
        self.assertFalse(self.m.acted_since(f.name, 0, first))
        self.assertTrue(self.m.acted_since(f.name, first, size))
        self.assertFalse(self.m.acted_since(f.name, size - 10, size))  # a line still being written
        os.unlink(f.name)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.stub = self.tmp / "stub"
        (self.stub / "bin").mkdir(parents=True)
        cmux = self.stub / "bin" / "cmux"
        cmux.write_text(STUB)
        cmux.chmod(0o755)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.claude = subprocess.Popen(["sleep", "300"])
        claude_dir = self.tmp / "claude"
        (claude_dir / "sessions").mkdir(parents=True)
        self.record = claude_dir / "sessions" / f"{self.claude.pid}.json"
        self.cwd = str(self.repo)
        self.record.write_text(json.dumps({"pid": self.claude.pid, "sessionId": "before", "cwd": self.cwd,
                                           "status": "idle"}))
        project = claude_dir / "projects" / re.sub(r"[^A-Za-z0-9]", "-", self.cwd)
        project.mkdir(parents=True)
        self.transcript = project / "before.jsonl"
        self.transcript.write_text('{"type":"user"}\n')
        self.env = {**os.environ, "PATH": f"{self.stub / 'bin'}:{os.environ['PATH']}", "STUB_DIR": str(self.stub),
                    "STUB_RECORD": str(self.record), "CLAUDE_CONFIG_DIR": str(claude_dir),
                    "CMUX_SURFACE_ID": "surface-1", "CMUX_CLAUDE_PID": str(self.claude.pid),
                    "ORCHESTRATOR_CONTINUE_POLL": "0.2", "ORCHESTRATOR_CONTINUE_SEND_RETRY": "1",
                    "ORCHESTRATOR_CONTINUE_CLEAR_WAIT": "1"}
        self.env.pop("AGENTDECK_INSTANCE_ID", None)
        self.state = self.repo / ".git" / "claude-continue"
        self.proposal = self.tmp / "next.md"
        self.proposal.write_text("Start issue #7: add the widget.\n")

    def tearDown(self):
        subprocess.run([str(SCRIPT), "--cancel"], cwd=self.repo, env=self.env, capture_output=True)
        self.claude.kill()
        self.claude.wait()

    def start(self, *args, env=None):
        return subprocess.run([str(SCRIPT), *args], cwd=self.repo, env=env or self.env, capture_output=True, text=True)

    def log(self):
        return (self.state / "surface-1.log").read_text() if (self.state / "surface-1.log").exists() else ""

    def wait_for(self, text, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            if text in self.log():
                return True
            time.sleep(0.1)
        self.fail(f"{text!r} not in the log:\n{self.log()}")

    def finished(self, timeout=15):
        end = time.time() + timeout
        while time.time() < end and (self.state / "surface-1.pid").exists():
            time.sleep(0.1)
        self.assertFalse((self.state / "surface-1.pid").exists(), self.log())

    def calls(self):
        path = self.stub / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_clears_and_sends_after_the_grace_period(self):
        r = self.start("--next-file", str(self.proposal), "--grace", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("after 1 quiet seconds", r.stdout)
        self.finished()
        calls = self.calls()
        self.assertEqual(calls[0]["args"], ["send", "--surface", "surface-1", "/clear\\n"])
        self.assertEqual(calls[1]["args"], ["paste", "--surface", "surface-1", "--submit", "-"])
        self.assertIn("no one stepped in within the grace period", calls[1]["stdin"])
        self.assertIn("Start issue #7: add the widget.", calls[1]["stdin"])
        self.assertIn("the conversation was cleared", self.log())

    def test_a_message_in_the_grace_period_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        with open(self.transcript, "a") as f:
            f.write('{"type":"system","subtype":"away_summary"}\n')
        time.sleep(0.6)
        self.assertNotIn("cancelled", self.log())
        with open(self.transcript, "a") as f:
            f.write('{"type":"user"}\n')
        self.wait_for("cancelled: the conversation or a subagent's transcript was written")
        self.finished()
        self.assertEqual(self.calls(), [])

    def test_a_busy_session_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        state = json.loads(self.record.read_text())
        self.record.write_text(json.dumps({**state, "status": "busy"}))
        self.wait_for("cancelled: Claude Code reports the session 'busy'")
        self.assertEqual(self.calls(), [])

    def test_now_skips_the_grace_period_and_quiet_hours(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps({"quietHours": hours}))
        r = self.start("--next-file", str(self.proposal), "--now")
        self.assertIn("as soon as this turn ends", r.stdout)
        self.finished()
        self.assertIn("because the human said to go on", self.calls()[1]["stdin"])

    def test_quiet_hours_hold_the_run(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps(
            {"quietHours": hours, "grace": 1, "instructions": "Pick the next issue by Priority."}))
        r = self.start("--next-file", str(self.proposal))
        self.assertIn(f"outside the quiet hours {hours[0]}-{hours[1]}", r.stdout)
        self.wait_for("grace period starts")
        time.sleep(2)
        self.assertEqual(self.calls(), [])
        self.assertIn("pending run:", self.start("--status").stdout)
        self.assertIn("Pick the next issue by Priority.", (self.state / "surface-1.md").read_text())
        r = self.start("--cancel")
        self.assertIn("stopped the pending run", r.stdout)
        self.wait_for("cancelled: a newer run or --cancel stopped this one")

    def test_a_new_run_replaces_the_pending_one(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        r = self.start("--next-file", str(self.proposal), "--grace", "30")
        self.assertIn("stopped the earlier run", r.stdout)
        self.wait_for("cancelled: a newer run or --cancel stopped this one")

    def test_nothing_is_sent_when_the_clear_does_not_take(self):
        (self.stub / "no-clear").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("nothing sent", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send"])

    def test_a_draft_in_the_prompt_stops_the_clear(self):
        (self.stub / "draft").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("gave up: /clear was not sent", self.log())
        self.assertEqual(json.loads(self.record.read_text())["sessionId"], "before")
        self.assertEqual([c["args"][0] for c in self.calls()], ["send"])

    def test_one_line_when_the_proposal_cannot_be_sent(self):
        (self.stub / "paste-fails").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        last = self.calls()[-1]["args"]
        self.assertEqual(last[:5], ["paste", "--surface", "surface-1", "--submit", "--"])
        self.assertIn(str(self.state / "surface-1.md"), last[5])

    def test_the_process_ending_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.claude.kill()
        self.claude.wait()  # reaped, as the terminal reaps a claude that ends
        self.wait_for("cancelled: the claude process ended")

    def test_refuses_outside_a_session(self):
        env = {k: v for k, v in self.env.items() if k not in ("CMUX_SURFACE_ID", "CMUX_CLAUDE_PID")}
        r = self.start("--next-file", str(self.proposal), env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not in a cmux tab", r.stderr)

    def test_refuses_an_empty_proposal(self):
        self.proposal.write_text("\n")
        r = self.start("--next-file", str(self.proposal))
        self.assertEqual(r.returncode, 2)
        self.assertIn("the proposal is empty", r.stderr)


if __name__ == "__main__":
    unittest.main()
