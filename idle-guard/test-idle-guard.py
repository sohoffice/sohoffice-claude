#!/usr/bin/env python3
"""Tests for idle-guard and its installer.

Run: python3 -B idle-guard/test-idle-guard.py
"""

import json
import os
import stat
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOOK = HERE / "idle-guard"
INSTALL = HERE / "install.sh"
HOUR = 3600


def stamp(ago):
    t = datetime.fromtimestamp(time.time() - ago, timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def reply(ago, model="claude-opus-5-5", sidechain=False, ttl="1h", read=150_000, write=10_000):
    usage = {"input_tokens": 2, "cache_creation_input_tokens": write, "cache_read_input_tokens": read,
             "cache_creation": {"ephemeral_1h_input_tokens": write if ttl == "1h" else 0,
                                "ephemeral_5m_input_tokens": write if ttl == "5m" else 0}}
    return {"type": "assistant", "isSidechain": sidechain, "timestamp": stamp(ago),
            "message": {"model": model, "usage": usage, "content": [{"type": "text", "text": "ok"}]}}


def synthetic(ago):
    """An assistant row Claude Code writes itself, as for an API error or "No response requested."."""
    usage = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}
    return {"type": "assistant", "isSidechain": False, "timestamp": stamp(ago),
            "message": {"model": "<synthetic>", "usage": usage, "content": [{"type": "text", "text": "API Error"}]}}


def compacted(ago):
    meta = {"trigger": "auto", "preTokens": 160_002, "postTokens": 26_966}
    return {"type": "system", "subtype": "compact_boundary", "isSidechain": False, "timestamp": stamp(ago),
            "compactMetadata": meta}


def queued(ago):
    """The rows Claude Code writes when a prompt goes through its queue, as one sent over Remote Control does."""
    return [{"type": "queue-operation", "operation": op, "timestamp": stamp(ago)} for op in ("enqueue", "dequeue")]


class Home:
    """A throwaway HOME holding one conversation's transcript."""

    def __init__(self, rows=()):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name)
        (self.path / ".claude").mkdir()
        self.transcript = self.path / "conversation.jsonl"
        self.write(rows)

    def write(self, rows):
        self.transcript.write_text("".join(json.dumps(r) + "\n" for r in rows))

    @property
    def state(self):
        return self.path / ".local" / "state" / "sohoffice-claude" / "idle-guard" / "s1"

    def env(self, bridge=False):
        env = {**os.environ, "HOME": str(self.path)}
        env.pop("CLAUDE_CODE_BRIDGE_SESSION_ID", None)  # set when the tests run in a session with Remote Control
        return {**env, "CLAUDE_CODE_BRIDGE_SESSION_ID": "session_1"} if bridge else env

    def run(self, prompt="go on", raw=None, bridge=False, **extra):
        event = {"session_id": "s1", "transcript_path": str(self.transcript), "cwd": str(self.path),
                 "hook_event_name": "UserPromptSubmit", "prompt": prompt, **extra}
        stdin = raw if raw is not None else json.dumps(event)
        return subprocess.run(["/usr/bin/python3", str(HOOK)], input=stdin, capture_output=True, text=True,
                              env=self.env(bridge), check=False)


