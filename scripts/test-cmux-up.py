#!/usr/bin/env python3
"""Tests for cmux-up.py's reading of tab titles, its keeping of a remote tab's title, and its tabs for roles that run
in this machine's agent-deck. Nothing is started and no tab is touched.

Run: python3 -B scripts/test-cmux-up.py
"""

import importlib.machinery
import importlib.util
import io
import json
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
loader = importlib.machinery.SourceFileLoader("cmux_up", str(HERE / "cmux-up.py"))
cmux_up = importlib.util.module_from_spec(importlib.util.spec_from_loader("cmux_up", loader))
loader.exec_module(cmux_up)
import sessions_manifest  # noqa: E402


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


class Output(io.StringIO):
    def reconfigure(self, **_):
        pass


class ProgressTest(unittest.TestCase):
    """The line that tells a conversation from the role's others."""

    def test_what_a_reply_is_about(self):
        for reply, line in (
                ("▸ 讀程式\n\n細節。\n\n---\n\n## 執行摘要\n\n**#488 已合併。** 接著做 #438。", "#488 已合併。"),
                ("Done.\n\n---\n\n**Executive summary**\n\nReleased v1.2.3 today. More.", "Released v1.2.3 today."),
                ("▸ Reading\n\ntext\n\n▸ #12 sign-in: running `just test`\n", "#12 sign-in: running just test"),
                ("Ready\nand waiting", "Ready"), ("x" * 200, "x" * 119 + "…")):
            self.assertEqual(sessions_manifest.progress(reply), line)


