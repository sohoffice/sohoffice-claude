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
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import remote_sessions as remote  # noqa: E402
import deck_count  # noqa: E402  (remote_sessions puts its folder on the path)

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


class CountTest(unittest.TestCase):
    """The number of requests in front of a name in agent-deck's list, whose sessions are self.titles."""

    read_state = staticmethod(remote.read_state)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.titles, self.reads = {"m1": "developer @host1", "abc-1": "(2) developer"}, []
        for patch in (mock.patch.dict("os.environ", {"HOME": tmp.name}),
                      mock.patch.object(deck_count, "agent_deck", self.agent_deck),
                      mock.patch.object(remote, "remote_hints", side_effect=lambda *_: self.reads[0] and {}),
                      mock.patch.object(remote, "copy_hints"),
                      mock.patch.object(remote, "read_state", side_effect=lambda *_: self.reads[0])):
            patch.start()
            self.addCleanup(patch.stop)

    def agent_deck(self, verb, session_id, *args):
        if verb == "set":
            self.titles[session_id] = args[1]
        return {"title": self.titles[session_id]}

    def mirrored(self, *reads):
        """The mirror's name after each round of report_hints, given what read_state answers in each; None for a
        machine that cannot be reached."""
        self.reads, names = list(reads), []

        class Stop:
            is_set = staticmethod(lambda: not self.reads)

            @staticmethod
            def wait(_):
                self.reads.pop(0)
                names.append(self.titles["m1"])
        remote.report_hints("agent@host1", "abc-1", "m1", Stop)
        return names

    def read(self, state, owner=0, reply=None, stamp="s"):
        return state, owner, reply, {"/t.jsonl": (stamp, owner, "", None)}

    def test_a_mirror_follows_its_session(self):
        self.assertEqual(
            self.mirrored(self.read("idle", 3, "r1"), self.read("running"), self.read("waiting", 1, "r2"),
                          self.read("idle", 0, "r3")),
            ["(3) developer @host1", "developer @host1", "(1) developer @host1", "developer @host1"])

    def test_what_cannot_be_read_leaves_the_name(self):
        self.titles["m1"] = "(3) developer @host1"
        no_transcript = ("idle", 0, None, {})
        self.assertEqual(self.mirrored(None, self.read("offline"), self.read("idle", stamp=None), no_transcript),
                         ["(3) developer @host1"] * 4)

    def test_a_transcript_that_cannot_be_read_is_not_one_without_requests(self):
        """With the real reader, run here."""
        with tempfile.TemporaryDirectory() as tmp:
            there, empty, denied = (Path(tmp) / n for n in ("there.jsonl", "empty.jsonl", "denied.jsonl"))
            there.write_text(json.dumps({"type": "assistant", "uuid": "u1", "message": {"content": [
                {"type": "text", "text": "### Actions required from you\n\n1. Merge\n"}]}}) + "\n")
            empty.write_text("")
            denied.write_text(there.read_text())
            denied.chmod(0)
            for path, count in ((there, 1), (empty, 0), (denied, None), (Path(tmp) / "none.jsonl", None), (None, None)):
                with self.subTest(path=path), mock.patch.object(remote, "read_state", self.read_state), \
                        mock.patch.object(remote, "deck_read",
                                          return_value=("idle", path and str(path), ["developer"], None, 0)):
                    self.assertEqual(remote.request_count(remote.HERE, "abc-1", {})[0], count)

    def test_a_conversation_whose_reply_leaves_nothing_has_the_number_in_the_name(self):
        """As orchestrator-continue leaves a session when it is stuck (#188), or cleared it and could not send its next
        work (#170)."""
        asked = {"type": "assistant", "uuid": "u1", "message": {"content": [
            {"type": "text", "text": "### Actions required from you\n\n1. Merge\n2. Run\n"}]}}
        cleared = {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}}
        done = {"type": "assistant", "uuid": "u2", "message": {"content": [{"type": "text", "text": "Merged."}]}}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.jsonl"
            for entry, number, want in ((cleared, 1, 1), (cleared, 0, 0), (done, 1, 1), (done, 0, 0), (asked, 1, 2)):
                path.write_text(json.dumps(entry) + "\n")
                with self.subTest(want=want), mock.patch.object(
                        remote, "deck_read", return_value=("idle", str(path), ["developer"], None, number)):
                    _, owner, reply, _ = self.read_state(remote.HERE, "abc-1", {})
                    self.assertEqual((owner, bool(reply)), (want, bool(want) or entry is done))
            path.write_text(json.dumps(cleared) + "\n")
            with mock.patch.object(remote, "deck_read", return_value=("idle", str(path), ["developer"], None, 1)), \
                    mock.patch.object(remote, "read_state", self.read_state):
                _, _, reply, _ = self.read_state(remote.HERE, "abc-1", {})
                remote.clear_count("agent@host1", "abc-1", reply)  # cleared from the sidebar
                self.assertEqual(remote.request_count("-", "abc-1", {})[0], 0)

    def test_requests_cleared_from_cmux_stay_off_the_mirror_until_a_new_reply(self):
        remote.clear_count("agent@host1", "abc-1", "r1")
        self.assertEqual(self.mirrored(self.read("idle", 3, "r1"), self.read("idle", 2, "r2")),
                         ["developer @host1", "(2) developer @host1"])
        self.assertEqual(self.titles["abc-1"], "(2) developer")  # The one on the other machine has its own hook.

    def test_requests_cleared_from_cmux_go_off_a_session_here(self):
        self.reads = [self.read("idle", 2, "r1")]
        self.assertTrue(remote.clear_count(remote.HERE, "abc-1", "r1"))
        self.assertEqual(self.titles["abc-1"], "developer")

    def test_clearing_is_tried_again_when_the_session_cannot_be_read(self):
        self.reads = [self.read("idle", stamp=None)]
        self.assertFalse(remote.clear_count(remote.HERE, "abc-1", "r1"))
        self.assertEqual(self.titles["abc-1"], "(2) developer")

    def test_a_reply_that_comes_while_the_last_one_is_cleared_keeps_its_requests(self):
        """The hook puts the new reply's number on after report_status has read the old one, before it clears."""
        self.titles["abc-1"], self.reads = "(3) developer", [self.read("idle", 3, "r1")]

        def show_status(state, owner, reply, badge):
            badge["cleared"] = "r1"
            self.titles["abc-1"], self.reads = "(2) developer", [self.read("idle", 2, "r2")]
        rounds = iter((False, False, True))
        with mock.patch.object(remote, "show_status", show_status):
            remote.report_status(remote.HERE, "abc-1", mock.Mock(is_set=lambda: next(rounds)))
        self.assertEqual(self.titles["abc-1"], "(2) developer")

    def test_clearing_waits_for_the_hook(self):
        self.reads, done = [self.read("idle", 2, "r1")], threading.Event()
        clearing = threading.Thread(target=lambda: (remote.clear_count(remote.HERE, "abc-1", "r1"), done.set()))
        with deck_count.alone("abc-1"):
            clearing.start()
            self.assertFalse(done.wait(0.2))
            self.assertEqual(self.titles["abc-1"], "(2) developer")
        clearing.join(5)
        self.assertEqual(self.titles["abc-1"], "developer")

    def test_a_tab_records_what_was_cleared_on_it_and_knows_it_when_reopened(self):
        self.reads, given = [self.read("idle", 2, "r1")], []

        def show_status(state, owner, reply, badge):
            given.append(badge.get("cleared"))
            badge["cleared"] = "r1"

        def once():
            rounds = iter((False, False, True))
            return mock.Mock(is_set=lambda: next(rounds))
        with mock.patch.object(remote, "show_status", show_status):
            for _ in range(2):
                remote.report_status(remote.HERE, "abc-1", once())
        self.assertEqual((given, self.titles["abc-1"]), ([None, "r1"], "developer"))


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

    def run_main(self, label, *args, listed=()):
        """listed: the titles of the sessions agent-deck has in the folder."""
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
                if cmd[0] == "list":
                    return json.dumps([{"id": t, "title": t, "path": str(folder), "group": "demo"} for t in listed])
                return json.dumps({"id": "t1"})

            def mirror(tag, title, dest, remote_id, folder, group, existing, dry_run):
                mirrored.append(title)
                self.mirror_of[title] = existing.get(title, {}).get("id")
                return True
            self.mirror_of = {}
            with mock.patch.object(deck_up, "deck", deck), \
                    mock.patch.dict(deck_up.os.environ, {"XDG_STATE_HOME": tmp, "HOME": tmp}), \
                    mock.patch.object(deck_up, "this_machine", return_value=label), \
                    mock.patch.object(deck_up, "stand_up", stand_up), \
                    mock.patch.object(deck_up, "mirror", mirror), \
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

    def test_a_mirror_named_with_its_requests_is_found(self):
        self.run_main(None, listed=["(3) developer @host1"])
        self.assertEqual(self.mirror_of, {"developer @host1": "(3) developer @host1", "designer @host2": None})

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
