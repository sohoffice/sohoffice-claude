#!/usr/bin/env python3
"""Tests for gh-tickets-watch, run against a stub gh-tickets that answers from files.

Run: python3 gh-tickets/test-gh-tickets-watch.py
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "gh-tickets-watch"

STUB = textwrap.dedent("""\
    #!/usr/bin/env python3
    # Answers each call with the next file of $STUB_DIR/answers/<project>.*, keeping the last one.
    import os, sys
    from pathlib import Path
    project = sys.argv[sys.argv.index("--project") + 1].replace("/", "_")
    folder = Path(os.environ["STUB_DIR"])
    count_file = folder / f"{project}.count"
    count = int(count_file.read_text()) if count_file.exists() else 0
    count_file.write_text(str(count + 1))
    answers = sorted((folder / "answers").glob(project + ".*"))
    answer = answers[min(count, len(answers) - 1)].read_text()
    if answer.startswith("FAIL"):
        print(answer, file=sys.stderr)
        sys.exit(2)
    print(answer)
""")


def issue(number, status="Backlog"):
    return {"number": number, "title": f"Issue {number}", "url": f"https://github.com/o/r/issues/{number}",
            "repository": "o/r", "state": "open", "type": None, "status": status, "labels": ["harness"]}


class WatchTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        (self.dir / "answers").mkdir()
        stub = self.dir / "gh-tickets"
        stub.write_text(STUB)
        stub.chmod(0o755)
        self.env = dict(os.environ, GH_TICKETS=str(stub), STUB_DIR=str(self.dir),
                        GH_TICKETS_WATCH_DIR=str(self.dir / "pids"))

    def answers(self, project, *replies):
        for index, reply in enumerate(replies):
            text = reply if isinstance(reply, str) else json.dumps(reply)
            (self.dir / "answers" / f"{project.replace('/', '_')}.{index}").write_text(text)

    def watch(self, *args, **kwargs):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env=self.env, timeout=30, **kwargs)

    def start(self, *args):
        return subprocess.Popen([sys.executable, str(SCRIPT), *args], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=self.env)

    def test_found_at_once_prints_issues_and_exits_0(self):
        self.answers("o/1", [issue(7)])
        result = self.watch("--name", "t", "--", "--project", "o/1", "--label", "harness")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("o/r#7  Backlog  Issue 7", result.stdout)

    def test_waits_while_nothing_is_queued(self):
        self.answers("o/1", [], [], [issue(8, "Ready")])
        started = time.monotonic()
        result = self.watch("--every", "1", "--name", "t", "--", "--project", "o/1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("o/r#8  Ready", result.stdout)
        self.assertGreaterEqual(time.monotonic() - started, 2)
        self.assertEqual((self.dir / "o_1.count").read_text(), "3")

    def test_every_check_runs_and_issues_are_merged(self):
        self.answers("o/1", [issue(3)])
        self.answers("o/2", [issue(3), issue(4, "Ready")])
        result = self.watch("--name", "t", "--", "--project", "o/1", "--", "--project", "o/2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("o/r#3"), 1)
        self.assertIn("o/r#4", result.stdout)

    def test_a_failed_check_exits_2_with_the_error(self):
        self.answers("o/1", [])
        self.answers("o/2", "FAIL: cannot read project o/2")
        result = self.watch("--name", "t", "--", "--project", "o/1", "--", "--project", "o/2")
        self.assertEqual(result.returncode, 2)
        self.assertIn("check failed: --project o/2", result.stdout)
        self.assertIn("cannot read project o/2", result.stdout)

    def test_no_check_is_a_usage_error(self):
        result = self.watch("--name", "t")
        self.assertEqual(result.returncode, 2)
        self.assertIn("give at least one check", result.stderr)

    def test_a_new_watcher_replaces_the_old_one(self):
        self.answers("o/1", [])
        first = self.start("--every", "60", "--name", "t", "--", "--project", "o/1")
        for _ in range(50):
            if self.watch("--status", "--name", "t").returncode == 0:
                break
            time.sleep(0.1)
        status = self.watch("--status", "--name", "t")
        self.assertEqual(status.returncode, 0)
        self.assertIn(f"pid {first.pid}", status.stdout)

        second = self.start("--every", "60", "--name", "t", "--", "--project", "o/1")
        out, _ = first.communicate(timeout=10)
        self.assertEqual(first.returncode, 3)
        self.assertIn("replaced by a newer watcher", out)
        for _ in range(50):
            if f"pid {second.pid}" in self.watch("--status", "--name", "t").stdout:
                break
            time.sleep(0.1)
        self.assertIn(f"pid {second.pid}", self.watch("--status", "--name", "t").stdout)
        second.terminate()
        second.communicate(timeout=10)

    def test_status_without_a_watcher_exits_1(self):
        result = self.watch("--status", "--name", "none")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not running", result.stdout)

    def test_same_folder_name_elsewhere_is_another_watcher(self):
        self.answers("o/1", [])
        a, b = self.dir / "a" / "shared", self.dir / "b" / "shared"
        a.mkdir(parents=True)
        b.mkdir(parents=True)
        first = subprocess.Popen([sys.executable, str(SCRIPT), "--every", "60", "--", "--project", "o/1"],
                                 cwd=a, stdout=subprocess.PIPE, text=True, env=self.env)
        time.sleep(1)
        second = subprocess.Popen([sys.executable, str(SCRIPT), "--every", "60", "--", "--project", "o/1"],
                                  cwd=b, stdout=subprocess.PIPE, text=True, env=self.env)
        time.sleep(1)
        self.assertIsNone(first.poll())
        self.assertIsNone(second.poll())
        self.assertEqual(len(list((self.dir / "pids").glob("shared-*.pid"))), 2)
        for process in (first, second):
            process.terminate()
            process.communicate(timeout=10)

    def test_watchers_started_together_leave_one(self):
        self.answers("o/1", [])
        processes = [self.start("--every", "60", "--name", "t", "--", "--project", "o/1") for _ in range(4)]
        time.sleep(3)
        alive = [process for process in processes if process.poll() is None]
        self.assertEqual(len(alive), 1)
        self.assertIn(f"pid {alive[0].pid}", self.watch("--status", "--name", "t").stdout)
        for process in processes:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=10)

    def test_other_names_are_left_alone(self):
        self.answers("o/1", [])
        first = self.start("--every", "60", "--name", "a", "--", "--project", "o/1")
        time.sleep(1)
        self.answers("o/2", [issue(5)])
        self.assertEqual(self.watch("--name", "b", "--", "--project", "o/2").returncode, 0)
        self.assertIsNone(first.poll())
        first.terminate()
        first.communicate(timeout=10)


if __name__ == "__main__":
    unittest.main()
