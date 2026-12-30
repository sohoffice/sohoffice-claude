#!/usr/bin/env python3
"""Tests for fleet-status and its installer, with a stand-in agent-deck and a temporary home folder.

Run: python3 -B fleet-status/test-fleet-status.py
"""
import fcntl
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "background-status"))
import owner_requests  # noqa: E402

REQUEST = "Done.\n\n---\n\n### 需要您處理的事項\n\n1. **Merge** the PR\n"
ASKED = {"status": "Waiting on you", "headline": "Merge the PR"}
NO_REQUEST = "Done.\n\n1. one\n"


def monitor(task, seconds=None):
    """The transcript entries of a Monitor started by the claude above the hook, which stops counting `seconds` from
    now, or never. They are dated ahead, as that claude starts only when the test runs the hook."""
    ahead = 60
    result = {"taskId": task, "persistent": True}
    if seconds is not None:
        result = {"taskId": task, "timeoutMs": (seconds - ahead) * 1000}
    at = datetime.fromtimestamp(time.time() + ahead, timezone.utc).isoformat()
    return [{"type": "assistant", "timestamp": at, "message": {"content": [
                {"type": "tool_use", "id": f"use-{task}", "name": "Monitor", "input": {}}]}},
            {"type": "user", "timestamp": at, "toolUseResult": result, "message": {"content": [
                {"type": "tool_result", "tool_use_id": f"use-{task}"}]}}]


# Keeps the hints in hints.json and the title in title, and logs each call but those that read or set the title;
# `annotate --self` edits the hints as the real one does.
AGENT_DECK = """#!/usr/bin/env python3
import json, os, sys
home, args = os.environ["HOME"], sys.argv[1:]
if args[:3] == ["session", "show", "abc-123"]:
    print(json.dumps({"title": open(home + "/title").read()}))
    sys.exit()
if args[:4] == ["session", "set", "abc-123", "title"]:
    open(home + "/title", "w").write(args[4])
    print("{}")
    sys.exit()
with open(home + "/calls", "a") as f:
    f.write(" ".join(args) + "\\n")
if os.path.exists(home + "/broken"):
    sys.exit(1)
if len(args) > 4 and os.path.exists(home + "/read-only"):
    sys.exit(1)
assert args[:3] == ["session", "annotate", "--self"], args
hints = json.load(open(home + "/hints.json"))
for flag, edit in zip(args[3:], args[4:]):
    if flag == "--hint":
        key, value = edit.split("=", 1)
        hints[key] = value
    if flag == "--unset":
        hints.pop(edit, None)
json.dump(hints, open(home + "/hints.json", "w"))
print(json.dumps({"success": True, "hints": hints}))
"""


class HookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        # The hook as installed, with the modules it imports beside it.
        subprocess.run(["bash", str(HERE / "install.sh")], env={**os.environ, "HOME": tmp.name}, check=True,
                       capture_output=True)
        self.hook = self.home / ".claude" / "fleet-status" / "fleet-status"
        bin_ = self.home / "bin"
        bin_.mkdir()
        (bin_ / "agent-deck").write_text(AGENT_DECK)
        (bin_ / "agent-deck").chmod(0o755)
        # The real ps without this test's own row, so the claude that may be running the tests is not found above.
        ps = shutil.which("ps")
        (bin_ / "ps").write_text(f"#!/bin/sh\n{ps} \"$@\" | grep -v '^ *{os.getpid()} '\n")
        (bin_ / "ps").chmod(0o755)
        # A stand-in "claude" above the hook: a copy of a shell, since a script's process has its interpreter's name.
        self.claude = bin_ / "claude"
        self.claude.write_bytes(Path("/bin/bash").read_bytes())
        self.claude.chmod(0o755)
        if sys.platform == "darwin":  # A copy of a system binary runs only when signed again.
            subprocess.run(["codesign", "-f", "-s", "-", str(self.claude)], check=True, capture_output=True)
        self.env = {**os.environ, "HOME": tmp.name, "PATH": f"{bin_}:{os.environ['PATH']}",
                    "AGENTDECK_INSTANCE_ID": "abc-123"}
        self.set(purpose="stand up")
        self.title("orchestrator")

    def title(self, new=None):
        """The session's name in agent-deck, after setting it when new is given."""
        if new is not None:
            (self.home / "title").write_text(new)
        return (self.home / "title").read_text()

    def set(self, **hints):
        (self.home / "hints.json").write_text(json.dumps(hints))

    def hints(self):
        return json.loads((self.home / "hints.json").read_text())

    def calls(self):
        path = self.home / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def run_hook(self, event, depth=1, raw=None):
        """Run the hook under `depth` claude processes, each a child of the one before."""
        command = f"{shlex.quote(sys.executable)} {shlex.quote(str(self.hook))}; :"
        for _ in range(depth):
            command = f"{shlex.quote(str(self.claude))} -c {shlex.quote(command)}; :"
        run = subprocess.run(["bash", "-c", command], input=json.dumps(event) if raw is None else raw,
                             capture_output=True, text=True, env=self.env)
        self.assertEqual((run.returncode, run.stdout), (0, ""))
        return run.stderr

    def stop(self, reply, transcript=None, **kwargs):
        event = {"hook_event_name": "Stop", "session_id": "s1", "transcript_path": transcript,
                 "last_assistant_message": reply}
        self.assertEqual(self.run_hook(event, **kwargs), "")

    def again(self, transcript, run):
        """The check a hook leaves for later, run now."""
        out = subprocess.run([sys.executable, str(self.hook), "--again", "0", json.dumps({"transcript_path": transcript}),
                              json.dumps(run)], capture_output=True, text=True, env=self.env)
        self.assertEqual((out.returncode, out.stdout, out.stderr), (0, "", ""))

    def record(self, run=None):
        path = self.home / ".local/state/sohoffice-claude/fleet-status/abc-123"
        if run:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"run": run, "headlines": []}))
        return json.loads(path.read_text())

    def transcript(self, *entries):
        path = self.home / "t.jsonl"
        path.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return str(path)

    def test_a_request_marks_the_session_until_the_next_turn(self):
        self.stop(REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up", **ASKED})
        self.stop(REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up", **ASKED})
        self.assertEqual(self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "1a"}), "")
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_the_headline_is_the_first_request_and_how_many_there_are(self):
        heading = "### 需要你做的事\n\n"
        for items, want in (
                ("1. **核准 PR**：見 [#148](https://example.com/148)\n   a. `yes`\n", "核准 PR：見 #148"),
                ("1. **Merge** it\n2. two\n3. three\n", "(1/3) Merge it"),
                ("1. " + "x" * 300 + "\n", "x" * 199 + "…")):
            with self.subTest(want):
                self.stop(heading + items)
                self.assertEqual(self.hints()["headline"], want)
        self.stop(heading + "1. \n")
        self.assertEqual(self.hints(), {"purpose": "stand up", "status": "Waiting on you"})

    def test_a_reply_without_requests_takes_the_mark_off(self):
        self.stop(NO_REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up"})
        self.stop(REQUEST)
        self.stop(NO_REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_a_status_set_by_someone_else_is_kept(self):
        for status in ("in-progress", "in-flight", "needs-input", "waiting-on-you"):
            with self.subTest(status):
                self.set(status=status)
                self.stop(REQUEST)
                self.assertEqual(self.hints(), {"status": status, "headline": "Merge the PR"})
                self.stop(NO_REQUEST, self.transcript(*monitor("m1")))
                self.run_hook({"hook_event_name": "UserPromptSubmit"})
                self.run_hook({"hook_event_name": "SessionEnd"})
                self.assertEqual(self.hints(), {"status": status})

    def test_a_headline_set_by_someone_else_is_kept(self):
        self.set(headline="theirs")
        self.stop(REQUEST)
        self.assertEqual(self.hints(), {"status": "Waiting on you", "headline": "theirs"})
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.hints(), {"headline": "theirs"})
        self.set()
        self.stop(REQUEST)
        self.set(status="Waiting on you", headline="set over ours")
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.hints(), {"headline": "set over ours"})

    def test_the_name_starts_with_the_number_of_requests(self):
        three = REQUEST + "2. **Close** it\n3. **Run** it\n"
        for reply, want in ((three, "(3) orchestrator"), (three, "(3) orchestrator"), (REQUEST, "(1) orchestrator"),
                            (NO_REQUEST, "orchestrator"), (REQUEST, "(1) orchestrator")):
            self.stop(reply)
            self.assertEqual(self.title(), want)
        self.run_hook({"hook_event_name": "SessionEnd"})
        self.assertEqual(self.title(), "(1) orchestrator")
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.title(), "orchestrator")

    def ask(self, text):
        return subprocess.run([sys.executable, str(self.hook), "--ask", text], capture_output=True, text=True,
                              env=self.env)

    def test_a_request_from_a_script_stays_until_the_next_turn(self):
        self.stop(REQUEST + "2. two\n")
        self.run_hook({"hook_event_name": "SessionStart", "source": "clear", "session_id": "s2"})
        run = self.record()["run"]
        self.assertEqual(self.ask("read next.md").returncode, 0)
        self.assertEqual(self.hints(), {"purpose": "stand up", "status": "Waiting on you", "headline": "read next.md"})
        self.assertEqual((self.title(), self.record()["run"]), ("(1) orchestrator", run))
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual((self.hints(), self.title()), ({"purpose": "stand up"}, "orchestrator"))

    def test_a_request_from_a_script_keeps_the_number_the_reply_left(self):
        self.stop(REQUEST + "2. two\n")
        self.assertEqual(self.ask("a draft holds it").returncode, 0)
        self.assertEqual((self.hints()["headline"], self.title()), ("a draft holds it", "(2) orchestrator"))
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.title(), "orchestrator")

    def test_a_request_from_a_script_leaves_what_someone_else_set(self):
        self.set(status="blocked", headline="theirs")
        self.assertEqual(self.ask("read next.md").returncode, 0)
        self.assertEqual((self.hints(), self.title()), ({"status": "blocked", "headline": "theirs"}, "(1) orchestrator"))

    def test_a_request_from_a_script_that_fails_says_so(self):
        (self.home / "broken").touch()
        run = self.ask("read next.md")
        self.assertEqual(run.returncode, 1)
        self.assertIn("fleet-status: ", run.stderr)

    def test_a_name_changed_meanwhile_is_kept(self):
        self.stop(REQUEST)
        self.title("(1) lead (2)")
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.title(), "lead (2)")
        self.stop(REQUEST)
        self.title("chief")
        self.run_hook({"hook_event_name": "UserPromptSubmit"})
        self.assertEqual(self.title(), "chief")

    def test_the_number_is_shown_beside_a_status_someone_else_set(self):
        self.set(status="blocked", headline="theirs")
        self.stop(REQUEST)
        self.assertEqual((self.title(), self.hints()), ("(1) orchestrator", {"status": "blocked", "headline": "theirs"}))

    def test_requests_cleared_from_cmux_are_not_counted_at_the_next_start(self):
        reply = {"type": "assistant", "uuid": "u1", "message": {"content": [{"type": "text", "text": REQUEST}]}}
        start = {"hook_event_name": "SessionStart", "source": "resume", "transcript_path": self.transcript(reply)}
        self.run_hook(start)
        self.assertEqual(self.title(), "(1) orchestrator")
        cleared = self.home / ".local/state/sohoffice-claude/cleared-requests/abc-123"
        cleared.parent.mkdir(parents=True)
        cleared.write_text(owner_requests.digest(*owner_requests.reply_in(start["transcript_path"])) + "\n")
        self.run_hook(start)
        self.assertEqual((self.title(), self.hints()["status"]), ("orchestrator", "Waiting on you"))
        self.run_hook({**start, "transcript_path": self.transcript({**reply, "uuid": "u2"})})
        self.assertEqual(self.title(), "(1) orchestrator")

    def test_background_work_is_in_progress_unless_the_owner_is_asked(self):
        going = self.transcript(*monitor("m1"))
        self.stop(NO_REQUEST, going)
        self.assertEqual(self.hints(), {"purpose": "stand up", "status": "In flight"})
        self.stop(REQUEST, going)
        self.assertEqual(self.hints(), {"purpose": "stand up", **ASKED})
        self.stop(NO_REQUEST, going)
        self.assertEqual(self.hints(), {"purpose": "stand up", "status": "In flight"})
        self.run_hook({"hook_event_name": "UserPromptSubmit", "transcript_path": going})
        self.assertEqual(self.hints(), {"purpose": "stand up"})
        self.stop(NO_REQUEST, self.transcript(*monitor("m1", -1)))
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_the_end_of_the_session_ends_its_work_but_not_its_requests(self):
        self.stop(NO_REQUEST, self.transcript(*monitor("m1")))
        self.run_hook({"hook_event_name": "SessionEnd"})
        self.assertEqual(self.hints(), {"purpose": "stand up"})
        self.stop(REQUEST)
        self.run_hook({"hook_event_name": "SessionEnd"})
        self.assertEqual(self.hints(), {"purpose": "stand up", **ASKED})

    def test_timed_work_is_checked_again_when_it_stops_counting(self):
        self.stop(NO_REQUEST, self.transcript(*monitor("m1", 3)))
        self.assertEqual(self.hints()["status"], "In flight")
        deadline = time.time() + 20
        while "status" in self.hints() and time.time() < deadline:
            time.sleep(0.2)
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_a_later_check_only_takes_its_own_runs_mark_off(self):
        run = ["s1", os.getpid(), 0]
        ended, going = [*monitor("m1", -1)], [*monitor("m1", -1), *monitor("m2")]
        gone = subprocess.Popen(["true"])
        gone.wait()
        for name, status, recorded, asked, entries, want in (
                ("ended", "In flight", run, run, ended, None),
                ("other work goes on", "In flight", run, run, going, "In flight"),
                ("claude is gone", "In flight", ["s1", gone.pid, 0], ["s1", gone.pid, 0], going, None),
                ("another conversation", "In flight", ["s2", *run[1:]], run, ended, "In flight"),
                ("another claude", "In flight", ["s1", 1, 0], run, ended, "In flight"),
                ("the Owner is asked", "Waiting on you", run, run, ended, "Waiting on you"),
                ("someone else's", "in-progress", run, run, ended, "in-progress"),
                ("a turn runs", None, run, run, going, None)):
            with self.subTest(name):
                self.record(recorded)
                self.set(**({"status": status} if status else {}))
                self.again(self.transcript(*entries), asked)
                self.assertEqual(self.hints().get("status"), want)

    def test_session_start_reads_the_conversation_it_is_on(self):
        reply = {"type": "assistant", "message": {"content": [{"type": "text", "text": REQUEST}]}}
        asked = self.transcript(reply)
        self.run_hook({"hook_event_name": "SessionStart", "source": "resume", "transcript_path": asked})
        self.assertEqual(self.hints()["status"], "Waiting on you")
        self.run_hook({"hook_event_name": "SessionStart", "source": "compact", "transcript_path": "/none"})
        self.assertEqual(self.hints()["status"], "Waiting on you")
        self.run_hook({"hook_event_name": "SessionStart", "source": "clear", "transcript_path": "/none"})
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_does_nothing_outside_the_sessions_own_turns(self):
        self.stop(REQUEST, depth=2)  # claude -p started from a tool of the session
        self.run_hook({"hook_event_name": "Stop", "agent_id": "a1", "last_assistant_message": REQUEST})
        del self.env["AGENTDECK_INSTANCE_ID"]
        self.stop(REQUEST)
        self.assertEqual(self.calls(), [])

    def test_a_later_check_leaves_what_a_turn_sets_meanwhile(self):
        run = ["s1", os.getpid(), 0]
        self.record(run)
        self.set(status="In flight")
        transcript = self.transcript(*monitor("m1", -1))
        with open(self.home / ".local/state/sohoffice-claude/fleet-status/abc-123.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)  # as the Stop of a new turn holds it
            check = subprocess.Popen([sys.executable, str(self.hook), "--again", "0",
                                      json.dumps({"transcript_path": transcript}), json.dumps(run)], env=self.env)
            with self.assertRaises(subprocess.TimeoutExpired):
                check.wait(timeout=1)
            self.assertFalse((self.home / "calls").exists())  # it reads nothing until it has the lock
            self.set(**ASKED)
        self.assertEqual(check.wait(timeout=20), 0)
        self.assertEqual(self.hints(), ASKED)

    def test_a_headline_is_still_known_after_a_failed_edit(self):
        second = {"hook_event_name": "Stop", "last_assistant_message": REQUEST.replace("Merge", "Close")}
        for event in (second, {"hook_event_name": "UserPromptSubmit"}):
            with self.subTest(event["hook_event_name"]):
                self.stop(REQUEST)
                (self.home / "read-only").touch()
                for _ in range(2):
                    self.assertIn("fleet-status:", self.run_hook(event))
                self.assertEqual(self.hints()["headline"], "Merge the PR")
                (self.home / "read-only").unlink()
                self.run_hook({"hook_event_name": "UserPromptSubmit"})
                self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_the_record_names_the_conversation_and_the_claude(self):
        self.stop(REQUEST)
        record = self.record()
        self.assertEqual((record["run"][0], record["headlines"]), ("s1", ["Merge the PR"]))
        self.assertLess(abs(record["run"][2] - time.time()), 30)

    def test_errors_do_not_fail_the_turn(self):
        self.assertIn("fleet-status:", self.run_hook({}, raw="not json"))
        (self.home / "broken").touch()
        self.assertIn("fleet-status:", self.run_hook({"hook_event_name": "Stop", "last_assistant_message": REQUEST}))
        (self.home / "bin" / "agent-deck").unlink()
        self.env["PATH"] = f"{self.home / 'bin'}:/usr/bin:/bin"
        self.assertIn("fleet-status:", self.run_hook({"hook_event_name": "Stop", "last_assistant_message": REQUEST}))

    def test_install_registers_once_and_keeps_other_settings(self):
        settings = self.home / ".claude" / "settings.json"
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o600)
        settings.write_text(json.dumps({"model": "opus", "hooks": {"Stop": [
            {"hooks": [{"type": "command", "command": "other"}]}]}}))
        settings.chmod(0o640)
        for _ in range(2):
            subprocess.run(["bash", str(HERE / "install.sh")], env=self.env, check=True, capture_output=True)
        data = json.loads(settings.read_text())
        ours = shlex.join(["/usr/bin/python3", str(self.hook)])
        commands = {event: [h["command"] for g in groups for h in g["hooks"]] for event, groups in data["hooks"].items()}
        self.assertEqual(commands, {"Stop": ["other", ours], "UserPromptSubmit": [ours], "SessionStart": [ours],
                                    "SessionEnd": [ours]})
        self.assertEqual(data["model"], "opus")
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o640)


if __name__ == "__main__":
    unittest.main()
