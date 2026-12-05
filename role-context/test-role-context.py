#!/usr/bin/env python3
"""Tests for role-context and its installer.

Run: python3 role-context/test-role-context.py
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
from pathlib import Path

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("role_context", str(HERE / "role-context"))
spec = importlib.util.spec_from_loader("role_context", loader)
rc = importlib.util.module_from_spec(spec)
loader.exec_module(rc)

ROLE = "You are the harness of the demo project. Invoke the harness skill."


class ContextTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def manifest(self):
        (self.dir / ".claude").mkdir()
        (self.dir / ".claude" / "sessions.json").write_text(json.dumps(
            {"project": "demo", "sessions": [{"role": "orchestrator"}, {"role": "harness"}]}))

    def test_prompt_text(self):
        ctx = rc.context_for(["claude", "--resume", "x", "--append-system-prompt", ROLE, "--model", "opus"], self.dir)
        self.assertIn(ROLE, ctx)

    def test_prompt_text_with_equals(self):
        self.assertIn(ROLE, rc.context_for(["claude", f"--append-system-prompt={ROLE}"], self.dir))

    def test_prompt_file(self):
        f = self.dir / "identity.md"
        f.write_text(ROLE + "\n")
        ctx = rc.context_for(["claude", "--name", "harness", "--append-system-prompt-file", str(f),
                              "--remote-control", "duck-king harness"], self.dir)
        self.assertIn(ROLE, ctx)

    def test_unreadable_prompt_file_without_manifest(self):
        self.assertIsNone(rc.context_for(["claude", "--append-system-prompt-file", str(self.dir / "gone")], self.dir))

    def test_no_prompt_with_manifest_warns(self):
        self.manifest()
        sub = self.dir / "src"
        sub.mkdir()
        ctx = rc.context_for(["claude", "--resume", "x"], sub)
        self.assertTrue(ctx.startswith("WARNING"))
        self.assertIn("orchestrator, harness", ctx)

    def test_no_prompt_print_mode_is_silent(self):
        self.manifest()
        self.assertIsNone(rc.context_for(["claude", "-p", "review this"], self.dir))

    def test_no_prompt_no_manifest_is_silent(self):
        self.assertIsNone(rc.context_for(["claude"], self.dir))


class ArgvTest(unittest.TestCase):
    def test_reads_arguments_with_spaces(self):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)",
                                  "--append-system-prompt", ROLE, "--remote-control", "duck-king harness"])
        self.addCleanup(lambda: (child.kill(), child.wait()))
        time.sleep(0.3)
        argv = rc.argv_of(child.pid)
        self.assertEqual(argv[-4:], ["--append-system-prompt", ROLE, "--remote-control", "duck-king harness"])

    def test_finds_claude_above_a_shell(self):
        with tempfile.TemporaryDirectory() as d:
            # A stand-in "claude": bash under that name, running the hook under another shell, as Claude Code may.
            claude = Path(d) / "claude"
            claude.symlink_to("/bin/bash")
            hook = f"sh -c '{sys.executable} {HERE / 'role-context'} < /dev/null; :'; :"
            out = subprocess.run([str(claude), "-c", hook, "x", "--append-system-prompt", ROLE],
                                 capture_output=True, text=True, cwd=d).stdout
        self.assertIn(ROLE, json.loads(out)["hookSpecificOutput"]["additionalContext"])


class InstallTest(unittest.TestCase):
    def test_registers_once_and_keeps_other_settings(self):
        with tempfile.TemporaryDirectory() as home:
            settings = Path(home) / ".claude" / "settings.json"
            settings.parent.mkdir()
            settings.write_text(json.dumps({"model": "opus", "hooks": {"SessionStart": [
                {"matcher": "startup", "hooks": [{"type": "command", "command": "other"}]}]}}))
            env = {**os.environ, "HOME": home}
            for _ in range(2):
                subprocess.run(["bash", str(HERE / "install.sh")], env=env, check=True, capture_output=True)
            data = json.loads(settings.read_text())
            self.assertEqual(data["model"], "opus")
            commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
            self.assertEqual(commands, ["other", f"/usr/bin/python3 {home}/.claude/role-context/role-context"])
            self.assertTrue((Path(home) / ".claude" / "role-context" / "role-context").is_file())


if __name__ == "__main__":
    unittest.main()
