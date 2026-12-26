#!/usr/bin/env python3
"""Tests for fleet-status and its installer, with a stand-in agent-deck and a temporary home folder.

Run: python3 -B fleet-status/test-fleet-status.py
"""
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUEST = "Done.\n\n---\n\n### 需要您處理的事項\n\n1. **Merge** the PR\n"
NO_REQUEST = "Done.\n\n1. one\n"

# Keeps the hints in hints.json and logs each call; `annotate --self` edits them as the real one does.
AGENT_DECK = """#!/usr/bin/env python3
import json, os, sys
home, args = os.environ["HOME"], sys.argv[1:]
with open(home + "/calls", "a") as f:
    f.write(" ".join(args) + "\\n")
if os.path.exists(home + "/broken"):
    sys.exit(1)
assert args[:3] == ["session", "annotate", "--self"], args
hints = json.load(open(home + "/hints.json"))
if "--hint" in args:
    key, value = args[args.index("--hint") + 1].split("=", 1)
    hints[key] = value
if "--unset" in args:
    hints.pop(args[args.index("--unset") + 1], None)
json.dump(hints, open(home + "/hints.json", "w"))
print(json.dumps({"success": True, "hints": hints}))
"""


class HookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        # The hook as installed, with owner_requests.py beside it.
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

    def stop(self, reply, **kwargs):
        self.assertEqual(self.run_hook({"hook_event_name": "Stop", "last_assistant_message": reply}, **kwargs), "")

    def transcript(self, *entries):
        path = self.home / "t.jsonl"
        path.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return str(path)

    def test_a_request_marks_the_session_until_the_next_turn(self):
        self.stop(REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up", "status": "Waiting on you"})
        self.stop(REQUEST)
        self.assertEqual(self.hints()["status"], "Waiting on you")
        self.assertEqual(self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "1a"}), "")
        self.assertEqual(self.hints(), {"purpose": "stand up"})

    def test_a_reply_without_requests_takes_the_mark_off(self):
        self.stop(NO_REQUEST)
        self.assertEqual(self.hints(), {"purpose": "stand up"})
        self.set(status="Waiting on you")
        self.stop(NO_REQUEST)
        self.assertEqual(self.hints(), {})

    def test_a_status_set_by_someone_else_is_kept(self):
        for status in ("in-progress", "needs-input", "waiting-on-you"):
            with self.subTest(status):
                self.set(status=status)
                self.stop(REQUEST)
                self.stop(NO_REQUEST)
                self.run_hook({"hook_event_name": "UserPromptSubmit"})
                self.assertEqual(self.hints(), {"status": status})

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
        self.assertEqual(commands, {"Stop": ["other", ours], "UserPromptSubmit": [ours], "SessionStart": [ours]})
        self.assertEqual(data["model"], "opus")
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o640)


if __name__ == "__main__":
    unittest.main()
