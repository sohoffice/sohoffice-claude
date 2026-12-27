#!/usr/bin/env python3
"""Tests of the mirrors of sessions on another machine: remote_sessions.py's copying and reattaching, and the
agent-deck commands deck-up.py stands a mirror up with. Nothing connects and nothing is started.

Run: python3 -B scripts/test-mirror.py
"""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import remote_sessions as remote  # noqa: E402

loader = importlib.machinery.SourceFileLoader("deck_up", str(HERE / "deck-up.py"))
deck_up = importlib.util.module_from_spec(importlib.util.spec_from_loader("deck_up", loader))
loader.exec_module(deck_up)

WAITING = {"status": "Waiting on you", "headline": "1. Merge the PR"}


class CopyHintsTest(unittest.TestCase):
    """The mirror's session has self.now as its annotations; the stub of annotate edits them as agent-deck does."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now, self.fail = {}, False
        for patch in (mock.patch.object(remote, "annotate", self.annotate),
                      mock.patch.object(remote.Path, "home", return_value=Path(tmp.name))):
            patch.start()
            self.addCleanup(patch.stop)

    def annotate(self, own_id, *args):
        self.assertEqual(own_id, "m1")
        if args and self.fail:
            raise subprocess.CalledProcessError(1, "agent-deck")
        for flag, value in zip(args[::2], args[1::2]):
            if flag == "--unset":
                self.now.pop(value)
            else:
                key, _, text = value.partition("=")
                self.now[key] = text
        return dict(self.now)

    def test_the_values_follow_the_session(self):
        for hints in (WAITING, {"status": "In flight"}, WAITING, {}):
            remote.copy_hints("m1", hints)
            self.assertEqual(self.now, hints)

    def test_other_annotations_are_not_copied(self):
        remote.copy_hints("m1", {**WAITING, "owner": "x"})
        self.assertEqual(self.now, WAITING)

    def test_a_value_someone_else_set_is_left_alone(self):
        self.now = {"status": "blocked", "color": "red"}
        remote.copy_hints("m1", WAITING)
        self.assertEqual(self.now, {"status": "blocked", "color": "red", "headline": WAITING["headline"]})
        remote.copy_hints("m1", {})
        self.assertEqual(self.now, {"status": "blocked", "color": "red"})

    def test_a_value_changed_by_someone_else_later_is_left_alone(self):
        remote.copy_hints("m1", WAITING)
        self.now["headline"] = "mine"
        remote.copy_hints("m1", {})
        self.assertEqual(self.now, {"headline": "mine"})

    def test_a_failed_edit_leaves_the_shown_value_known(self):
        remote.copy_hints("m1", WAITING)
        self.fail = True
        with self.assertRaises(subprocess.CalledProcessError):
            remote.copy_hints("m1", {"status": "In flight"})
        self.fail = False
        remote.copy_hints("m1", {})
        self.assertEqual(self.now, {})


class RemoteHintsTest(unittest.TestCase):
    def hints(self, out, code=0):
        done = None if out is None else subprocess.CompletedProcess([], code, out, "")
        with mock.patch.object(remote, "shared_read", return_value=done):
            return remote.remote_hints("agent@host1", "abc-1")

    def test_read(self):
        self.assertEqual(self.hints(json.dumps({"success": True, "hints": WAITING})), WAITING)
        self.assertEqual(self.hints(json.dumps({"success": True})), {})

    def test_a_session_that_is_gone_has_none(self):
        self.assertEqual(self.hints(json.dumps({"success": False, "code": "NOT_FOUND"}), 2), {})

    def test_no_answer_is_not_an_empty_answer(self):
        for out in (None, "", "bash: agent-deck: command not found", "[]", '{"success": false, "code": "OTHER"}'):
            self.assertIsNone(self.hints(out, 255), out)


class MirrorLoopTest(unittest.TestCase):
    def waits(self, *attaches, problem=None):
        """The seconds waited after each attach, given as (exit status, seconds it lasted)."""
        clock, waits, todo = [0], [], list(attaches)

        def run(args, **_):
            if args[0] == "ssh":
                self.assertIn("BatchMode=yes", args)
                status, seconds = todo.pop(0)
                clock[0] += seconds
                return subprocess.CompletedProcess(args, status)
            return subprocess.CompletedProcess(args, 0)

        def sleep(seconds):
            waits.append(seconds)
            if len(waits) == len(attaches):
                raise KeyboardInterrupt
        with mock.patch.object(remote.subprocess, "run", run), mock.patch.object(remote.time, "sleep", sleep), \
                mock.patch.object(remote.time, "monotonic", lambda: clock[0]), \
                mock.patch.object(remote, "key_problem", return_value=problem), \
                contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            remote.mirror_loop("agent@host1", "abc-1")
        self.assertEqual(len(todo), len(attaches) if problem else 0)
        return waits

    def test_it_attaches_again_whatever_ended_it(self):
        self.assertEqual(self.waits((255, 1), (0, 1), (1, 1), (-9, 1), (255, 1), (255, 1)), [5, 10, 20, 40, 60, 60])

    def test_an_attach_that_lasted_starts_the_wait_anew(self):
        self.assertEqual(self.waits((255, 1), (255, 1), (255, 3600), (255, 1)), [5, 10, 5, 10])

    def test_a_key_problem_never_connects(self):
        self.assertEqual(self.waits((0, 0), (0, 0), problem="the Claude key"), [5, 10])


class StandUpMirrorTest(unittest.TestCase):
    FOLDER = Path("/work/demo")

    def mirror(self, current=None, alive=False, dry_run=False, remote_id="abc-1", start=()):
        """(whether mirror succeeded, the agent-deck commands it ran, what it printed)."""
        calls, out = [], io.StringIO()

        def deck(*args):
            calls.append(list(args))
            return json.dumps({"id": "m1", **dict(start if args[:2] == ("session", "start") else ())})
        existing = {"developer @host1": current} if current else {}
        with mock.patch.object(deck_up, "deck", deck), mock.patch.object(deck_up, "alive", return_value=alive), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            ok = deck_up.mirror("developer:", "developer @host1", "agent@host1", remote_id, self.FOLDER, "demo",
                                existing, dry_run)
        return ok, calls, out.getvalue()

    def session(self, remote_id="abc-1", tool="shell"):
        return {"id": "m1", "tool": tool, "command": self.command(remote_id)}

    def command(self, remote_id="abc-1", own_id="m1"):
        return "exec " + shlex.join(["python3", str(HERE / "remote_sessions.py"), "mirror", "agent@host1", remote_id,
                                     own_id])

    def test_a_new_one_is_a_shell_session_before_it_starts(self):
        ok, calls, _ = self.mirror()
        self.assertTrue(ok)
        self.assertEqual(calls, [
            ["add", "/work/demo", "-t", "developer @host1", "-g", "demo", "--no-parent", "--json"],
            ["session", "set", "m1", "command", self.command()],
            ["session", "set", "m1", "tool", "shell"], ["session", "start", "m1", "--json"]])

    def test_a_running_one_is_left_alone(self):
        self.assertEqual(self.mirror(self.session(), alive=True), (True, [], "developer: already mirrored (m1)\n"))

    def test_a_stopped_one_is_started(self):
        _, calls, _ = self.mirror(self.session())
        self.assertEqual(calls[-1], ["session", "start", "m1", "--json"])
        self.assertNotIn("add", [c[0] for c in calls])

    def test_one_queued_at_the_groups_cap_is_no_success(self):
        queued = {"status": "queued", "max_concurrent": 1}
        for current in (None, self.session()):
            ok, calls, out = self.mirror(current, start=queued)
            self.assertFalse(ok)
            self.assertEqual(out, "developer: queued, not started (m1); group demo is at its cap of 1 running "
                             "sessions: raise it with `agent-deck group update demo --max-concurrent <N>`, then run "
                             "again\n")
            self.assertNotIn("group", [c[0] for c in calls])

    def test_one_that_starts_is_reported_as_mirrored(self):
        ok, _, out = self.mirror()
        self.assertEqual((ok, out), (True, "developer: mirrored (m1)\n"))

    def test_one_of_another_remote_session_is_restarted_on_this_one(self):
        _, calls, _ = self.mirror(self.session("old-1"), alive=True)
        self.assertEqual(calls, [["session", "set", "m1", "command", self.command()],
                                 ["session", "set", "m1", "tool", "shell"], ["session", "restart", "--force", "m1", "--json"]])

    def test_another_session_with_the_title_is_left_alone(self):
        ok, calls, out = self.mirror({"id": "x1", "tool": "claude", "command": "claude"}, alive=True)
        self.assertEqual((ok, calls), (False, []))
        self.assertIn("not mirrored; session x1", out)

    def test_one_run_from_a_path_with_a_space_is_known(self):
        session = {**self.session(), "command": self.command().replace(str(HERE), "'/tmp/my checkout/scripts")
                   .replace("remote_sessions.py", "remote_sessions.py'")}
        self.assertIn("remote_sessions.py' mirror", session["command"])
        ok, calls, _ = self.mirror(session)
        self.assertTrue(ok)
        self.assertEqual(calls[-1], ["session", "start", "m1", "--json"])

    def test_dry_run_only_prints(self):
        ok, calls, out = self.mirror(dry_run=True)
        self.assertEqual((ok, calls), (True, []))
        self.assertEqual(len(out.splitlines()), 4)


class MainTest(unittest.TestCase):
    """deck-up.py on a project with one role on host1 and one on host2."""

    def run_main(self, label, *args):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "demo"
            (folder / ".claude").mkdir(parents=True)
            (folder / ".claude" / "sessions.json").write_text(json.dumps({"project": "demo", "sessions": [
                {"role": "developer", "machine": "host1"}, {"role": "designer", "machine": "host2"}, {"role": "tester"}]}))
            stood_up, mirrored, out = [], [], io.StringIO()

            def stand_up(machine, mspecs, project, folder, dry_run, width, running_here, skip):
                self.running_here = running_here
                stood_up.append((machine, [s["role"] for s in mspecs], skip))
                return machine == "host1", project, f"agent@{machine}", {s["role"]: "abc-1" for s in mspecs
                                                                          if s["role"] not in skip}
            def deck(*cmd):
                return "[]" if cmd[0] == "list" else json.dumps({"id": "t1"})
            with mock.patch.object(deck_up, "deck", deck), \
                    mock.patch.dict(deck_up.os.environ, {"XDG_STATE_HOME": tmp, "HOME": tmp}), \
                    mock.patch.object(deck_up, "this_machine", return_value=label), \
                    mock.patch.object(deck_up, "stand_up", stand_up), \
                    mock.patch.object(deck_up, "mirror", lambda tag, title, *_: mirrored.append(title) or True), \
                    mock.patch.object(sys, "argv", ["deck-up.py", *args, str(folder)]), \
                    mock.patch.object(sys, "stdout", mock.Mock(wraps=out, write=out.write, reconfigure=lambda **_: None)), \
                    self.assertRaises(SystemExit) as end:
                deck_up.main()
        return stood_up, mirrored, end.exception.code, out.getvalue()

    def test_a_machine_with_no_label_mirrors_each_role_elsewhere(self):
        stood_up, mirrored, code, _ = self.run_main(None)
        self.assertEqual(stood_up, [("host1", ["developer"], []), ("host2", ["designer"], [])])
        self.assertEqual(mirrored, ["developer @host1", "designer @host2"])
        self.assertEqual(code, 1)  # host2 failed.

    def test_a_skipped_role_is_not_mirrored(self):
        stood_up, mirrored, _, _ = self.run_main(None, "--skip", "developer")
        self.assertEqual(stood_up[0], ("host1", ["developer"], ["developer"]))
        self.assertEqual(mirrored, ["designer @host2"])

    def test_a_role_this_run_starts_here_counts_as_running_here(self):
        """The other machine's sessions.json may still place it there."""
        self.run_main(None)
        self.assertIsNotNone(self.running_here("tester"))
        self.assertIsNone(self.running_here("developer"))

    def test_a_machine_with_a_label_never_connects(self):
        stood_up, mirrored, code, out = self.run_main("host1", "--skip", "developer")
        self.assertEqual((stood_up, mirrored, code), ([], [], 0))
        self.assertIn("designer: runs on host2; skipped on this machine", out)


if __name__ == "__main__":
    unittest.main()