class HookTest(unittest.TestCase):
    def home(self, rows):
        home = Home(rows)
        self.addCleanup(home.dir.cleanup)
        return home

    def blocked(self, r):
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def test_first_prompt_after_an_hour_is_blocked_with_the_size_and_cost(self):
        home = self.home([reply(HOUR + 125 * 60)])
        out = self.blocked(home.run())
        self.assertEqual(out["decision"], "block")
        self.assertIn("已閒置 3 小時 5 分", out["reason"])
        self.assertIn("約 160,002 詞元", out["reason"])
        self.assertIn("US$1.28", out["reason"])  # 160,002 tokens at Opus 5.5's 1-hour write price, $8 / MTok
        self.assertIn("/clear", out["reason"])

    def test_a_prompt_within_the_hour_goes_through(self):
        home = self.home([reply(HOUR - 60)])
        self.assertIsNone(self.blocked(home.run()))
        self.assertFalse(home.state.exists())

    def test_the_next_prompt_within_ten_minutes_goes_through_once(self):
        home = self.home([reply(2 * HOUR)])
        self.assertIsNotNone(self.blocked(home.run()))
        self.assertIsNone(self.blocked(home.run("anything else")))
        self.assertFalse(home.state.exists())
        self.assertIsNotNone(self.blocked(home.run()))  # still idle: no reply came in between

    def test_a_prompt_after_the_ten_minutes_is_blocked_again(self):
        home = self.home([reply(2 * HOUR)])
        home.state.parent.mkdir(parents=True)
        home.state.write_text(f"{time.time() - 601}\n")
        self.assertIsNotNone(self.blocked(home.run()))

    def test_prompts_claude_code_makes_go_through(self):
        home = self.home([reply(2 * HOUR)])
        for prompt in ("<task-notification>\n<task-id>b1</task-id>", '<scheduled-task name="check" fired="x">',
                       "Another Claude session sent a message: <cross-session-message from=\"x\">",
                       "Another Claude session sent a message while you were working:",
                       "The coordinator sent a message while you were working:",
                       "[SYSTEM NOTIFICATION - NOT USER INPUT] This is an automated event",
                       "Your claude.ai usage limit has reset. Continue.", '<wake reason="mention">'):
            self.assertIsNone(self.blocked(home.run(prompt)), prompt)
        self.assertFalse(home.state.exists())

    def test_prompts_scripts_type_go_through(self):
        home = self.home([reply(2 * HOUR)])
        for prompt in ("[session-watchdog] Your subagent has been silent for 20 minutes",
                       "[orchestrator-checkin] The reviewer run b1 has finished",
                       "[orchestrator-continue] Next: plan #42",
                       "[agent-deck from:3fa9c1d2] Please review PR #7"):
            self.assertIsNone(self.blocked(home.run(prompt)), prompt)
        self.assertFalse(home.state.exists())

    def test_bracketed_text_the_owner_types_is_still_blocked(self):
        for prompt in ("[x] done, go on", "[todo] write the tests", "[WIP] keep going", "[Orchestrator-checkin] hi",
                       "Re [session-watchdog]: why?", "[agent-deck from:] hi"):
            home = self.home([reply(2 * HOUR)])
            self.assertIsNotNone(self.blocked(home.run(prompt)), prompt)

    def test_a_prompt_sent_over_remote_control_goes_through(self):
        home = self.home([reply(2 * HOUR), *queued(0.4)])
        self.assertIsNone(self.blocked(home.run(bridge=True)))
        self.assertFalse(home.state.exists())

    def test_a_prompt_sent_over_remote_control_goes_through_when_its_queue_rows_reach_the_file_late(self):
        home = self.home([reply(2 * HOUR)])
        rows = "".join(json.dumps(r) + "\n" for r in queued(0))

        def flush():
            with home.transcript.open("a") as f:
                f.write(rows)

        timer = threading.Timer(0.4, flush)  # well after the hook's first read
        timer.start()
        self.addCleanup(timer.join)
        self.assertIsNone(self.blocked(home.run(bridge=True)))
        self.assertFalse(home.state.exists())

    def test_a_prompt_typed_here_is_still_blocked_while_remote_control_is_connected(self):
        for rows in ([reply(2 * HOUR)], [*queued(2 * HOUR + 60), reply(2 * HOUR)], [reply(2 * HOUR), *queued(60)]):
            self.assertIsNotNone(self.blocked(self.home(rows).run(bridge=True)), rows)

    def test_a_queued_prompt_is_still_blocked_without_remote_control(self):
        self.assertIsNotNone(self.blocked(self.home([reply(2 * HOUR), *queued(0.4)]).run()))

    def test_slash_and_shell_commands_go_through(self):
        home = self.home([reply(2 * HOUR)])
        for prompt in ("/clear", "/compact", " /model opus", "!ls"):
            self.assertIsNone(self.blocked(home.run(prompt)), prompt)

    def test_a_subagent_goes_through(self):
        home = self.home([reply(2 * HOUR)])
        self.assertIsNone(self.blocked(home.run(agent_id="a1")))

    def test_a_new_conversation_goes_through(self):
        home = self.home([{"type": "user", "timestamp": stamp(2 * HOUR), "message": {"content": "hi"}}])
        self.assertIsNone(self.blocked(home.run()))
        home.transcript.unlink()
        self.assertIsNone(self.blocked(home.run()))

    def test_a_subagent_reply_does_not_count_as_the_conversation_s(self):
        home = self.home([reply(2 * HOUR), reply(60, sidechain=True)])
        self.assertIsNotNone(self.blocked(home.run()))

    def test_the_last_reply_counts(self):
        home = self.home([reply(3 * HOUR), reply(60)])
        self.assertIsNone(self.blocked(home.run()))

    def test_claude_code_s_own_assistant_rows_are_not_replies(self):
        home = self.home([reply(90 * 60), synthetic(30 * 60)])
        reason = self.blocked(home.run())["reason"]
        self.assertIn("已閒置 1 小時 30 分", reason)
        self.assertIn("約 160,002 詞元", reason)

    def test_a_conversation_with_no_reply_since_a_compaction_goes_through(self):
        for ago in (60, 2 * HOUR):
            home = self.home([reply(3 * HOUR), compacted(ago)])
            self.assertIsNone(self.blocked(home.run()), ago)
            self.assertFalse(home.state.exists())
        home = self.home([reply(3 * HOUR), compacted(2 * HOUR), synthetic(HOUR)])
        self.assertIsNone(self.blocked(home.run()))  # Claude Code's own row is not a reply
        home = self.home([reply(3 * HOUR), compacted(2 * HOUR), reply(3 * HOUR)])
        self.assertIsNone(self.blocked(home.run()))  # a reply kept from before, written after the compaction's row

    def test_a_reply_after_a_compaction_counts_as_before(self):
        home = self.home([reply(4 * HOUR), compacted(3 * HOUR), reply(2 * HOUR, read=50_000)])
        reason = self.blocked(home.run())["reason"]
        self.assertIn("已閒置 2 小時 0 分", reason)
        self.assertIn("約 60,002 詞元", reason)
        home = self.home([reply(3 * HOUR), compacted(2 * HOUR), reply(30)])
        self.assertIsNone(self.blocked(home.run()))

    def test_a_five_minute_cache_and_an_unknown_model_are_priced_as_they_are(self):
        home = self.home([reply(2 * HOUR, ttl="5m", read=0, write=100_000)])
        self.assertIn("US$0.50", self.blocked(home.run())["reason"])  # 100,002 tokens x $4 x 1.25
        home = self.home([reply(2 * HOUR, model="claude-next-9")])
        reason = self.blocked(home.run())["reason"]
        self.assertIn("約 160,002 詞元要重新寫入快取。", reason)
        self.assertNotIn("US$", reason)

    def test_errors_never_block(self):
        home = self.home([reply(2 * HOUR)])
        r = home.run(raw="not json")
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("idle-guard:", r.stderr)
        home.transcript.write_text("not json\n")
        self.assertIsNone(self.blocked(home.run()))

    def test_output_fits_the_hook_limit(self):
        home = self.home([reply(2 * HOUR)])
        self.assertLess(len(home.run().stdout), 10_000)


