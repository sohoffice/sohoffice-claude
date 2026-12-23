#!/usr/bin/env python3
"""Tests for compact-language and its installer.

Run: python3 -B compact-language/test-compact-language.py
"""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "compact-language"
INSTALL = HERE / "install.sh"


class Home:
    """A throwaway HOME with an optional ~/.claude/settings.json."""

    def __init__(self, settings=None):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name)
        (self.path / ".claude").mkdir()
        if settings is not None:
            self.settings.write_text(json.dumps(settings))

    @property
    def settings(self):
        return self.path / ".claude" / "settings.json"

    def env(self):
        return {**os.environ, "HOME": str(self.path)}

    def run(self, event, raw=None):
        stdin = raw if raw is not None else json.dumps(event)
        return subprocess.run(["/usr/bin/python3", str(HOOK)], input=stdin, capture_output=True, text=True,
                              env=self.env(), check=False)


class HookTest(unittest.TestCase):
    def setUp(self):
        self.home = Home({"language": "Traditional Chinese"})

    def tearDown(self):
        self.home.dir.cleanup()

    def test_pre_compact_asks_for_the_summary_in_the_language(self):
        r = self.home.run({"session_id": "s", "hook_event_name": "PreCompact", "trigger": "auto"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("Write this summary in Traditional Chinese", r.stdout)
        self.assertIn("every reply to the user", r.stdout)

    def test_session_start_after_compact_reminds_of_the_language(self):
        r = self.home.run({"session_id": "s", "hook_event_name": "SessionStart", "source": "compact"})
        self.assertEqual(r.returncode, 0)
        self.assertIn("just compacted", r.stdout)
        self.assertIn("in Traditional Chinese", r.stdout)

    def test_subagent_gets_nothing(self):
        for name in ("PreCompact", "SessionStart"):
            r = self.home.run({"session_id": "s", "agent_id": "a1", "hook_event_name": name})
            self.assertEqual((r.returncode, r.stdout), (0, ""), name)

    def test_input_that_is_not_json_still_gets_the_summary_instruction(self):
        r = self.home.run(None, raw="not json")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Write this summary in Traditional Chinese", r.stdout)

    def test_other_events_get_nothing(self):
        r = self.home.run({"hook_event_name": "Stop"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))

    def test_no_language_set_prints_nothing(self):
        for settings in ({}, {"language": " "}, None):
            home = Home(settings)
            try:
                r = home.run({"hook_event_name": "PreCompact"})
                self.assertEqual((r.returncode, r.stdout), (0, ""), settings)
            finally:
                home.dir.cleanup()

    def test_broken_settings_never_fail_the_hook(self):
        self.home.settings.write_text("{")
        r = self.home.run({"hook_event_name": "PreCompact"})
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("compact-language:", r.stderr)

    def test_instruction_stays_under_the_documented_cap(self):
        # Claude Code cuts a hook's stdout at 10,000 characters.
        self.assertLess(len(self.home.run({"hook_event_name": "PreCompact"}).stdout), 10000)


class InstallTest(unittest.TestCase):
    OTHER = {"type": "command", "command": "/usr/bin/python3 /x/role-context/role-context"}

    def setUp(self):
        self.home = Home({"language": "Traditional Chinese", "model": "opus",
                          "hooks": {"SessionStart": [{"hooks": [self.OTHER]}]}})
        os.chmod(self.home.settings, 0o600)

    def tearDown(self):
        self.home.dir.cleanup()

    def install(self):
        return subprocess.run(["bash", str(INSTALL)], capture_output=True, text=True, env=self.home.env(), check=False)

    def test_registers_both_hooks_and_keeps_the_rest(self):
        r = self.install()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("written in: Traditional Chinese", r.stdout)
        settings = json.loads(self.home.settings.read_text())
        command = f"/usr/bin/python3 {self.home.path}/.claude/compact-language/compact-language"
        self.assertEqual(settings["model"], "opus")
        self.assertEqual(settings["hooks"]["PreCompact"], [{"hooks": [{"type": "command", "command": command}]}])
        self.assertEqual(settings["hooks"]["SessionStart"], [
            {"hooks": [self.OTHER]},
            {"matcher": "compact", "hooks": [{"type": "command", "command": command}]},
        ])
        self.assertEqual(os.stat(self.home.settings).st_mode & 0o777, 0o600)
        self.assertTrue(os.access(self.home.path / ".claude/compact-language/compact-language", os.X_OK))

    def test_running_again_registers_once(self):
        self.install()
        first = self.home.settings.read_text()
        self.assertEqual(self.install().returncode, 0)
        self.assertEqual(self.home.settings.read_text(), first)

    def test_installed_hook_runs_as_registered(self):
        self.install()
        settings = json.loads(self.home.settings.read_text())
        command = settings["hooks"]["PreCompact"][0]["hooks"][0]["command"]
        r = subprocess.run(command, shell=True, input='{"hook_event_name":"PreCompact"}', capture_output=True,
                           text=True, env=self.home.env(), check=False)
        self.assertIn("Write this summary in Traditional Chinese", r.stdout)

    def test_warns_without_a_language(self):
        for settings in ({}, {"language": " "}, {"language": 5}):
            self.home.settings.write_text(json.dumps(settings))
            r = self.install()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('sets no "language"', r.stderr, settings)
            self.assertNotIn("written in", r.stdout, settings)


if __name__ == "__main__":
    unittest.main()
