#!/usr/bin/env python3
"""Tests for session-watchdog.

Run: python3 -B session-watchdog/test-session-watchdog.py
"""

import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
loader = SourceFileLoader("session_watchdog", str(HERE / "session-watchdog"))
watchdog = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
loader.exec_module(watchdog)

AGENT = "a7e5e10182df0aa3c"
WAITING = 'Agent "verifier" is waiting on its own background work'
FINISHED = 'Agent "verifier" finished'
NOW = dt.datetime.now(dt.timezone.utc)


def at(ago):
    """The time `ago` minutes before now, as a transcript writes it."""
    return (NOW - dt.timedelta(minutes=ago)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def notification(task, summary, status="completed", event=""):
    return (f"<task-notification>\n<task-id>{task}</task-id>\n"
            + (f"<status>{status}</status>\n" if status else "")
            + f"<summary>{summary}</summary>\n"
            + (f"<event>{event}</event>\n" if event else "") + "</task-notification>")


def result(ago, **fields):
    return {"type": "user", "timestamp": at(ago), "toolUseResult": fields}


def told(ago, *args, **kwargs):
    return {"type": "user", "timestamp": at(ago), "message": {"content": notification(*args, **kwargs)}}


def queued(ago, *args, operation="enqueue", **kwargs):
    return {"type": "queue-operation", "operation": operation, "timestamp": at(ago),
            "content": notification(*args, **kwargs)}


def said(ago):
    return {"type": "assistant", "timestamp": at(ago), "message": {"stop_reason": "end_turn", "content": []}}


def launched(ago):
    return result(ago, status="async_launched", agentId=AGENT)


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.transcript = self.dir / "conversation.jsonl"
        self.agent = self.dir / "conversation" / "subagents" / f"agent-{AGENT}.jsonl"
        self.agent.parent.mkdir(parents=True)
        self.session = {"id": "s1", "title": "orchestrator", "tool": "claude", "status": "idle",
                        "transcript_path": str(self.transcript)}

    def write(self, path, rows, ago):
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        when = NOW.timestamp() - ago * 60
        os.utime(path, (when, when))

    def stalls(self, parent, agent, silent=60):
        self.write(self.transcript, parent, 0)
        self.write(self.agent, agent, silent)
        with mock.patch.object(watchdog, "claude_process", return_value=None):
            return [key for key, _, _ in
                    watchdog.find_stalls(self.session, dt.timedelta(minutes=20), None)]


class FinishedSubagents(Case):
    def waiting(self, *agent):
        return self.stalls([launched(90), queued(60, AGENT, WAITING)], agent)

    def test_not_reported_once_its_background_commands_ended(self):
        self.assertEqual(self.waiting(
            result(80, backgroundTaskId="b1"), result(79, backgroundTaskId="b2"),
            told(62, "b1", "done"), told(61, "b2", "done", status="failed"), said(60.5)), [])

    def test_reported_while_a_background_command_runs(self):
        self.assertEqual(self.waiting(
            result(80, backgroundTaskId="b1"), result(79, backgroundTaskId="b2"),
            told(61, "b1", "done"), said(60.5)), [AGENT])

    def test_reported_when_it_got_stuck_after_its_last_command_ended(self):
        self.assertEqual(self.waiting(
            result(80, backgroundTaskId="b1"), said(60.5), told(59, "b1", "done")), [AGENT])

    def test_a_queued_notice_counts_as_the_end_of_a_command(self):
        text = notification("b1", "done")
        self.assertEqual(self.waiting(
            result(80, backgroundTaskId="b1"),
            {"type": "attachment", "timestamp": at(61),
             "attachment": {"type": "queued_command", "prompt": text}}, said(60.5)), [])

    def test_a_command_it_stopped_itself_has_ended(self):
        self.assertEqual(self.waiting(
            result(80, backgroundTaskId="b1"),
            result(61, message="Successfully stopped task: b1 (x)", task_id="b1", task_type="local_bash"),
            said(60.5)), [])

    def test_a_monitor_ends_at_its_time_limit(self):
        def monitor(minutes, persistent=False):
            return self.waiting(result(80, taskId="m1", timeoutMs=minutes * 60000, persistent=persistent),
                                said(60.5))
        self.assertEqual(monitor(30), [])
        self.assertEqual(monitor(120), [AGENT])
        self.assertEqual(monitor(30, persistent=True), [AGENT])

    def test_a_monitor_event_is_not_its_end_but_its_expiry_is(self):
        monitor = result(80, taskId="m1", timeoutMs=120 * 60000, persistent=False)
        self.assertEqual(self.waiting(
            monitor, told(61, "m1", "Monitor event", status=None, event="tick"), said(60.5)), [AGENT])
        self.assertEqual(self.waiting(
            monitor, told(61, "m1", "Monitor event", status=None,
                          event="[Monitor expired after 15m with no events delivered.]"), said(60.5)), [])

    def test_a_subagent_of_its_own_is_background_work(self):
        child = "a8ae14f4949b2a688"
        start = result(80, status="async_launched", agentId=child)
        self.assertEqual(self.waiting(start, told(61, child, WAITING), said(60.5)), [AGENT])
        self.assertEqual(self.waiting(start, told(61, child, FINISHED), said(60.5)), [])

    def test_reported_when_it_never_reported(self):
        self.assertEqual(self.stalls([launched(90)], [said(60)]), [AGENT])
        self.assertEqual(self.stalls(
            [launched(90), queued(80, AGENT, WAITING), result(70, resumedAgentId=AGENT)], [said(60)]), [AGENT])

    def test_reported_when_it_was_being_resumed_and_did_nothing(self):
        self.assertEqual(self.stalls(
            [launched(90), queued(60, AGENT, 'Agent "verifier" is being resumed')], [said(60.5)]), [AGENT])

    def test_not_reported_after_the_session_stopped_it(self):
        stop = result(50, message=f"Successfully stopped task: {AGENT} (x)", task_id=AGENT,
                      task_type="local_agent")
        rows = [launched(90), queued(60, AGENT, WAITING), stop]
        busy = [result(80, backgroundTaskId="b1"), said(60.5)]
        self.assertEqual(self.stalls(rows, busy), [])
        # The report queued before the stop, delivered after it.
        self.assertEqual(self.stalls(rows + [queued(49, AGENT, WAITING, operation="remove"),
                                             told(49, AGENT, WAITING)], busy), [])
        self.assertEqual(self.stalls(rows + [result(45, resumedAgentId=AGENT)], busy, silent=40), [AGENT])

    def test_late_delivery_does_not_hide_work_done_since_the_report(self):
        self.assertEqual(self.stalls(
            [launched(90), queued(60, AGENT, WAITING), told(50, AGENT, WAITING)],
            [result(80, backgroundTaskId="b1"), said(60.5), told(55, "b1", "done")], silent=55), [AGENT])


class HalfWrittenRecord(Case):
    def setUp(self):
        super().setUp()
        self.sent = []
        self.records = self.dir / "sessions"
        self.records.mkdir()
        projects = self.dir / "projects" / "-work"
        (projects / "now" / "subagents").mkdir(parents=True)
        self.write(projects / "now.jsonl", [launched(90)], 0)
        self.write(projects / "now" / "subagents" / f"agent-{AGENT}.jsonl", [said(60)], 60)
        self.write(self.transcript, [], 0)  # the conversation before /clear, which agent-deck names
        self.whole = json.dumps({"sessionId": "now", "cwd": "/work", "status": "idle"})
        for name, value in {
                "CLAUDE_SESSIONS": str(self.records), "CLAUDE_PROJECTS": str(self.dir / "projects"),
                "STATE_DIR": str(self.dir), "STATE_FILE": str(self.dir / "state.json"),
                "claude_process": lambda _: "42",
                "send": lambda _, message: (self.sent.append(message) or True, "")}.items():
            patch = mock.patch.object(watchdog, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def state(self):
        return json.loads((self.dir / "state.json").read_text())

    def run_once(self, record, *args, sleep=lambda _: None):
        (self.records / "42.json").write_text(record)
        listed = mock.Mock(returncode=0, stdout=json.dumps([self.session]))
        out = io.StringIO()
        with mock.patch.object(watchdog.subprocess, "run", return_value=listed), \
                mock.patch.object(watchdog.time, "sleep", side_effect=sleep), \
                mock.patch("sys.argv", ["session-watchdog", *args]), contextlib.redirect_stdout(out):
            watchdog.main()
        return out.getvalue()

    def test_one_notice_for_a_silence_with_a_half_written_record_between(self):
        self.run_once(self.whole)
        self.assertEqual(len(self.sent), 1)
        state = self.state()
        self.assertIn("skipped orchestrator", self.run_once(self.whole[:20]))
        self.assertEqual(self.state(), state)
        self.run_once(self.whole)
        self.assertEqual(len(self.sent), 1)

    def test_a_record_that_becomes_whole_is_used(self):
        self.run_once("", sleep=lambda _: (self.records / "42.json").write_text(self.whole))
        self.assertEqual(len(self.sent), 1)

    def test_a_session_is_picked_by_its_name_with_or_without_its_requests(self):
        for listed, asked, sent in (("(3) orchestrator", "orchestrator", 1), ("orchestrator", "(3) orchestrator", 1),
                                    ("(3) orchestrator", "s1", 1), ("(3) orchestrator", "developer", 0)):
            with self.subTest(listed=listed, asked=asked):
                self.sent.clear()
                (self.dir / "state.json").unlink(missing_ok=True)
                self.session["title"] = listed
                self.run_once(self.whole, "--session", asked)
                self.assertEqual(len(self.sent), sent)

    def test_one_notice_when_a_run_does_not_see_the_session_at_all(self):
        self.run_once(self.whole)
        self.session["status"] = "error"
        self.run_once(self.whole)
        self.session["status"] = "idle"
        self.run_once(self.whole)
        self.assertEqual(len(self.sent), 1)

    def test_a_notice_is_kept_from_when_its_silence_was_last_seen(self):
        old, recent = ((NOW - dt.timedelta(days=d)).isoformat() for d in (8, 1))
        state = {"s1:gone": [old, old], "s1:main": [old, recent]}
        self.assertEqual(set(watchdog.remembered(state, NOW)), {"s1:main"})

    def test_seeing_a_silence_again_renews_its_notice(self):
        self.run_once(self.whole)
        old = (NOW - dt.timedelta(days=6)).isoformat()
        (self.dir / "state.json").write_text(json.dumps({k: [v[0], old] for k, v in self.state().items()}))
        self.run_once(self.whole)
        (_, seen), = self.state().values()
        self.assertGreater(seen, old)
        self.assertEqual(len(self.sent), 1)

    def test_a_notice_of_an_earlier_version_still_counts(self):
        self.run_once(self.whole)
        (self.dir / "state.json").write_text(json.dumps({k: v[0] for k, v in self.state().items()}))
        self.run_once(self.whole)
        self.assertEqual(len(self.sent), 1)


if __name__ == "__main__":
    unittest.main()