class InstallTest(unittest.TestCase):
    def test_registers_once_and_keeps_the_rest(self):
        home = Home()
        self.addCleanup(home.dir.cleanup)
        settings = home.path / ".claude" / "settings.json"
        other = {"hooks": [{"type": "command", "command": "/usr/bin/python3 /x/background-status/hook.py"}]}
        settings.write_text(json.dumps({"language": "Traditional Chinese",
                                        "hooks": {"UserPromptSubmit": [other], "Stop": [other]}}))
        settings.chmod(0o600)
        for _ in range(2):
            r = subprocess.run([str(INSTALL)], capture_output=True, text=True, env=home.env(), check=False)
            self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(settings.read_text())
        self.assertEqual(data["language"], "Traditional Chinese")
        self.assertEqual(data["hooks"]["Stop"], [other])
        groups = data["hooks"]["UserPromptSubmit"]
        self.assertEqual(groups[0], other)
        ours = [h["command"] for g in groups for h in g["hooks"] if "idle-guard/idle-guard" in h["command"]]
        self.assertEqual(len(ours), 1)
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o600)
        r = subprocess.run(ours[0], shell=True, input=json.dumps({"prompt": "x"}), capture_output=True, text=True,
                           env=home.env(), check=False)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))


if __name__ == "__main__":
    unittest.main()
