#!/usr/bin/env python3
"""Tests for cmux-up.py's reading of tab titles.

Run: python3 -B scripts/test-cmux-up.py
"""

import importlib.machinery
import importlib.util
import sys
import unittest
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


if __name__ == "__main__":
    unittest.main()
