#!/usr/bin/env python3
"""Checks which conversation deck-up.py resumes and the role prompt it gives, with a stub agent-deck and a temporary home; nothing is started.

Run: python3 scripts/test-deck-up.py
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OLD, NEW, NEWEST = (f"{n:08x}-0000-4000-8000-000000000000" for n in (1, 2, 3))

# The stub answers list and show from $STUB_STATE and logs every call to $STUB_LOG, one JSON array a line.
STUB = r'''#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["STUB_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
state = json.load(open(os.environ["STUB_STATE"]))
if args[:2] == ["list", "--json"]:
    print(json.dumps(state["sessions"]))
elif args[:3] == ["session", "show", "--json"]:
    print(json.dumps(next(s for s in state["sessions"] if s["id"] == args[3])))
elif args[:1] == ["launch"] or args[:2] == ["session", "start"]:
    sid = "launched-id" if args[0] == "launch" else args[2]
    # At its group's cap, agent-deck queues the session, and still exits 0.
    print(json.dumps({"id": sid, **({"status": "queued", "max_concurrent": state["cap"]} if "cap" in state else {})}))
'''


class DeckUpTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.folder = self.tmp / "work" / "demo"
        (self.folder / ".claude").mkdir(parents=True)
        (self.folder / ".claude" / "sessions.json").write_text(json.dumps(
            {"project": "demo", "sessions": [{"role": "orchestrator", "skills": ["orchestrator"]}]}))
        self.transcripts = self.home / ".claude" / "projects" / re.sub(r"[^a-zA-Z0-9]", "-", str(self.folder))
        self.transcripts.mkdir(parents=True)
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "agent-deck").write_text(STUB)
        (bin_dir / "agent-deck").chmod(0o755)
        self.state, self.log = self.tmp / "state.json", self.tmp / "calls.log"
        self.env = {**os.environ, "HOME": str(self.home), "PATH": f"{bin_dir}:{os.environ['PATH']}",
                    "XDG_CONFIG_HOME": str(self.tmp / "config"), "XDG_STATE_HOME": str(self.tmp / "state"),
                    "SOHOFFICE_MACHINE": "", "STUB_STATE": str(self.state), "STUB_LOG": str(self.log)}

    def conversation(self, conversation, title, age, *replies):
        """A transcript titled `title`, last written `age` seconds ago, with these replies."""
        f = self.transcripts / f"{conversation}.jsonl"
        entries = [{"type": "assistant", "timestamp": "2027-01-01T04:19:30.123Z",
                    "message": {"content": [{"type": "text", "text": reply}]}} for reply in replies]
        entries.append({"type": "custom-title", "customTitle": title})
        f.write_text("".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in entries))
        os.utime(f, (time.time() - age,) * 2)

    def record(self, name, conversation):
        """What role-context records when a session named `name` starts, clears, resumes or compacts."""
        f = self.home / ".local/state/sohoffice-claude/conversations" / self.transcripts.name / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(conversation + "\n")

    def deck_session(self, stored, running=False, title="orchestrator", group="demo"):
        """agent-deck's record of the role's session, which resumes `stored` when started."""
        self.state.write_text(json.dumps({"sessions": [{
            "id": "s1", "title": title, "group": group, "path": str(self.folder), "tool": "claude",
            "claude_session_id": stored, "auto_mode": True, "extra_args": [], "tmux_session": "agentdeck_s1",
            "tmux_binary": "true" if running else "false", "instructions_files": []}]}))

    def at_cap(self, cap):
        self.state.write_text(json.dumps({**json.loads(self.state.read_text()), "cap": cap}))

    def run_deck_up(self, *args, code=0):
        self.log.write_text("")
        out = subprocess.run([sys.executable, str(HERE / "deck-up.py"), *args, str(self.folder)], env=self.env,
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, code, out.stderr)
        self.err = out.stderr
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return out.stdout, [c for c in calls if c[:2] in (["session", "start"], ["launch", str(self.folder)])
                            or c[:4] in (["session", "set", "s1", "claude-session-id"], ["session", "set", "s1", "title"])]

    def test_stopped_session_starts_on_the_recorded_conversation(self):
        # After a /clear, agent-deck still names the old conversation, and a wrong resume made the old one newest.
        self.conversation(OLD, "orchestrator", 10)
        self.conversation(NEW, "orchestrator", 600)
        self.record("orchestrator", NEW)
        self.deck_session(OLD)
        out, calls = self.run_deck_up()
        self.assertEqual(calls, [["session", "set", "s1", "claude-session-id", NEW], ["session", "start", "s1", "--json"]])
        self.assertIn(f"started on conversation {NEW}, not agent-deck's {OLD}", out)

    def test_tells_which_conversation_each_start_is_on(self):
        self.env["TZ"] = "Asia/Taipei"
        self.conversation(NEW, "orchestrator", 600, "Older", "▸ Reading\n\n## Executive summary\n\n**#12 is merged.** Next.")
        self.record("orchestrator", NEW)
        line = f"{'':13} last active 01-01 12:19: #12 is merged.\n"
        self.deck_session(NEW)
        self.assertEqual(self.run_deck_up()[0].split("\n", 1)[1],
                         f"orchestrator: started on conversation {NEW} (s1)\n{line}")
        out = self.run_deck_up("--dry-run")[0]
        self.assertIn(f"orchestrator: conversation {NEW}\n", out)
        self.assertIn(line, out)
        self.deck_session(NEW, running=True)
        self.assertIn(f"orchestrator: already running on conversation {NEW} (s1)\n{line}", self.run_deck_up()[0])
        unsaid = "00000003-0000-4000-8000-000000000000"
        self.record("orchestrator", unsaid)  # Cleared, with no message yet.
        self.assertEqual(self.run_deck_up()[0].split("\n", 1)[1],
                         f"orchestrator: already running on conversation {unsaid} (s1)\n")
        self.record("orchestrator", NEW)
        self.state.write_text(json.dumps({"sessions": []}))
        self.assertEqual(self.run_deck_up()[0], f"orchestrator: resumed conversation {NEW} (launched-id)\n{line}")

    def test_a_conversation_its_session_left_still_counts_as_the_roles(self):
        # As before role-context marked it: the newest is resumed when the record's has no transcript yet.
        self.conversation(OLD, "orchestrator", 600)
        self.conversation(NEW, "orchestrator（01-01 12:19 前）", 10)
        self.state.write_text(json.dumps({"sessions": []}))
        self.assertIn(NEW, " ".join(self.run_deck_up()[1][0]))

    def test_dry_run_lists_the_switch(self):
        self.conversation(NEW, "orchestrator", 600)
        self.record("orchestrator", NEW)
        self.deck_session(OLD)
        out, calls = self.run_deck_up("--dry-run")
        self.assertEqual(calls, [])
        self.assertIn(f"agent-deck session set s1 claude-session-id {NEW}", out)
        self.assertIn("agent-deck session start s1", out)

    def test_recorded_conversation_already_stored(self):
        self.conversation(NEW, "orchestrator", 600)
        self.record("orchestrator", NEW)
        self.deck_session(NEW)
        _, calls = self.run_deck_up()
        self.assertEqual(calls, [["session", "start", "s1", "--json"]])

    def test_no_record_keeps_agent_decks_conversation(self):
        self.conversation(NEWEST, "orchestrator", 10)
        self.deck_session(OLD)
        _, calls = self.run_deck_up()
        self.assertEqual(calls, [["session", "start", "s1", "--json"]])

    def test_record_of_a_deleted_transcript_is_ignored(self):
        self.record("orchestrator", NEW)
        self.deck_session(OLD)
        _, calls = self.run_deck_up()
        self.assertEqual(calls, [["session", "start", "s1", "--json"]])

    def test_latest_record_of_the_roles_names_wins(self):
        # The same role run by the Claude Sessions extension ("demo orchestrator"), and later by agent-deck.
        self.conversation(NEW, "orchestrator", 600)
        self.conversation(NEWEST, "demo orchestrator", 10)
        self.record("demo orchestrator", NEWEST)
        self.record("orchestrator", NEW)
        self.deck_session(OLD)
        _, calls = self.run_deck_up()
        self.assertEqual(calls[0], ["session", "set", "s1", "claude-session-id", NEW])

    def test_running_session_is_left_alone(self):
        self.conversation(NEW, "orchestrator", 600)
        self.record("orchestrator", NEW)
        self.deck_session(OLD, running=True)
        out, calls = self.run_deck_up()
        self.assertEqual(calls, [])
        self.assertIn("already running", out)

    def test_a_running_session_named_with_its_requests_is_left_alone(self):
        self.deck_session(OLD, running=True, title="(3) orchestrator")
        out, calls = self.run_deck_up()
        self.assertEqual(calls, [], out)

    def test_a_stopped_session_named_with_its_requests_starts_under_its_own_name(self):
        # Its claude, restarted from agent-deck itself, took the number into its own name and record.
        self.conversation(NEW, "(3) orchestrator", 600)
        self.record("orchestrator", OLD)
        self.record("%283%29 orchestrator", NEW)
        self.deck_session(NEW, title="(3) orchestrator")
        _, calls = self.run_deck_up()
        self.assertEqual(calls, [["session", "set", "s1", "title", "orchestrator"], ["session", "start", "s1", "--json"]])

    def test_launch_resumes_a_conversation_named_with_its_requests(self):
        self.conversation(NEW, "(3) orchestrator", 600)
        self.state.write_text(json.dumps({"sessions": []}))
        _, calls = self.run_deck_up()
        self.assertIn(NEW, " ".join(calls[0]))

    def test_launch_resumes_the_recorded_conversation_over_the_newest(self):
        self.conversation(OLD, "orchestrator", 10)
        self.conversation(NEW, "orchestrator", 600)
        self.record("orchestrator", NEW)
        self.state.write_text(json.dumps({"sessions": []}))
        _, calls = self.run_deck_up()
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][calls[0].index("--resume-session") + 1], NEW)

    def test_launch_without_a_record_resumes_the_newest(self):
        self.conversation(OLD, "orchestrator", 600)
        self.conversation(NEW, "orchestrator", 10)
        self.state.write_text(json.dumps({"sessions": []}))
        _, calls = self.run_deck_up()
        self.assertEqual(calls[0][calls[0].index("--resume-session") + 1], NEW)

    def test_a_session_queued_at_the_groups_cap_is_no_success(self):
        queued = ("orchestrator: queued, not started ({}); group my team is at its cap of 1 running sessions: raise it "
                  "with `agent-deck group update 'my team' --max-concurrent <N>`, then run again\n")
        self.deck_session(OLD, group="my team")
        self.at_cap(1)
        out, calls = self.run_deck_up(code=1)
        self.assertEqual(self.err, queued.format("s1"))
        self.assertNotIn("started", out)
        self.assertEqual(calls, [["session", "start", "s1", "--json"]])  # The cap is the user's: never raised here.

    def test_a_launch_queued_at_the_groups_cap_is_no_success(self):
        self.state.write_text(json.dumps({"sessions": []}))
        self.at_cap(2)
        out, _ = self.run_deck_up(code=1)
        self.assertEqual(out, "")
        self.assertIn("orchestrator: queued, not started (launched-id); group demo is at its cap of 2 ", self.err)

    def test_a_session_that_starts_is_reported(self):
        self.deck_session(OLD)
        out, _ = self.run_deck_up()
        self.assertEqual((out.splitlines()[-1], self.err), (f"orchestrator: started on conversation {OLD} (s1)", ""))
        self.state.write_text(json.dumps({"sessions": []}))
        out, _ = self.run_deck_up()
        self.assertEqual((out, self.err), ("orchestrator: launched (launched-id)\n", ""))

    def launched_prompts(self, *specs):
        """The role prompt each declared session is launched with, by role."""
        (self.folder / ".claude" / "sessions.json").write_text(json.dumps({"project": "demo", "sessions": specs}))
        self.state.write_text(json.dumps({"sessions": []}))
        _, calls = self.run_deck_up()
        return {c[c.index("-t") + 1]: Path(c[c.index("--instructions-file") + 1]).read_text() for c in calls}

    def test_a_session_without_skills_is_told_to_follow_claude_md(self):
        prompt = "You are the editor of the demo project. Follow the project CLAUDE.md, which defines your role.\n"
        for skills in ({}, {"skills": []}, {"skill": ""}):
            self.assertEqual(self.launched_prompts({"role": "editor", **skills}), {"editor": prompt})

    def test_a_session_with_skills_is_told_to_invoke_them(self):
        start = ("You are the {} of the demo project{}. At session start, and whenever their content is no longer in "
                 "your context (for example after a compaction), follow the project CLAUDE.md and invoke the harness "
                 "skill, which defines your role")
        self.assertEqual(
            self.launched_prompts({"role": "a", "skill": "harness"},
                                  {"role": "b", "description": "owning tools", "skills": ["harness", "way-of-working"]}),
            {"a": start.format("a", "") + ".\n",
             "b": start.format("b", ", owning tools") + ", and the way-of-working skill.\n"})

    def test_a_session_without_a_role_is_skipped(self):
        self.assertEqual(self.launched_prompts({"skills": ["harness"]}), {})


if __name__ == "__main__":
    unittest.main()