class AgentDeckTest(unittest.TestCase):
    """main() on a project with the role "developer", on stubs of cmux, agent-deck, ps and tmux."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        (self.folder / ".claude").mkdir()
        self.manifest()
        self.deck = []  # What agent-deck lists; a session's "tmux_binary" says whether it is alive.
        self.ttys = {}  # The command lines on each tab's tty.
        self.surfaces = [self.tab("surface:1", "zsh", "-zsh")]
        self.calls, self.deck_up, self.on_deck_up = [], [], lambda: 0

    def manifest(self, **fields):
        (self.folder / ".claude" / "sessions.json").write_text(json.dumps(
            {"project": "myapp", "sessions": [{"role": "developer"}], **fields}))

    def session(self, sid="abc-1", running=True, **fields):
        return {"id": sid, "title": "developer", "path": str(self.folder), "tool": "claude", "tmux_session": sid,
                "tmux_binary": "true" if running else "false", **fields}

    def tab(self, ref, title, *commands):
        self.ttys[ref] = list(commands)
        return {"ref": ref, "type": "terminal", "title": title, "tty": ref}

    def attached(self, ref="surface:2", title="myapp developer @agent-deck · idle"):
        return self.tab(ref, title, "python3 /x/remote_sessions.py attach - abc-1", "agent-deck session attach abc-1")

    def cmux(self, *args, check=True):
        if args[:2] == ("--json", "tree"):
            return json.dumps({"windows": [{"workspaces": [
                {"ref": "workspace:1", "title": "myapp", "panes": [{"surfaces": self.surfaces}]}]
                if self.surfaces else []}]})
        if args[:2] == ("surface", "resume"):
            return "{}"
        if args[0] == "read-screen":
            return "⏵⏵"
        self.calls.append(args)
        if args[0] == "new-surface":
            return f"OK surface:{9 if '--command' in args else 8} workspace:1"
        return ""

    def run_command(self, args, **_):
        code, out = 0, ""
        if args[0] == "ps":
            lines = self.ttys[args[2]]
            out = "\n".join(lines if args[-1] == "args=" else [line.split()[0] for line in lines])
        elif args[:2] == ["agent-deck", "list"]:
            out = json.dumps(self.deck)
        elif args[0] == sys.executable:
            self.deck_up.append(args[2:])
            code = self.on_deck_up()
        elif "has-session" in args:
            code = 0 if args[0] == "true" else 1
        else:
            self.fail(f"ran {args}")
        return subprocess.CompletedProcess(args, code, out, "")

    def up(self, *options, recorded=None, history=()):
        """The exit status of a run, the cmux commands that change something but for the order of tabs, and what it
        printed."""
        self.calls.clear()
        out = Output()
        with mock.patch.object(cmux_up, "cmux", self.cmux), \
                mock.patch.object(cmux_up.subprocess, "run", self.run_command), \
                mock.patch.object(cmux_up.shutil, "which", return_value="/bin/x"), \
                mock.patch.object(cmux_up.time, "sleep"), \
                mock.patch.object(cmux_up, "this_machine", return_value=None), \
                mock.patch.object(cmux_up, "transcripts",
                                  return_value=[self.folder / f"{c}.jsonl" for c in history]), \
                mock.patch.object(cmux_up, "recorded_conversation",
                                  side_effect=lambda *_, resumable=True:
                                  recorded if recorded in history or not resumable else None), \
                mock.patch.object(cmux_up, "last_active", side_effect=lambda _, c: f"about {c}"), \
                mock.patch.object(cmux_up, "latest_conversation", return_value=None), \
                mock.patch.object(sys, "argv", ["cmux-up.py", *options, str(self.folder)]), \
                redirect_stdout(out), redirect_stderr(out), self.assertRaises(SystemExit) as end:
            cmux_up.main()
        return end.exception.code, [c for c in self.calls if c[0] != "reorder-surface"], out.getvalue()

    def test_a_session_whose_name_starts_with_its_requests_is_the_roles(self):
        self.deck = [self.session(title="(3) developer")]
        self.surfaces.append(self.attached(title="myapp developer @agent-deck · idle · owner 3"))
        code, calls, out = self.up()
        self.assertEqual((code, calls), (0, []), out)

    def test_a_tab_reopens_on_the_recorded_conversation_and_says_which(self):
        # cmux missed a /clear: it still has the conversation before it.
        self.surfaces = [self.tab("surface:1", "myapp developer", "-zsh")]
        for recorded, resumed in (("new", "new"), (None, "old")):
            with self.subTest(recorded=recorded), \
                    mock.patch.object(cmux_up, "restore_record", return_value=("old", ["--name", "myapp developer"])):
                code, calls, out = self.up(recorded=recorded, history=["old", "new"])
                self.assertEqual(code, 0, out)
                self.assertIn(f"claude --resume {resumed} ", self.opened(calls)[0])
                self.assertIn(f"developer: restarted conversation {resumed} (surface:9)\n{'':10} about {resumed}\n", out)

    def test_a_running_tab_says_which_conversation_it_is_on(self):
        self.surfaces = [self.tab("surface:1", "myapp developer", "claude --name x")]
        wanted = cmux_up.claude_args("myapp", {"role": "developer", "skills": []})
        with mock.patch.object(cmux_up, "restore_record", return_value=("old", wanted)):
            code, calls, out = self.up(recorded="new", history=["old"])  # Cleared: "new" has no transcript yet.
        self.assertEqual((code, calls), (0, []), out)
        self.assertEqual(out, f"developer: already running on conversation new (surface:1)\n{'':10} about new\n")

    def opened(self, calls):
        """The command of each tab opened."""
        return [c[c.index("--command") + 1] for c in calls if c[0] == "new-surface" and "--command" in c]

    def steps(self, calls):
        """What each command opens or closes."""
        return [(c[0], "claude" if "--command" in c else c[c.index("--surface") + 1] if "--surface" in c else "shell")
                for c in calls]

    def test_the_only_tab_is_reopened_behind_a_spare_one(self):
        reopened = [("close-surface", "surface:1"), ("new-surface", "claude")]
        for command, options in (("-zsh", ()), ("claude --name x", ("--restart",))):  # Ended; other arguments.
            for others, expected in (
                    ([], [("new-surface", "shell"), *reopened, ("close-surface", "surface:8")]),
                    ([self.tab("surface:2", "zsh", "-zsh")], reopened)):
                with self.subTest(command=command, others=others):
                    self.surfaces = [self.tab("surface:1", "myapp developer", command), *others]
                    code, calls, out = self.up(*options, recorded="c", history=["c"])
                    self.assertEqual((code, self.steps(calls)), (0, expected), out)

    def test_a_running_session_gets_a_tab_that_attaches(self):
        self.deck = [self.session()]
        code, calls, _ = self.up()
        self.assertEqual(code, 0)
        [command] = self.opened(calls)
        self.assertTrue(command.endswith("remote_sessions.py attach - abc-1"), command)
        self.assertEqual(calls[1:], [("rename-tab", "--workspace", "workspace:1", "--surface", "surface:9",
                                      "myapp developer @agent-deck")])

    def test_an_attached_tab_is_left_alone(self):
        self.deck = [self.session()]
        self.surfaces.append(self.attached())
        self.assertEqual(self.up()[:2], (0, []))

    def test_a_tab_whose_attach_ended_is_replaced(self):
        self.deck = [self.session()]
        self.surfaces = [self.tab("surface:2", "myapp developer @agent-deck · stopped",
                                  "python3 /x/remote_sessions.py attach - abc-1")]
        code, calls, _ = self.up()
        self.assertEqual((code, [c[0] for c in calls]), (0, ["new-surface", "rename-tab", "close-surface"]))
        self.assertIn("surface:2", calls[-1])

    def test_the_tab_its_claude_ran_in_before_is_closed(self):
        self.deck = [self.session()]
        self.surfaces.append(self.tab("surface:3", "myapp developer", "-zsh"))
        code, calls, _ = self.up()
        self.assertEqual((code, [c[0] for c in calls]), (0, ["new-surface", "rename-tab", "close-surface"]))
        self.assertIn("surface:3", calls[-1])

    def test_other_records_start_claude_in_a_tab_as_before(self):
        for deck in ([], [self.session(running=False, status="error")], [self.session(path="/elsewhere")],
                     [self.session(tool="shell")], [self.session(archived=True)], [self.session(title="tester")]):
            with self.subTest(deck=deck):
                self.deck = deck
                code, calls, _ = self.up()
                self.assertEqual(code, 0)
                self.assertTrue(self.opened(calls)[0].startswith("claude --name 'myapp developer'"))
        self.assertEqual(self.deck_up, [])

    def test_a_claude_in_both_places_is_reported(self):
        self.deck = [self.session()]
        self.surfaces.append(self.tab("surface:3", "myapp developer · shell", "claude --resume x"))
        code, calls, out = self.up()
        self.assertEqual((code, calls), (1, []))
        self.assertIn("surface:3", out)
        self.assertIn("abc-1", out)

    def test_two_running_sessions_are_reported(self):
        self.deck = [self.session(), self.session("abc-2")]
        code, calls, out = self.up()
        self.assertEqual((code, calls), (1, []))
        self.assertIn("abc-1, abc-2", out)

    def test_the_launcher_field_starts_the_session_first(self):
        self.manifest(launcher="agent-deck")
        self.deck = [self.session(running=False)]

        def start():
            self.deck = [self.session()]
            return 0
        self.on_deck_up = start
        code, calls, _ = self.up()
        self.assertEqual((code, self.deck_up), (0, [[str(self.folder)]]))
        self.assertIn("attach - abc-1", self.opened(calls)[0])

    def test_the_launcher_field_leaves_a_running_session_out_of_the_start(self):
        self.manifest(launcher="agent-deck")
        for other in ([], [self.session("old", running=False)], [self.session("old", running=False, group="b")]):
            with self.subTest(other=other):
                self.deck, self.deck_up = [self.session(), *other], []
                code, calls, _ = self.up()
                self.assertEqual((code, self.deck_up), (0, [["--skip", "developer", str(self.folder)]]))
                self.assertIn("attach - abc-1", self.opened(calls)[0])

    def test_the_launcher_field_mirrors_a_project_with_remote_roles_only(self):
        self.manifest(launcher="agent-deck", sessions=[{"role": "developer", "machine": "host1"}])
        with mock.patch.object(cmux_up, "remote_machine", return_value=False) as remote:
            self.up()
        self.assertEqual(self.deck_up, [[str(self.folder)]])
        remote.assert_called_once()

    def test_a_workspace_that_closed_meanwhile_is_created_again(self):
        self.manifest(launcher="agent-deck")
        self.surfaces = [self.attached()]

        def start():
            self.deck, self.surfaces = [self.session()], []
            return 0
        self.on_deck_up = start
        code, calls, _ = self.up()
        self.assertEqual((code, calls[0][:2]), (0, ("workspace", "create")))

    def test_the_launcher_field_never_starts_claude_in_a_tab(self):
        self.manifest(launcher="agent-deck")
        self.deck = [self.session(running=False, status="queued")]
        self.assertEqual(self.up()[:2], (1, []))

    def test_the_launcher_field_leaves_a_claude_in_a_tab_running(self):
        self.manifest(launcher="agent-deck")
        self.surfaces.append(self.tab("surface:3", "myapp developer", "claude --resume x"))
        self.assertEqual(self.up()[:2], (1, []))
        self.assertEqual(self.deck_up, [["--skip", "developer", str(self.folder)]])

    def test_a_dry_run_starts_nothing(self):
        self.manifest(launcher="agent-deck")
        self.assertEqual(self.up("-n")[:2], (0, []))
        self.assertEqual(self.deck_up, [["-n", str(self.folder)]])

    def test_an_unknown_launcher_is_refused(self):
        self.manifest(launcher="cmux")
        code, calls, _ = self.up()
        self.assertIn('"launcher" is \'cmux\'', code)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
