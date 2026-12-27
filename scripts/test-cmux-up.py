#!/usr/bin/env python3
"""Tests for cmux-up.py's reading of tab titles, and its keeping of a remote tab's title.

Run: python3 -B scripts/test-cmux-up.py
"""

import importlib.machinery
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
loader = importlib.machinery.SourceFileLoader("cmux_up", str(HERE / "cmux-up.py"))
cmux_up = importlib.util.module_from_spec(importlib.util.spec_from_loader("cmux_up", loader))
loader.exec_module(cmux_up)


class TabTitleTest(unittest.TestCase):
    def test_background_work_is_not_part_of_the_name(self):
        for kind in ("subagent", "shell", "monitoring"):
            self.assertEqual(cmux_up.tab_title({"title": f"myapp developer · {kind}"}), "myapp developer")
            self.assertEqual(cmux_up.tab_title({"title": f"myapp developer · {kind} · owner 2"}), "myapp developer")

    def test_owner_requests_are_not_part_of_the_name(self):
        self.assertEqual(cmux_up.tab_title({"title": "myapp developer · owner 12"}), "myapp developer")

    def test_other_titles_are_kept(self):
        for title in ("myapp developer", "myapp developer · idle", "a · shell b", "myapp ·shell", "a · owner b"):
            self.assertEqual(cmux_up.tab_title({"title": title}), title)

    def test_no_title(self):
        self.assertEqual(cmux_up.tab_title({}), "")
        self.assertEqual(cmux_up.tab_title({"title": None}), "")

    def test_live_names_use_the_name_without_background_work(self):
        tab = {"ref": "surface:1", "type": "terminal", "title": "myapp developer · shell", "tty": "ttys001"}
        with mock.patch.object(cmux_up, "workspaces", return_value=[{"ref": "workspace:1", "surfaces": [tab]}]), \
                mock.patch.object(cmux_up, "claude_running", return_value=True), \
                mock.patch.object(cmux_up, "restore_record", return_value=(None, None)):
            self.assertEqual(cmux_up.live_local_names({}), {("title", "myapp developer"): "surface:1"})


class RemoteTabTitleTest(unittest.TestCase):
    """A run with every remote role attached renames only a tab whose own name is wrong."""

    def renames(self, title):
        folder = Path.home() / "workspaces" / "myapp"
        manifest = json.dumps({"project": "myapp", "sessions": [{"role": "developer", "machine": "host1"}]})
        listing = json.dumps([{"id": "abc-1", "path": "/home/agent/workspaces/myapp", "group": "myapp",
                               "title": "developer", "tool": "claude"}])

        def ssh(args, **_):
            out = (f"/home/agent/workspaces/myapp\0{manifest}" if "sessions.json" in args[-1]
                   else listing if "agent-deck list" in args[-1] else "")
            return subprocess.CompletedProcess(args, 0, out, "")

        calls = []
        tab = {"ref": "surface:1", "type": "terminal", "title": title, "tty": "ttys001"}
        ws = {"ref": "workspace:1", "title": "myapp", "surfaces": [tab]}
        with mock.patch.dict(cmux_up.os.environ, {"SOHOFFICE_REMOTE_USER": "agent"}), \
                mock.patch("remote_sessions.key_problem", return_value=None), \
                mock.patch("remote_sessions.connect_problem", return_value=None), \
                mock.patch.object(cmux_up, "live_local_names", return_value={}), \
                mock.patch.object(cmux_up, "tty_commands",
                                  return_value=["ssh -t agent@host1 bash -lc 'agent-deck session attach abc-1'"]), \
                mock.patch.object(cmux_up.subprocess, "run", side_effect=ssh), \
                redirect_stdout(io.StringIO()):
            ok = cmux_up.remote_machine("host1", [{"role": "developer", "machine": "host1"}], "myapp", folder,
                                        mock.Mock(dry_run=False), 10, lambda *a: calls.append(a),
                                        lambda *a: self.fail("opened a tab"), set(), {}, lambda: ws, {})
        self.assertTrue(ok)
        return calls

    def test_the_status_on_the_title_is_kept(self):
        for suffix in ("", " · idle", " · running", " · shell · owner 2", " · not running"):
            self.assertEqual(self.renames(f"myapp developer @host1{suffix}"), [])

    def test_another_title_is_renamed(self):
        for title in ("bash", "myapp developer · idle", None):
            self.assertEqual(self.renames(title), [("rename-tab", "--workspace", "workspace:1", "--surface",
                                                    "surface:1", "myapp developer @host1")])


if __name__ == "__main__":
    unittest.main()
