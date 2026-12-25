#!/usr/bin/env python3
"""Tests for role-context and its installer.

Run: python3 role-context/test-role-context.py
"""

import importlib.machinery
import importlib.util
import json
import os
import shlex
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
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
        self.assertIn("if it lists none, follow the project CLAUDE.md", ctx)

    def test_no_prompt_print_mode_is_silent(self):
        self.manifest()
        self.assertIsNone(rc.context_for(["claude", "-p", "review this"], self.dir))

    def test_no_prompt_no_manifest_is_silent(self):
        self.assertIsNone(rc.context_for(["claude"], self.dir))


CONVERSATION = "838ee7db-4f21-4f9a-969b-1c5fc3353777"


class RecordTest(unittest.TestCase):
    """Which conversation a named session is on is recorded, for run-deck-up and run-cmux-up to resume (#77)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        patcher = unittest.mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.transcripts = self.home / ".claude" / "projects" / "-work-demo"

    def event(self, conversation=CONVERSATION, source="clear"):
        return {"session_id": conversation, "source": source, "cwd": "/work/demo",
                "transcript_path": str(self.transcripts / f"{conversation}.jsonl")}

    def test_records_the_named_sessions_conversation(self):
        for argv in (["claude", "--name", "demo orchestrator"], ["claude", "--name=demo orchestrator"],
                     ["claude", "-n", "demo orchestrator", "--resume", "x"]):
            path = rc.record(argv, self.event())
            self.assertEqual(path, self.home / ".local/state/sohoffice-claude/conversations/-work-demo/demo orchestrator")
            self.assertEqual(path.read_text(), CONVERSATION + "\n")

    def test_a_later_start_replaces_the_record(self):
        rc.record(["claude", "--name", "harness"], self.event())
        other = "7bc0a51f-3db9-4f61-b3fb-5ddc5be9c584"
        path = rc.record(["claude", "--name", "harness"], self.event(other, "resume"))
        self.assertEqual(path.read_text(), other + "\n")
        self.assertEqual([f.name for f in path.parent.iterdir()], ["harness"])

    def test_skips_unnamed_print_and_malformed(self):
        self.assertIsNone(rc.record(["claude"], self.event()))
        self.assertIsNone(rc.record(["claude", "-p", "--name", "x", "hi"], self.event()))
        self.assertIsNone(rc.record(["claude", "--name", "x"], self.event("../../etc")))
        self.assertIsNone(rc.record(["claude", "--name", "x"], {"session_id": CONVERSATION}))
        self.assertFalse((self.home / ".local").exists())

    def test_name_cannot_leave_the_folder(self):
        for name in ("..", "a/../../b", "."):
            path = rc.record(["claude", "--name", name], self.event())
            self.assertEqual(path.parent, self.home / ".local/state/sohoffice-claude/conversations/-work-demo")

    def test_same_file_as_the_launchers_read(self):
        sys.path.insert(0, str(HERE.parent / "scripts"))
        try:
            import sessions_manifest
        finally:
            sys.path.pop(0)
        for name in ("orchestrator", "demo UI developer", "a/b.c", ".."):
            self.assertEqual(rc.record_file(self.transcripts, name),
                             sessions_manifest.record_file(self.transcripts, name))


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

    def test_hook_records_the_conversation(self):
        with tempfile.TemporaryDirectory() as d:
            claude = Path(d) / "claude"
            claude.symlink_to("/bin/bash")
            event = json.dumps({"session_id": CONVERSATION, "source": "clear",
                                "transcript_path": f"{d}/.claude/projects/-work-demo/{CONVERSATION}.jsonl"})
            hook = f"{sys.executable} {HERE / 'role-context'}; :"
            run = subprocess.run([str(claude), "-c", hook, "x", "--name", "harness", "--append-system-prompt", ROLE],
                                 input=event, capture_output=True, text=True, cwd=d, env={**os.environ, "HOME": d})
            self.assertIn(ROLE, json.loads(run.stdout)["hookSpecificOutput"]["additionalContext"])
            record = Path(d) / ".local/state/sohoffice-claude/conversations/-work-demo/harness"
            self.assertEqual(record.read_text(), CONVERSATION + "\n")


class EventTest(unittest.TestCase):
    """The hook as Claude Code runs it, in a named role session, for each kind of start."""

    def run_hook(self, home, **event):
        claude = Path(home) / "claude"
        if not claude.exists():
            claude.symlink_to("/bin/bash")
        event = {"session_id": CONVERSATION, "cwd": home, "hook_event_name": "SessionStart",
                 "transcript_path": f"{home}/.claude/projects/-work-demo/{CONVERSATION}.jsonl", **event}
        return subprocess.run(
            [str(claude), "-c", f"{shlex.quote(sys.executable)} {shlex.quote(str(HERE / 'role-context'))}; :", "x",
             "--name", "harness", "--append-system-prompt", ROLE],
            input=json.dumps(event), capture_output=True, text=True, cwd=home, env={**os.environ, "HOME": home})

    def test_silent_when_a_subagent_compacts(self):
        with tempfile.TemporaryDirectory() as home:
            # The fields Claude Code 2.1.358 sends: the session's own id and transcript, with the subagent's id (#120).
            run = self.run_hook(home, source="compact", agent_id="a228f5f733769bb0b", agent_type="general-purpose",
                                prompt_id="3c059b08-6138-4066-96ff-a6270c2e8839", model="claude-haiku-5-5")
            self.assertEqual((run.returncode, run.stdout, run.stderr), (0, "", ""))
            self.assertFalse((Path(home) / ".local").exists())

    def test_the_session_itself_gets_its_role_at_every_start(self):
        with tempfile.TemporaryDirectory() as home:
            for source in ("startup", "resume", "clear", "compact"):
                # A session started with --agent has an agent_type of its own, and no agent_id.
                for extra in ({}, {"agent_type": "reviewer"}):
                    with self.subTest(source=source, **extra):
                        out = json.loads(self.run_hook(home, source=source, **extra).stdout)
                        self.assertIn(ROLE, out["hookSpecificOutput"]["additionalContext"])


class InstallTest(unittest.TestCase):
    def install(self, home, umask=0o022):
        env = {**os.environ, "HOME": home}
        subprocess.run(["bash", "-c", f"umask {umask:03o}; bash {shlex.quote(str(HERE / 'install.sh'))}"],
                       env=env, check=True, capture_output=True)

    def test_registers_once_and_keeps_other_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = os.path.join(tmp, "home with spaces")
            settings = Path(home) / ".claude" / "settings.json"
            settings.parent.mkdir(parents=True)
            settings.write_text(json.dumps({"model": "opus", "hooks": {"SessionStart": [
                {"matcher": "startup", "hooks": [{"type": "command", "command": "other"}]}]}}))
            settings.chmod(0o600)
            for _ in range(2):
                self.install(home)
            data = json.loads(settings.read_text())
            self.assertEqual(data["model"], "opus")
            commands = [h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]]
            script = f"{home}/.claude/role-context/role-context"
            self.assertEqual(commands, ["other", shlex.join(["/usr/bin/python3", script])])
            self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o600)
            # The registered command runs as saved, even with a space in the path.
            run = subprocess.run(["sh", "-c", commands[1]], input="{}", capture_output=True, text=True)
            self.assertEqual(run.returncode, 0)
            self.assertNotIn("No such file", run.stderr)

    def test_new_settings_file_is_private(self):
        with tempfile.TemporaryDirectory() as home:
            self.install(home)
            settings = Path(home) / ".claude" / "settings.json"
            self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
