#!/usr/bin/env python3
"""Tests for orchestrator-continue, run against a stub cmux and a stand-in claude process.

Run: python3 orchestrator-continue/test-orchestrator-continue.py
"""

import datetime
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "orchestrator-continue"

# Installed as cmux, agent-deck and fleet-status. Logs each call but `session show` to $STUB_DIR/calls.jsonl, and acts
# on flag files in $STUB_DIR: `draft` makes the /clear fail, as both refuse it over a draft; the /clear moves the
# session record to the conversation "after-clear" unless `no-clear` exists, or deletes the record if `record-gone`
# exists; `clear-times-out` makes it fail after it took (or, with `no-clear`, without taking), `dialog-open` makes it
# see a dialog after submitting it, and `slow-check` makes it take a minute to report it took, as agent-deck does with
# Claude Code 2.1.355 (#97); `send-fails` makes a send fail, after writing a message to the new conversation if
# `send-delivers` exists; `hand-clear` makes a refused /clear be followed by one the human sends; `refusals` holds how
# many sends agent-deck refuses before it types anything, with `send-delivers` after someone else used the new
# conversation; `ask-fails` makes the next attempt to tell the human fail, `ask-down` every one while it exists, and
# with `taken-over` someone uses the session's conversation just then; `garbled` makes agent-deck's result for a
# /clear unreadable; `substate` holds what agent-deck sees. As agent-deck, the /clear prints the JSON result of
# `session command --json`, with a `code` only on a failure. `mismatch` makes agent-deck type the /clear and not
# submit it, as under the dark-ansi theme (#157). As tmux, it lists the pids in $STUB_PANE_PID as the agent-deck
# session's panes, shows the file `screen` (the cursor, then the screen), and an Enter moves the session record.
STUB = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    from pathlib import Path
    stub = Path(os.environ["STUB_DIR"])
    args = sys.argv[1:]
    if args[:2] == ["session", "show"]:
        sub = (stub / "substate").read_text().strip() if (stub / "substate").exists() else "idle-at-empty-prompt"
        print(json.dumps({"substate": sub, "tmux_session": "agentdeck_deck-1"}))
        sys.exit(0)
    if args[:1] == ["list-panes"]:
        assert args[args.index("-t") + 1] == "=agentdeck_deck-1", args
        for i, pid in enumerate(os.environ["STUB_PANE_PID"].split()):
            print(pid, f"%{i}")
        sys.exit(0)
    if args[:1] == ["display-message"]:
        print((stub / "screen").read_text())
        sys.exit(0)
    stdin = sys.stdin.read() if "-" in args else ""
    with open(stub / "calls.jsonl", "a") as f:
        f.write(json.dumps({"tool": Path(sys.argv[0]).name, "args": args, "stdin": stdin}) + "\\n")
    deck = args[:2] == ["session", "command"]
    def result(**fields):
        if deck:
            print("not JSON" if (stub / "garbled").exists() else json.dumps(fields))
    def fail(why, code=None, steps=()):
        result(ok=False, kind="clear", code=code, steps=list(steps))
        print(why, file=sys.stderr)
        sys.exit(1)
    if deck and (stub / "mismatch").exists():
        fail("composer does not hold exactly the typed command", "type_mismatch",
             ["preflight: composer empty, idle", "typed \\"/clear \\""])
    if args[:1] == ["send"] and args[-1] == "/clear\\\\n" or deck or args[:1] == ["send-keys"]:
        if (stub / "draft").exists():
            if (stub / "hand-clear").exists():
                record = Path(os.environ["STUB_RECORD"])
                record.write_text(json.dumps({**json.loads(record.read_text()), "sessionId": "cleared-by-hand"}))
            fail("the agent prompt holds text someone is typing, so nothing was sent", "composer_draft",
                 ["preflight: the composer holds text"])
        record = Path(os.environ["STUB_RECORD"])
        if (stub / "record-gone").exists():
            record.unlink()
        elif not (stub / "no-clear").exists():
            record.write_text(json.dumps({**json.loads(record.read_text()), "sessionId": "after-clear"}))
        submitted = ["preflight: composer empty, idle", "typed \\"/clear \\"", "submitted"]
        if (stub / "slow-check").exists():
            import time; time.sleep(60)
        if (stub / "clear-times-out").exists():
            fail("submitted, outcome not seen in time", "verify_timeout", submitted)
        if (stub / "dialog-open").exists():
            fail("a dialog is open and the command echo is not visible", "dialog_open", submitted)
        result(ok=True, kind="clear", after="cleared")
    elif args[0] in ("notify", "--ask"):
        if (stub / "ask-down").exists():
            fail("Socket closed before reply")
        if (stub / "ask-fails").exists():
            (stub / "ask-fails").unlink()
            if (stub / "taken-over").exists():
                current = json.loads(Path(os.environ["STUB_RECORD"]).read_text())["sessionId"]
                with open(Path(os.environ["STUB_PROJECT"]) / f"{current}.jsonl", "a") as f:
                    f.write('{"type":"user","message":{"content":"hello"}}\\n')
            fail("Socket closed before reply")
    elif (stub / "send-fails").exists() or (stub / "refusals").exists():
        if (stub / "send-delivers").exists():
            with open(Path(os.environ["STUB_PROJECT"]) / "after-clear.jsonl", "a") as f:
                f.write('{"type":"user","message":{"content":"next"}}\\n')
        if (stub / "send-fails").exists():
            fail("message may or may not have been queued")
        left = int((stub / "refusals").read_text())
        if left:
            (stub / "refusals").write_text(str(left - 1))
            fail("Error: message not submitted to 'x': input prompt unavailable; no keys typed")
""")


RULE = "\x1b[37m" + "─" * 40


# What a compaction writes in the transcript: its summary, and the command when the human typed it.
SUMMARY = {"type": "user", "isCompactSummary": True, "message": {"content": "This session is being continued"}}
COMPACT = {"type": "user", "message": {"content": "<command-name>/compact</command-name>"}}

# What Claude Code 2.1.358 writes for each message, first to its queue and then to the conversation.
TYPED = {"type": "user", "origin": {"kind": "human"}, "promptSource": "typed", "message": {"content": "wait, do X first"}}
FROM_SESSION = {"type": "user", "origin": {"kind": "peer"}, "promptSource": "system", "isMeta": True,
                "message": {"content": "Another Claude session sent a message"}}
FROM_COMMAND = {"type": "user", "origin": {"kind": "task-notification"}, "promptSource": "system",
                "message": {"content": "<task-notification>\n<task-id>b1</task-id>"}}
QUESTION = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "AskUserQuestion", "input": {}}]}}


def queued(text, operation="enqueue"):
    return {"type": "queue-operation", "operation": operation, "content": text}


def screen(composer, cursor=(9, 2), mode=0):
    """What the tmux call prints for a prompt holding `composer`, as Claude Code 2.1.358 draws it under dark-ansi."""
    return f"{mode} {cursor[0]} {cursor[1]}\n\x1b[39m⏺ Done.\n{RULE}\n\x1b[39m❯\xa0{composer}\n{RULE}\n\x1b[39m  Opus\n"


HINT = "\x1b[2m\x1b[37m[name]\x1b[0m"
# Prompts that hold a person's text, or that are not on the cursor's line.
DRAFTS = {
    "text after it": screen("\x1b[94m/clear \x1b[39mfoo", (12, 2)),
    "the hint's own text, typed": screen("\x1b[94m/clear \x1b[39m[name]", (15, 2)),
    "the same, with the cursor moved back": screen("\x1b[94m/clear \x1b[39m[name]"),
    "typed in a colour whose numbers have a 2": screen("\x1b[94m/clear \x1b[38;2;2;2;2m[name]"),
    "text after the hint": screen(f"\x1b[94m/clear  {HINT} foo"),
    "more spaces": screen(f"\x1b[94m/clear   {HINT}", (10, 2)),
    "another command": screen(f"\x1b[94m/clean  {HINT}"),
    "text before it": screen(f"x /clear  {HINT}", (11, 2)),
    "a second line": screen("\x1b[94m/clear \x1b[39m\n  x"),
    "a second line, the cursor on it": screen("\x1b[94m/clear \x1b[39m\n  x", (3, 3)),
    "a line above": screen(f"x\n❯\xa0/clear  {HINT}", (9, 3)),
    "nothing": screen("", (2, 2)),
    "the cursor elsewhere": screen(f"\x1b[94m/clear  {HINT}", (9, 1)),
    "the cursor on the last line": screen(f"\x1b[94m/clear  {HINT}", (9, 5)),
}


def load_module():
    loader = importlib.machinery.SourceFileLoader("orchestrator_continue", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class Units(unittest.TestCase):
    def setUp(self):
        self.m = load_module()

    def test_quiet_hours_across_midnight(self):
        window = self.m.quiet_window({"quietHours": ["22:00", "08:00"]})
        at = lambda h, mi=0: datetime.datetime(2026, 12, 14, h, mi)
        self.assertTrue(self.m.in_quiet_hours(window, at(23)))
        self.assertTrue(self.m.in_quiet_hours(window, at(7, 59)))
        self.assertFalse(self.m.in_quiet_hours(window, at(8)))
        self.assertFalse(self.m.in_quiet_hours(window, at(21, 59)))

    def test_quiet_hours_within_a_day(self):
        window = self.m.quiet_window({"quietHours": ["12:00", "13:30"]})
        self.assertTrue(self.m.in_quiet_hours(window, datetime.datetime(2026, 12, 14, 13, 0)))
        self.assertFalse(self.m.in_quiet_hours(window, datetime.datetime(2026, 12, 14, 13, 30)))

    def test_no_quiet_hours(self):
        self.assertIsNone(self.m.quiet_window({}))
        self.assertFalse(self.m.in_quiet_hours(None))

    def test_claude_ancestor(self):
        me = os.getppid()
        procs = {me: (500, "/bin/zsh -c source ~/.claude/shell-snapshots/x.sh"),
                 500: (400, "/Users/x/.local/bin/claude --resume abc"), 400: (1, "cmux")}
        self.assertEqual(self.m.claude_ancestor(procs), 500)
        self.assertIsNone(self.m.claude_ancestor({me: (1, "bash")}))

    def test_bash_commands(self):
        procs = {10: (5, "/bin/zsh -c source /h/.claude/shell-snapshots/s.sh && ls"), 11: (5, "caffeinate"),
                 12: (6, "/bin/zsh -c source /h/.claude/shell-snapshots/s.sh")}
        self.assertEqual(self.m.bash_commands(5, procs), [10])

    def test_where_takes_cmux_only_for_its_own_claude(self):
        env = {"CMUX_SURFACE_ID": "surface-1", "CMUX_CLAUDE_PID": "500"}
        with unittest.mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(self.m.where(500), ("cmux", "surface-1"))
            self.assertIsNone(self.m.where(600)[0])
        self.m.AgentDeck.panes = lambda self: {550: "%1"}
        self.m.processes = lambda: {600: (550, "claude"), 700: (1, "claude")}
        with unittest.mock.patch.dict(os.environ, {**env, "AGENTDECK_INSTANCE_ID": "deck-1"}, clear=True):
            self.assertEqual(self.m.where(600), ("agent-deck", "deck-1"))  # an agent-deck session started from a tab
            self.assertIn("not in the tmux panes", self.m.where(700)[1])  # a claude that inherited the ID
            self.assertEqual(self.m.where(700, sending=False), ("agent-deck", "deck-1"))
            self.m.AgentDeck.panes = lambda self: {550: "%1", 560: "%2"}
            self.m.processes = lambda: {600: (550, "claude"), 610: (560, "/x/bin/claude --resume a")}
            self.assertIn("another claude process (pid 610)", self.m.where(600)[1])  # one in each of two panes
            self.assertIn("another claude process (pid 600)", self.m.where(610)[1])
            self.m.processes = lambda: {600: (550, "claude"), 605: (600, "zsh"), 610: (605, "claude")}
            self.assertIn("another claude process (pid 600)", self.m.where(610)[1])  # a claude under the claude
        with unittest.mock.patch.dict(os.environ, {"CMUX_SURFACE_ID": "surface-1"}, clear=True):
            self.assertIn("CMUX_CLAUDE_PID", self.m.where(500)[1])

    def test_agent_deck_clear_outcome(self):
        outcome = lambda out, code=1: self.m.AgentDeck("deck-1").clear_outcome(
            subprocess.CompletedProcess([], code, out, ""))
        self.assertEqual(outcome('{"ok": true, "kind": "clear", "after": "cleared"}', 0), self.m.SENT)
        self.assertEqual(outcome('{"ok": false, "code": "verify_timeout"}'), self.m.UNSEEN)
        self.assertEqual(outcome('{"ok": false, "code": "dialog_open", "steps": ["typed", "submitted", "a dialog"]}'),
                         self.m.UNSEEN)  # a failure after the /clear was submitted
        self.assertEqual(outcome('{"ok": false, "code": "type_mismatch", "steps": ["typed"]}'), self.m.TYPED)
        for refused in ('{"ok": false, "code": "composer_draft"}', '{"ok": false}', "[]", "not JSON", "",
                        '{"ok": false, "code": "dialog_open", "steps": ["typed", "a dialog is open"]}',
                        '{"ok": false, "code": "dialog_open", "steps": "submitted"}'):
            self.assertEqual(outcome(refused), self.m.REFUSED, refused)
        self.assertEqual(outcome("", 0), self.m.REFUSED)

    def test_holds_only_clear(self):
        def holds(shown):
            where, _, rest = shown.partition("\n")
            return self.m.holds_only_clear(rest, *map(int, where.split()[1:]))
        self.assertTrue(holds(screen(f"\x1b[94m/clear  {HINT}")))
        self.assertTrue(holds(screen(f"\x1b[94m/clear \x1b[39m {HINT}")))  # after a person deleted what they typed
        self.assertTrue(holds(screen("\x1b[94m/clear \x1b[38;5;2;2m [name]\x1b[0m")))  # dim, after a colour's own 2
        for what, shown in DRAFTS.items():
            self.assertFalse(holds(shown), what)

    def test_agent_deck_missing(self):
        with unittest.mock.patch.dict(os.environ, {"PATH": "/nowhere"}):
            self.assertEqual(self.m.AgentDeck("deck-1").panes(), {})
            self.assertIn("agent-deck reports the state ''", self.m.AgentDeck("deck-1").composer())

    def test_check_config(self):
        self.m.check_config({"grace": 0, "quietHours": ["22:00", "8:00"], "timezone": "Asia/Taipei",
                             "instructions": "x"})
        for bad in ({"grace": "600"}, {"grace": -1}, {"quietHours": [22, 8]}, {"quietHours": ["25:00", "08:00"]},
                    {"quietHours": ["22:00"]}, {"timezone": "Nowhere/City"}, {"timezone": 8}, {"instructions": 5}):
            with self.assertRaises(ValueError, msg=bad):
                self.m.check_config(bad)

    def test_is_human(self):
        tool_result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        by_hand = {"type": "user", "message": {"content": "wait, do X first"}}  # an entry that names no origin
        image = {"type": "user", "message": {"content": [{"type": "image"}]}}
        for entry in (TYPED, COMPACT, by_hand, image, QUESTION, queued("wait"), queued("<pasted_content id=1>"),
                      queued("wait", "remove"), queued("wait", "popAll"),
                      {**by_hand, "origin": {"kind": "new-in-a-later-version"}}, {**by_hand, "origin": {"kind": ["x"]}},
                      {"type": "queue-operation", "operation": "enqueue"}):
            self.assertTrue(self.m.is_human(entry), entry)
        for entry in (tool_result, SUMMARY, FROM_SESSION, FROM_COMMAND, {"type": "assistant"},
                      {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}},
                      {"type": "user", "isMeta": True, "message": {"content": "<system-reminder>"}},
                      {"type": "system", "subtype": "away_summary"}, {"type": "queue-operation", "operation": "dequeue"},
                      queued("<task-notification>\n"), queued("<cross-session-message from=x>"),
                      queued("<agent-message from=x>", "remove")):
            self.assertFalse(self.m.is_human(entry), entry)

    def test_is_used(self):
        clear = {"type": "user", "message": {"content": "<command-name>/clear</command-name>"}}
        self.assertFalse(self.m.is_used(clear))
        self.assertFalse(self.m.is_used({"type": "user", "isMeta": True, "message": {"content": "caveat"}}))
        self.assertTrue(self.m.is_used({"type": "user", "message": {"content": "next"}}))

    def test_program(self):
        """Only the program's name is shown: what it was given may be a secret."""
        def named(written, quote=shlex.quote):
            return self.m.program("/bin/zsh -c source /h/.claude/shell-snapshots/s.sh 2>/dev/null || true && setopt X &&"
                                  f" eval {quote(written)} < /dev/null && pwd -P >| /tmp/claude-1-cwd")
        for written, name in {
            "sleep 900": "sleep", "API_KEY=S3CRET sleep 900": "sleep", "A='S3CRET x' B=S3CRET sleep 9": "sleep",
            "until grep -q x f; do\\012  sleep 5; done": "until", "cd /a/b && ./go.sh --token S3CRET": "go.sh",
            "cd '/a b'; /usr/bin/curl -H 'Authorization: S3CRET' x": "curl", "sleep 5 # it's S3CRET": "",
            "A=$(echo S3CRET) sleep 9": "", "S3CRET": "", "echo 'S3CRET": "", "": "", "cd /a": "", "sleep 1&": "sleep",
        }.items():
            self.assertEqual(named(written), name, written)
        self.assertEqual(self.m.program("sleep S3CRET"), "")  # not as the Bash tool runs it
        self.assertEqual(self.m.named(7, {7: (1, "?")}), "pid 7")

    def test_conversation_news(self):
        with tempfile.TemporaryDirectory() as tmp:
            transcript = Path(tmp) / "a.jsonl"
            line = lambda entry: (json.dumps(entry) + "\n").encode()
            transcript.write_bytes(line(TYPED))  # before the start: not news
            c = self.m.Conversation(transcript, transcript.stat().st_size)
            def write(data):
                with open(transcript, "ab") as f:
                    f.write(data)
            self.assertIsNone(c.news())
            write(line({"type": "system", "subtype": "away_summary"}) + line(SUMMARY))
            self.assertIsNone(c.news())
            write(line(FROM_SESSION))
            self.assertTrue(c.moved())  # a look, which leaves the news to be told
            self.assertEqual(c.news(), self.m.WORK)
            self.assertFalse(c.moved())
            write(line(TYPED)[:20])
            self.assertIsNone(c.news())  # a line still being written is read once it is whole
            write(line(TYPED)[20:])
            self.assertEqual(c.news(), self.m.HUMAN)
            write(b"not JSON\n")
            self.assertEqual(c.news(), self.m.HUMAN)
            (Path(tmp) / "a" / "subagents").mkdir(parents=True)
            (Path(tmp) / "a" / "subagents" / "s.jsonl").write_bytes(line({"type": "user"}))
            self.assertEqual(c.news(), self.m.WORK)
            self.assertIsNone(c.news())
            transcript.write_bytes(b"")
            self.assertEqual(c.news(), self.m.HUMAN)

    def test_why_not_send_waits_out_an_unreadable_record(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.m.SESSIONS_DIR = Path(tmp)
            record, project, me = Path(tmp) / f"{os.getpid()}.json", Path(tmp), os.getpid()
            record.write_text('{"sessionId": "after-cl')  # being rewritten
            self.assertEqual(self.m.why_not_send(me, "after-clear", project), self.m.UNREAD)
            record.write_text('{"sessionId": "after-clear"}')
            self.assertIsNone(self.m.why_not_send(me, "after-clear", project))
            (project / "after-clear.jsonl").write_text('{"type":"user","message":{"content":"next"}}\n')
            self.assertIn("already has a message", self.m.why_not_send(me, "after-clear", project))
            record.write_text('{"sessionId": "another"}')
            self.assertIn("changed again", self.m.why_not_send(me, "after-clear", project))

    def fake_send(self, reasons):
        """Run send() with why_not_send answering `reasons` in turn; returns its result, the sends made and whether the
        human was told."""
        answers, sent, told = iter(reasons), [], []
        class Backend:
            name = "fake"
            def send_file(self, message):
                sent.append(message)
                return subprocess.CompletedProcess([], 0, "", "")
            def ask(self, text):
                told.append(text)
                return subprocess.CompletedProcess([], 0, "", "")
        self.m.why_not_send = lambda *a: next(answers, None)
        self.m.POLL, self.m.SEND_RETRY = 0.01, 0.2
        self.m.log = lambda line: None
        return self.m.send(1, Backend(), "after-clear", Path("/nowhere"), "next.md"), sent, len(told)

    def test_short_notices_never_add_up_to_too_much_work(self):
        """With the default times and a simulated clock: a command runs on for 40 minutes, and every second poll finds a
        notice of background work, handled by then or still being handled."""
        for handling in ("shell", "busy"):
            now, lines, told, m = [0.0], [], [], load_module()
            class Backend:
                name = "fake"
                def __init__(self, target): pass
                def composer(self): return None
                def ask(self, text):
                    told.append(now[0])
                    return subprocess.CompletedProcess([], 0, "", "")
            class Conversation:
                def __init__(self, *a): pass
                def moved(self): return False
                def news(self): return m.WORK if notice() else None
            running = lambda: now[0] < 2400
            notice = lambda: running() and now[0] % 30 == 15
            m.time = unittest.mock.Mock(monotonic=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))
            m.BACKENDS, m.Conversation, m.log = {"fake": Backend}, Conversation, lines.append
            m.alive = lambda pid: True
            m.bash_commands = lambda *a: [7] if running() else []
            m.processes = lambda: {7: (1, "?")}
            m.claude_state = lambda pid: {"sessionId": "a", "status": handling if notice() else
                                          "shell" if running() else "idle"}
            m.clear, m.send = lambda *a: "b", lambda *a: 0
            args = unittest.mock.Mock(pid=1, backend="fake", target="t", transcript="/nowhere/a.jsonl", quiet="", now=False,
                                      grace=600, settle=300, session="a", start=0, message="/nowhere/next.md")
            self.assertEqual(m.run(args), 0, lines)
            self.assertEqual(lines[-1], "the conversation was cleared")
            self.assertEqual(len(told), 1)
            self.assertLess(abs(told[0] - 1200), 61)
            self.assertGreaterEqual(now[0], 3000)  # the whole grace period once nothing holds it

    def test_send_reads_an_unreadable_record_again(self):
        self.assertEqual(self.fake_send([self.m.UNREAD, self.m.UNREAD, None]), (0, ["next.md"], 0))

    def test_send_gives_up_when_the_record_stays_unreadable(self):
        self.assertEqual(self.fake_send(iter(lambda: self.m.UNREAD, None)), (1, [], 1))

    def test_the_human_is_told_unless_someone_took_the_session_over(self):
        for reason, told in (("the claude process ended", 1), (self.m.CHANGED, 0), (self.m.USED, 0)):
            self.assertEqual(self.fake_send([reason]), (1, [], told), reason)

    def test_agent_deck_left_nothing_only_when_it_typed_no_key(self):
        backend, lines = self.m.AgentDeck("deck-1"), []
        backend.show = lambda: {"status": "idle", "substate": "menu"}
        self.m.log = lines.append
        left = lambda err: backend.left_nothing(subprocess.CompletedProcess([], 1, "", err))
        self.assertTrue(left("Error: message not submitted to 'x': input prompt unavailable; no keys typed\n"))
        self.assertIn("'menu'", lines[0])
        for err in ("", "message may or may not have been queued", "Error: message not submitted to 'x': typed, not"
                    " submitted: pane=\"input prompt unavailable; no keys typed\"\n"):
            self.assertFalse(left(err), err)

    def test_send_names_the_file_when_it_gives_up(self):
        lines = []
        self.m.log = lines.append
        self.m.why_not_send = lambda *a: "the conversation changed again"
        self.assertEqual(self.m.send(1, None, "after-clear", Path("/nowhere"), "next.md"), 1)
        self.assertEqual(lines, ["gave up: the conversation changed again; nothing sent; the conversation was cleared,"
                                 " and the next piece of work is in next.md"])

    def test_clear_reads_a_result_that_came_in_with_the_new_conversation(self):
        class Proc:  # refuses the /clear just after the first poll, as the human clears by hand
            args, returncode, polls = [], None, 0
            def poll(self):
                self.polls += 1
                if self.polls > 1:
                    self.returncode = 1
                return self.returncode
            def communicate(self):
                return '{"ok": false, "code": "composer_draft"}', ""
        backend = self.m.AgentDeck("deck-1")
        backend.clear = Proc
        self.m.alive = lambda pid: True
        self.m.claude_state = lambda pid: {"sessionId": "cleared-by-hand"}
        lines = []
        self.m.log = lines.append
        self.assertEqual(self.m.clear(1, backend, "before", Path("/nowhere"), "next.md"), self.m.REFUSED)
        self.assertIn("/clear was not sent", lines[-1])

    def test_stop_kills_a_command_that_ignores_terminate(self):
        proc = subprocess.Popen([sys.executable, "-c", "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN);"
                                 " print('ready', flush=True); time.sleep(60)"],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        proc.stdout.readline()
        began = time.time()
        self.m.stop(proc)
        self.assertLess(time.time() - began, 15)
        self.assertIsNotNone(proc.returncode)

    def test_acted_since(self):
        with tempfile.NamedTemporaryFile("wb", delete=False) as f:
            f.write(b'{"type":"system","subtype":"away_summary"}\n{"type":"user"}\n{"type":"assi')
        size = os.path.getsize(f.name)
        first = len(b'{"type":"system","subtype":"away_summary"}\n')
        self.assertFalse(self.m.acted_since(f.name, 0, first))
        self.assertTrue(self.m.acted_since(f.name, first, size))
        self.assertFalse(self.m.acted_since(f.name, size - 10, size))  # a line still being written
        os.unlink(f.name)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.stub = self.tmp / "stub"
        (self.stub / "bin").mkdir(parents=True)
        for tool in ("cmux", "agent-deck", "tmux"):
            (self.stub / "bin" / tool).write_text(STUB)
            (self.stub / "bin" / tool).chmod(0o755)
        fleet_status = self.tmp / ".claude" / "fleet-status" / "fleet-status"
        fleet_status.parent.mkdir(parents=True)
        fleet_status.write_text(STUB)
        fleet_status.chmod(0o755)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.claude = subprocess.Popen(["sleep", "300"])
        claude_dir = self.tmp / "claude"
        (claude_dir / "sessions").mkdir(parents=True)
        self.record = claude_dir / "sessions" / f"{self.claude.pid}.json"
        self.cwd = str(self.repo)
        self.record.write_text(json.dumps({"pid": self.claude.pid, "sessionId": "before", "cwd": self.cwd,
                                           "status": "idle"}))
        self.project = claude_dir / "projects" / re.sub(r"[^A-Za-z0-9]", "-", self.cwd)
        self.project.mkdir(parents=True)
        self.transcript = self.project / "before.jsonl"
        self.transcript.write_text('{"type":"user"}\n')
        self.env = {**os.environ, "HOME": str(self.tmp), "PATH": f"{self.stub / 'bin'}:{os.environ['PATH']}", "STUB_DIR": str(self.stub),
                    "STUB_RECORD": str(self.record), "STUB_PROJECT": str(self.project),
                    "CLAUDE_CONFIG_DIR": str(claude_dir), "ORCHESTRATOR_CONTINUE_CLAUDE_PID": str(self.claude.pid),
                    "CMUX_SURFACE_ID": "surface-1", "CMUX_CLAUDE_PID": str(self.claude.pid),
                    "STUB_PANE_PID": str(self.claude.pid),
                    "ORCHESTRATOR_CONTINUE_POLL": "0.2", "ORCHESTRATOR_CONTINUE_SEND_RETRY": "1",
                    "ORCHESTRATOR_CONTINUE_CLEAR_WAIT": "1", "ORCHESTRATOR_CONTINUE_CLEAR_RETRY": "0.5",
                    "ORCHESTRATOR_CONTINUE_TELL_AFTER": "60"}
        self.env.pop("AGENTDECK_INSTANCE_ID", None)
        self.key = "surface-1"
        self.state = self.repo / ".git" / "claude-continue"
        self.proposal = self.tmp / "next.md"
        self.proposal.write_text("Start issue #7: add the widget.\n")

    def tearDown(self):
        subprocess.run([str(SCRIPT), "--cancel"], cwd=self.repo, env=self.env, capture_output=True)
        self.claude.kill()
        self.claude.wait()

    def start(self, *args, env=None):
        return subprocess.run([str(SCRIPT), *args], cwd=self.repo, env=env or self.env, capture_output=True, text=True)

    def log(self):
        log = self.state / f"{self.key}.log"
        return log.read_text() if log.exists() else ""

    def wait_for(self, text, timeout=15):
        end = time.time() + timeout
        while time.time() < end:
            if text in self.log():
                return True
            time.sleep(0.1)
        self.fail(f"{text!r} not in the log:\n{self.log()}")

    def finished(self, timeout=15):
        end = time.time() + timeout
        while time.time() < end and (self.state / f"{self.key}.pid").exists():
            time.sleep(0.1)
        self.assertFalse((self.state / f"{self.key}.pid").exists(), self.log())

    def set_record(self, **changes):
        self.record.write_text(json.dumps({**json.loads(self.record.read_text()), **changes}))

    def write(self, *entries):
        with open(self.transcript, "a") as f:
            f.write("".join(json.dumps(entry) + "\n" for entry in entries))

    def tell_after(self, seconds):
        self.env["ORCHESTRATOR_CONTINUE_TELL_AFTER"] = str(seconds)

    def with_background_command(self):
        """Give the stand-in claude a command of its Bash tool; returns the command's pid."""
        self.claude.kill()
        self.claude.wait()
        self.record.unlink()
        self.claude = subprocess.Popen(["sh", "-c", "sh -c 'x=.claude/shell-snapshots/s.sh && eval \"K=S3CRET sleep 60\"; :' &"
                                        " echo $!; wait; exec sleep 300"], stdout=subprocess.PIPE, text=True)
        command = int(self.claude.stdout.readline())
        self.addCleanup(subprocess.run, ["pkill", "-P", str(command)])
        self.addCleanup(self.claude.stdout.close)
        self.record = self.record.with_name(f"{self.claude.pid}.json")
        self.record.write_text(json.dumps({"pid": self.claude.pid, "sessionId": "before", "cwd": self.cwd,
                                           "status": "shell"}))
        self.env.update(STUB_RECORD=str(self.record), ORCHESTRATOR_CONTINUE_CLAUDE_PID=str(self.claude.pid),
                        STUB_PANE_PID=str(self.claude.pid))
        if self.key == "surface-1":
            self.env["CMUX_CLAUDE_PID"] = str(self.claude.pid)
        return command

    def use_agent_deck(self):
        for name in ("CMUX_SURFACE_ID", "CMUX_CLAUDE_PID"):
            self.env.pop(name)
        self.env["AGENTDECK_INSTANCE_ID"] = self.key = "deck-1"

    def calls(self):
        path = self.stub / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def assert_told(self, call, what=None):
        """The call told the human `what`: by default, which file holds the next piece of work."""
        args = call["args"]
        if self.key == "deck-1":
            self.assertEqual((call["tool"], args[:-1]), ("fleet-status", ["--ask"]))
        else:
            self.assertEqual(args[:-1], ["notify", "--surface", "surface-1", "--title", "orchestrator-continue",
                                         "--body"])
        self.assertIn(what or str(self.state / f"{self.key}.md"), args[-1])

    def test_clears_and_sends_after_the_grace_period(self):
        r = self.start("--next-file", str(self.proposal), "--grace", "1")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("after 1 quiet seconds", r.stdout)
        self.finished()
        calls = self.calls()
        self.assertEqual(calls[0]["args"], ["send", "--surface", "surface-1", "/clear\\n"])
        self.assertEqual(calls[1]["args"], ["paste", "--surface", "surface-1", "--submit", "-"])
        self.assertIn("no one stepped in within the grace period", calls[1]["stdin"])
        self.assertIn("Start issue #7: add the widget.", calls[1]["stdin"])
        self.assertIn("the conversation was cleared", self.log())

    def test_the_humans_message_in_the_grace_period_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.write({"type": "system", "subtype": "away_summary"})
        time.sleep(0.6)
        self.assertNotIn("paused", self.log())
        self.write(TYPED)
        self.wait_for("cancelled: the human stepped in")
        time.sleep(0.5)
        self.assertRegex(self.start("--status").stdout, r"pending run: none; pid \d+ watches")
        self.assertEqual(self.calls(), [])
        self.assertIn("stopped the pending run", self.start("--cancel").stdout)
        self.finished()

    def pause_for_a_message(self):
        """Another session's message comes in the grace period, is handled, and the run goes on."""
        self.start("--next-file", str(self.proposal), "--grace", "3")
        self.wait_for("grace period starts")
        time.sleep(1.2)
        self.set_record(status="busy")
        self.write(queued("<cross-session-message from=x>"), {"type": "queue-operation", "operation": "dequeue"},
                   FROM_SESSION, {"type": "assistant"})
        self.wait_for("paused with ")
        time.sleep(3)  # longer than what is left of the grace period, which must not run out meanwhile
        self.assertEqual(self.calls(), [])
        self.set_record(status="idle")
        self.wait_for("the session is idle again; ")
        self.assertRegex(self.log(), r"idle again; [12]s of the grace period left")
        self.finished()
        self.assertNotIn("cancelled", self.log())

    def test_a_message_from_another_session_pauses(self):
        self.pause_for_a_message()
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "paste"])

    def test_agent_deck_message_from_another_session_pauses(self):
        self.use_agent_deck()
        self.pause_for_a_message()
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])

    def test_the_humans_message_in_a_pause_cancels(self):
        for entry in (TYPED, QUESTION):
            self.start("--next-file", str(self.proposal), "--grace", "2")
            self.wait_for("grace period starts")
            self.set_record(status="busy")
            self.write(FROM_COMMAND)
            self.wait_for("paused with ")
            self.write(entry)
            self.set_record(status="idle")
            self.wait_for("cancelled: the human stepped in")
            time.sleep(2.5)
            self.assertEqual(self.calls(), [])
            self.start("--cancel")
            self.finished()
            (self.state / f"{self.key}.log").unlink()

    def told_of_no_new_run(self):
        self.tell_after(2)
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.set_record(status="busy")
        self.write(TYPED)
        self.wait_for("cancelled: the human stepped in")
        time.sleep(3)  # the session answers: it is not idle
        self.assertEqual(self.calls(), [])
        self.set_record(status="idle")
        self.finished()
        self.assertEqual(len(self.calls()), 1)
        self.assert_told(self.calls()[0])
        self.assert_told(self.calls()[0], "收到你的訊息")

    def test_the_human_is_told_when_no_new_run_comes(self):
        self.told_of_no_new_run()

    def test_agent_deck_human_is_told_when_no_new_run_comes(self):
        self.use_agent_deck()
        self.told_of_no_new_run()

    def test_the_human_is_not_told_when_the_last_reply_asks_them(self):
        self.tell_after(1)
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.write(TYPED, {"type": "assistant", "message": {"content": [
            {"type": "text", "text": "Done.\n\n---\n\n**Actions required from you**\n\n1. **Approve** the PR"}]}})
        self.finished()
        self.assertIn("the last reply already asks them something", self.log())
        self.assertEqual(self.calls(), [])

    def test_a_new_run_ends_the_watch(self):
        self.tell_after(3)
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.write(TYPED)
        self.wait_for("cancelled: the human stepped in")
        self.start("--next-file", str(self.proposal), "--grace", "30")
        time.sleep(4)
        self.assertEqual(self.calls(), [])

    def test_a_session_that_works_too_long_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "1", "--settle", "2")
        self.wait_for("grace period starts")
        self.set_record(status="busy")
        time.sleep(1.5)  # past the grace period: nothing is sent while the session is busy
        self.assertNotIn("cancelled", self.log())
        self.assertEqual(self.calls(), [])
        self.wait_for("cancelled: the session worked for more than 2s")
        self.assertEqual(self.calls(), [])

    def held_by_a_background_command(self):
        command = self.with_background_command()
        self.tell_after(1)
        r = self.start("--next-file", str(self.proposal), "--now", "--settle", "1")
        self.assertRegex(r.stdout, rf"HELD until this command ends: pid {command}, sleep, running for [\d:]+\.")
        self.wait_for(f"held: Bash commands still running (pid {command}, sleep)")
        self.wait_for("told the human: exit 0")
        time.sleep(1.5)
        self.assertEqual(len(self.calls()), 1)  # told once
        self.assert_told(self.calls()[0], f"背景命令還在跑（pid {command}, sleep）")
        self.assertNotIn("S3CRET", r.stdout + self.log() + json.dumps(self.calls()))
        subprocess.run(["pkill", "-P", str(command)], check=True)
        self.set_record(status="idle")
        self.finished()
        self.assertNotIn("cancelled", self.log())
        self.assertIn("the conversation was cleared", self.log())

    def test_a_background_command_holds_the_run_until_it_ends(self):
        self.held_by_a_background_command()

    def test_agent_deck_background_command_holds_the_run_until_it_ends(self):
        self.use_agent_deck()
        self.held_by_a_background_command()

    def test_notices_while_a_command_runs_are_no_work_in_a_row(self):
        command = self.with_background_command()
        self.tell_after(3)
        self.start("--next-file", str(self.proposal), "--now", "--settle", "1")
        self.wait_for("held: ")
        for _ in range(6):  # each is handled quickly, all of them together take longer than --settle
            self.set_record(status="busy")
            self.write(FROM_COMMAND, {"type": "assistant"})
            time.sleep(0.4)
            self.set_record(status="shell")
            time.sleep(0.8)
        self.wait_for("told the human: exit 0")
        self.assertEqual(len(self.calls()), 1)
        subprocess.run(["pkill", "-P", str(command)], check=True)
        self.set_record(status="idle")
        self.finished()
        self.assertNotIn("cancelled", self.log())
        self.assertIn("the conversation was cleared", self.log())

    def test_a_command_that_runs_on_does_not_hide_that_no_new_run_comes(self):
        command = self.with_background_command()
        self.tell_after(1)
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.write(TYPED)
        self.finished()
        self.assertIn("cancelled: the human stepped in", self.log())
        self.assert_told(self.calls()[0], f"沒有新的排程，背景命令還在跑（pid {command}, sleep）")

    def told_once_it_can_be(self, act):
        """The human cannot be told for a while; once they can, they are told, once."""
        (self.stub / "ask-down").touch()
        self.tell_after(1)
        self.set_record(status="shell")
        self.start("--next-file", str(self.proposal), "--grace", "30")
        act()
        deadline = time.time() + 15
        while self.log().count("told the human: exit 1") < 5 and time.time() < deadline:  # past the four of one try
            time.sleep(0.1)
        (self.stub / "ask-down").unlink()
        self.wait_for("told the human: exit 0")
        time.sleep(1.5)
        self.assertGreater(self.log().count("told the human: exit 1"), 4)
        self.assertEqual(self.log().count("told the human: exit 0"), 1)

    def test_a_held_run_tells_the_human_once_it_can(self):
        self.told_once_it_can_be(lambda: self.wait_for("held: "))

    def test_agent_deck_held_run_tells_the_human_once_it_can(self):
        self.use_agent_deck()
        self.told_once_it_can_be(lambda: self.wait_for("held: "))

    def test_the_watch_tells_the_human_once_it_can(self):
        self.told_once_it_can_be(lambda: self.write(TYPED))

    def test_background_work_without_a_command_holds_the_run(self):
        self.start("--next-file", str(self.proposal), "--grace", "1")
        self.wait_for("grace period starts")
        self.set_record(status="shell")
        self.wait_for("held: Claude Code reports the session 'shell'")
        time.sleep(1.5)
        self.assertEqual(self.calls(), [])
        self.set_record(status="idle")
        self.finished()
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "paste"])

    def test_the_human_is_not_told_in_the_quiet_hours(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps({"quietHours": hours, "grace": 0}))
        self.tell_after(1)
        self.set_record(status="shell")
        self.start("--next-file", str(self.proposal))
        self.wait_for("held: ")
        time.sleep(2)
        self.assertEqual(self.calls(), [])
        self.write(TYPED)
        self.set_record(status="idle")
        self.wait_for("cancelled: the human stepped in")
        time.sleep(2)
        self.assertEqual(self.calls(), [])

    def compact(self, *entries):
        """What an idle compaction does: the session is busy with nothing written, then its entries come at once."""
        self.set_record(status="busy")
        self.wait_for("paused with ")
        with open(self.transcript, "a") as f:
            f.write('{"type":"system","subtype":"compact_boundary","compactMetadata":{"trigger":"auto"}}\n')
            f.write("".join(json.dumps(e) + "\n" for e in (SUMMARY, *entries, {"type": "attachment"})))
        self.set_record(status="idle")

    def test_an_idle_compaction_in_the_grace_period_does_not_cancel(self):
        self.start("--next-file", str(self.proposal), "--grace", "2")
        self.wait_for("grace period starts")
        self.compact()
        self.finished()
        self.assertNotIn("cancelled", self.log())
        self.assertIn("Start issue #7: add the widget.", self.calls()[1]["stdin"])

    def test_an_idle_compaction_in_the_quiet_hours_does_not_cancel(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps({"quietHours": hours, "grace": 0}))
        self.start("--next-file", str(self.proposal))
        self.wait_for("grace period starts")
        self.compact()
        time.sleep(1)
        self.assertNotIn("cancelled", self.log())
        self.assertRegex(self.start("--status").stdout, r"pending run: \d+")
        self.assertEqual(self.calls(), [])

    def test_a_compact_by_hand_in_the_grace_period_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.compact(COMPACT)
        self.wait_for("cancelled: the human stepped in")
        self.assertEqual(self.calls(), [])

    def test_now_skips_the_grace_period_and_quiet_hours(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps({"quietHours": hours}))
        r = self.start("--next-file", str(self.proposal), "--now")
        self.assertIn("as soon as this turn ends", r.stdout)
        self.finished()
        self.assertIn("because the human said to go on", self.calls()[1]["stdin"])

    def test_quiet_hours_hold_the_run(self):
        now = datetime.datetime.now()
        hours = [f"{(now - datetime.timedelta(hours=1)):%H:%M}", f"{(now + datetime.timedelta(hours=1)):%H:%M}"]
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps(
            {"quietHours": hours, "grace": 1, "instructions": "Pick the next issue by Priority."}))
        r = self.start("--next-file", str(self.proposal))
        self.assertIn(f"outside the quiet hours {hours[0]}-{hours[1]}", r.stdout)
        self.wait_for("grace period starts")
        time.sleep(2)
        self.assertEqual(self.calls(), [])
        self.assertIn("pending run:", self.start("--status").stdout)
        self.assertIn("Pick the next issue by Priority.", (self.state / "surface-1.md").read_text())
        r = self.start("--cancel")
        self.assertIn("stopped the pending run", r.stdout)
        self.wait_for("cancelled: a newer run or --cancel stopped this one")

    def test_a_new_run_replaces_the_pending_one(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        r = self.start("--next-file", str(self.proposal), "--grace", "30")
        self.assertIn("stopped the earlier run", r.stdout)
        self.wait_for("cancelled: a newer run or --cancel stopped this one")

    def test_nothing_is_sent_when_the_clear_does_not_take(self):
        (self.stub / "no-clear").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("nothing sent", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "notify"])
        self.assert_told(self.calls()[-1])

    def refused_until_the_draft_is_gone(self):
        (self.stub / "draft").touch()
        self.tell_after(2)
        self.start("--next-file", str(self.proposal), "--now")
        self.wait_for("held: the /clear was refused")
        self.wait_for("told the human: exit 0")
        self.assertEqual(json.loads(self.record.read_text())["sessionId"], "before")
        told = [c for c in self.calls() if c["args"][0] in ("notify", "--ask")]
        self.assertEqual(len(told), 1)
        self.assertGreater(len(self.calls()), 2)  # tried more than once
        self.assert_told(told[0], "輸入框裡有還沒送出的文字")
        (self.stub / "draft").unlink()
        self.finished()
        self.assertIn("the conversation was cleared", self.log())
        self.assertIn(self.calls()[-1]["args"][0], ("paste", "session"))
        self.assertEqual(self.log().count("send exit 0"), 1)

    def test_a_draft_in_the_prompt_is_waited_out(self):
        self.refused_until_the_draft_is_gone()

    def test_agent_deck_draft_in_the_prompt_is_waited_out(self):
        self.use_agent_deck()
        self.refused_until_the_draft_is_gone()

    def test_the_humans_message_after_a_refused_clear_cancels(self):
        (self.stub / "draft").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.wait_for("/clear was not sent")
        self.write(TYPED)  # the draft, sent
        (self.stub / "draft").unlink()
        self.wait_for("cancelled: the human stepped in")
        self.assertEqual(json.loads(self.record.read_text())["sessionId"], "before")

    def test_one_line_when_the_proposal_cannot_be_sent(self):
        (self.stub / "send-fails").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        line = self.calls()[-2]["args"]
        self.assertEqual(line[:5], ["paste", "--surface", "surface-1", "--submit", "--"])
        self.assertIn(str(self.state / "surface-1.md"), line[5])
        self.assert_told(self.calls()[-1])

    def test_telling_the_human_is_tried_again(self):
        for flag in ("no-clear", "ask-fails"):
            (self.stub / flag).touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "notify", "notify"])
        self.assertIn("told the human: exit 1: Socket closed before reply", self.log())
        self.assertIn("told the human: exit 0", self.log())

    def assert_not_told_again(self):
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertEqual(self.log().count("told the human: exit 1"), 1)
        self.assertNotIn("told the human: exit 0", self.log())
        self.assertIn("the human is not told: someone is using the session", self.log())

    def test_the_human_is_not_told_again_once_someone_uses_the_old_conversation(self):
        for flag in ("no-clear", "ask-fails", "taken-over"):
            (self.stub / flag).touch()
        self.assert_not_told_again()

    def test_the_human_is_not_told_again_once_someone_uses_the_new_conversation(self):
        for flag in ("send-fails", "ask-fails", "taken-over"):
            (self.stub / flag).touch()
        self.assert_not_told_again()

    def test_agent_deck_human_is_not_told_again_once_someone_uses_the_conversation(self):
        self.use_agent_deck()
        for flag in ("send-fails", "ask-fails", "taken-over"):
            (self.stub / flag).touch()
        self.assert_not_told_again()

    def test_the_process_ending_cancels(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.claude.kill()
        self.claude.wait()  # reaped, as the terminal reaps a claude that ends
        self.wait_for("cancelled: the claude process ended")

    def test_the_humans_message_while_the_turn_ends_cancels(self):
        self.set_record(status="busy")  # the turn that runs the command is still going
        self.start("--next-file", str(self.proposal), "--now")
        self.write({"type": "user", "message": {"content": [{"type": "tool_result", "content": "started"}]}},
                   {"type": "assistant"}, FROM_COMMAND)
        time.sleep(0.6)
        self.assertNotIn("cancelled", self.log())
        self.write(queued("wait, do X first"))
        self.set_record(status="idle")
        self.wait_for("cancelled: the human stepped in")
        self.assertEqual(self.calls(), [])

    def test_an_automatic_compaction_while_the_turn_ends_does_not_cancel(self):
        self.set_record(status="busy")
        self.start("--next-file", str(self.proposal), "--now")
        with open(self.transcript, "a") as f:
            f.write('{"type":"system","subtype":"compact_boundary","compactMetadata":{"trigger":"auto"}}\n')
            f.write(json.dumps(SUMMARY) + "\n")
            f.write('{"type":"assistant"}\n')
        time.sleep(0.6)
        self.assertNotIn("cancelled", self.log())
        self.set_record(status="idle")
        self.finished()
        calls = self.calls()
        self.assertEqual(calls[0]["args"], ["send", "--surface", "surface-1", "/clear\\n"])
        self.assertIn("Start issue #7: add the widget.", calls[1]["stdin"])

    def test_a_compact_by_hand_while_the_turn_ends_cancels(self):
        self.set_record(status="busy")
        self.start("--next-file", str(self.proposal), "--now")
        with open(self.transcript, "a") as f:
            f.write('{"type":"system","subtype":"compact_boundary","compactMetadata":{"trigger":"manual"}}\n')
            f.write(json.dumps(SUMMARY) + "\n" + json.dumps(COMPACT) + "\n")
        self.set_record(status="idle")
        self.wait_for("cancelled: the human stepped in")
        self.assertEqual(self.calls(), [])

    def test_a_clear_while_the_turn_ends_cancels(self):
        self.set_record(status="busy")
        self.start("--next-file", str(self.proposal), "--now")
        self.set_record(status="idle", sessionId="cleared-by-hand")
        self.wait_for("cancelled: the session's conversation changed")
        self.assertEqual(self.calls(), [])

    def test_nothing_is_sent_when_the_record_is_gone_after_the_clear(self):
        (self.stub / "record-gone").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertNotIn("the conversation was cleared", self.log())
        self.assertIn("nothing sent", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "notify"])
        self.assert_told(self.calls()[-1])

    def test_an_unreadable_record_while_the_turn_ends_is_read_again(self):
        self.set_record(status="busy")
        good = self.record.read_text()
        self.start("--next-file", str(self.proposal), "--now")
        self.record.write_text(good[:10])
        time.sleep(0.3)
        self.record.write_text(good)
        self.set_record(status="idle")
        self.finished()
        self.assertIn("the conversation was cleared", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "paste"])

    def test_an_unreadable_record_in_the_grace_period_is_read_again(self):
        good = self.record.read_text()
        self.start("--next-file", str(self.proposal), "--grace", "1")
        self.wait_for("grace period starts")
        self.record.write_text(good[:10])
        time.sleep(0.3)
        self.record.write_text(good)
        self.finished()
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "paste"])

    def test_a_record_that_stays_unreadable_cancels(self):
        self.set_record(status="busy")
        self.start("--next-file", str(self.proposal), "--now")
        self.record.write_text("{")
        self.wait_for("cancelled: the session record could not be read")
        self.finished()
        self.assertEqual([c["args"][0] for c in self.calls()], ["notify"])
        self.assert_told(self.calls()[0])

    def test_a_clear_by_hand_after_a_refused_clear_gets_nothing(self):
        (self.stub / "draft").touch()
        (self.stub / "hand-clear").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("/clear was not sent", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send"])

    def test_the_grace_period_never_ends_on_an_unreadable_record(self):
        self.start("--next-file", str(self.proposal), "--grace", "1")
        self.wait_for("grace period starts")
        time.sleep(0.7)
        self.record.write_text("{")
        self.wait_for("cancelled: the session record could not be read")
        self.finished()
        self.assertEqual([c["args"][0] for c in self.calls()], ["notify"])
        self.assert_told(self.calls()[0])

    def test_a_failed_send_that_arrived_is_not_sent_again(self):
        (self.stub / "send-fails").touch()
        (self.stub / "send-delivers").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("gave up: the cleared conversation already has a message", self.log())
        self.assertEqual([c["args"][0] for c in self.calls()], ["send", "paste"])

    def test_refuses_a_bad_setting_and_keeps_the_pending_run(self):
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "orchestrator-continue.json").write_text(json.dumps({"quietHours": [22, 8]}))
        r = self.start("--next-file", str(self.proposal))
        self.assertEqual(r.returncode, 2)
        self.assertIn("quietHours", r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("pending run: ", self.start("--status").stdout)
        self.assertNotIn("pending run: none", self.start("--status").stdout)

    def test_refuses_without_a_transcript(self):
        self.transcript.unlink()
        r = self.start("--next-file", str(self.proposal))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no transcript found", r.stderr)

    def test_agent_deck_clears_and_sends(self):
        self.use_agent_deck()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        calls = [c["args"] for c in self.calls()]
        self.assertEqual(calls[0], ["session", "command", "deck-1", "/clear", "--json"])
        self.assertEqual(calls[1][:5], ["session", "send", "deck-1", "--no-tag", "--require-input-prompt"])
        self.assertEqual(calls[1][5], "--message-file")
        self.assertTrue(calls[1][6].endswith("/.git/claude-continue/deck-1.md"), calls[1])

    def test_agent_deck_refuses_a_claude_outside_the_session(self):
        self.use_agent_deck()
        self.env["STUB_PANE_PID"] = "99999999"  # the inherited ID names a session this claude does not run in
        r = self.start("--next-file", str(self.proposal), "--now")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("not in the tmux panes of agent-deck session deck-1", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_agent_deck_menu_holds_the_run(self):
        self.use_agent_deck()
        self.tell_after(1)
        self.start("--next-file", str(self.proposal), "--grace", "1")
        self.wait_for("grace period starts")
        (self.stub / "substate").write_text("menu")
        self.wait_for("held: agent-deck reports the state 'menu'")
        self.wait_for("told the human: exit 0")
        self.assert_told(self.calls()[0], "可能有選單開著")
        (self.stub / "substate").unlink()
        self.finished()
        self.assertEqual([c["args"][1] for c in self.calls()[1:]], ["command", "send"])

    def test_agent_deck_idle_compaction_in_the_grace_period_does_not_cancel(self):
        self.use_agent_deck()
        self.start("--next-file", str(self.proposal), "--grace", "2")
        self.wait_for("grace period starts")
        (self.stub / "substate").write_text("busy")
        self.compact()
        time.sleep(0.6)  # agent-deck may see the prompt later than Claude Code's record says idle
        self.assertNotIn("cancelled", self.log())
        (self.stub / "substate").unlink()
        self.finished()
        self.assertNotIn("cancelled", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])


    def test_agent_deck_clear_left_typed_with_only_its_hint_is_submitted(self):
        self.use_agent_deck()
        (self.stub / "mismatch").touch()
        (self.stub / "screen").write_text(screen(f"\x1b[94m/clear  {HINT}"))
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("Enter pressed", self.log())
        self.assertIn("the conversation was cleared", self.log())
        calls = [c["args"] for c in self.calls()]
        self.assertEqual([c[:2] for c in calls], [["session", "command"], ["send-keys", "-t"], ["session", "send"]])
        self.assertEqual(calls[1], ["send-keys", "-t", "%0", "Enter"])

    def test_agent_deck_clear_left_typed_beside_a_draft_is_not_submitted(self):
        self.use_agent_deck()
        (self.stub / "mismatch").touch()
        scrolled = screen(f"\x1b[94m/clear  {HINT}", mode=1)
        for shown in (DRAFTS["text after it"], DRAFTS["the hint's own text, typed"], scrolled, "no such pane"):
            (self.stub / "calls.jsonl").unlink(missing_ok=True)
            (self.stub / "screen").write_text(shown)
            self.env["ORCHESTRATOR_CONTINUE_CLEAR_RETRY"] = "60"
            self.start("--next-file", str(self.proposal), "--now")
            self.wait_for("/clear was not sent")
            self.start("--cancel")
            self.finished()
            self.assertIn("left as it is", self.log())
            self.assertNotIn("the conversation was cleared", self.log())
            self.assertEqual([c["args"][:2] for c in self.calls()], [["session", "command"]], shown)
            (self.state / f"{self.key}.log").unlink()

    def test_agent_deck_clear_by_hand_after_a_refused_clear_gets_nothing(self):
        self.use_agent_deck()
        (self.stub / "draft").touch()
        (self.stub / "hand-clear").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("/clear was not sent", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command"])

    def test_agent_deck_unreadable_clear_result_sends_nothing(self):
        self.use_agent_deck()
        (self.stub / "garbled").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.wait_for("cancelled: the session's conversation changed")
        self.finished()
        self.assertIn("/clear was not sent", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command"])

    def test_agent_deck_clear_that_timed_out_and_did_not_take_sends_nothing(self):
        self.use_agent_deck()
        (self.stub / "clear-times-out").touch()
        (self.stub / "no-clear").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("gave up: the conversation did not change after /clear", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()[:-1]], ["command"])
        self.assert_told(self.calls()[-1])

    def test_agent_deck_status_and_cancel_work_without_the_panes(self):
        self.use_agent_deck()
        self.start("--next-file", str(self.proposal), "--grace", "30")
        self.wait_for("grace period starts")
        self.env["STUB_PANE_PID"] = "99999999"
        self.assertRegex(self.start("--status").stdout, r"pending run: \d+")
        self.assertIn("stopped the pending run", self.start("--cancel").stdout)
        self.wait_for("cancelled: a newer run or --cancel stopped this one")

    def test_agent_deck_refuses_beside_another_claude(self):
        self.use_agent_deck()
        other = subprocess.Popen(["claude", "300"], executable="/bin/sleep")
        try:
            self.env["STUB_PANE_PID"] = f"{self.claude.pid}\n{other.pid}"
            r = self.start("--next-file", str(self.proposal), "--now")
        finally:
            other.kill()
            other.wait()
        self.assertEqual(r.returncode, 2)
        self.assertIn(f"another claude process (pid {other.pid})", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_agent_deck_clear_that_timed_out_but_took_still_sends(self):
        self.use_agent_deck()
        (self.stub / "clear-times-out").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("the conversation was cleared", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])

    def test_agent_deck_sends_once_the_conversation_changes_without_waiting_for_its_check(self):
        self.use_agent_deck()
        (self.stub / "slow-check").touch()
        began = time.time()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished(timeout=20)
        self.assertLess(time.time() - began, 20)
        self.assertIn("the conversation changed while agent-deck was still checking the /clear; check stopped", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])

    def test_agent_deck_dialog_after_a_submitted_clear_still_sends(self):
        self.use_agent_deck()
        (self.stub / "dialog-open").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertNotIn("/clear was not sent", self.log())
        self.assertIn("the conversation was cleared", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])

    def test_agent_deck_conversation_changed_again_after_the_clear_sends_nothing(self):
        self.use_agent_deck()
        (self.stub / "dialog-open").touch()
        (self.project / "after-clear.jsonl").write_text('{"type":"user","message":{"content":"an older talk"}}\n')
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("the conversation was cleared, and the next piece of work is in", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command"])

    def test_agent_deck_failed_send_is_not_sent_again(self):
        self.use_agent_deck()
        (self.stub / "send-fails").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("agent-deck may have delivered it anyway", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()[:-1]], ["command", "send"])
        self.assert_told(self.calls()[-1])

    def test_agent_deck_refused_send_is_sent_again(self):
        self.use_agent_deck()
        (self.stub / "refusals").write_text("2")
        self.env["ORCHESTRATOR_CONTINUE_SEND_RETRY"] = "15"  # a slow machine needs more than a second for three sends
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send", "send", "send"])
        self.assertEqual(self.log().count("agent-deck refused it with nothing typed; it sees None,"
                                          " 'idle-at-empty-prompt'"), 2)
        self.assertEqual(self.log().count("no keys typed"), 2)

    def test_agent_deck_send_refused_to_the_end_tells_the_human(self):
        self.use_agent_deck()
        (self.stub / "refusals").write_text("1000")
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        calls = self.calls()
        self.assertGreater(len(calls), 3)
        self.assertEqual({c["args"][1] for c in calls[1:-1]}, {"send"})
        self.assertNotIn("fallback", self.log())
        self.assertIn("gave up: every send failed; the conversation was cleared, and the next piece of work is in ",
                      self.log())
        self.assert_told(calls[-1])

    def test_agent_deck_refused_send_stops_once_someone_uses_the_conversation(self):
        self.use_agent_deck()
        (self.stub / "refusals").write_text("1000")
        (self.stub / "send-delivers").touch()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("gave up: the cleared conversation already has a message", self.log())
        self.assertEqual([c["args"][1] for c in self.calls()], ["command", "send"])

    def test_agent_deck_without_fleet_status_says_so_in_the_log(self):
        self.use_agent_deck()
        (self.stub / "send-fails").touch()
        (self.tmp / ".claude" / "fleet-status" / "fleet-status").unlink()
        self.start("--next-file", str(self.proposal), "--now")
        self.finished()
        self.assertIn("could not tell the human: ", self.log())

    def test_refuses_outside_a_session(self):
        env = {k: v for k, v in self.env.items() if k not in ("CMUX_SURFACE_ID", "CMUX_CLAUDE_PID")}
        r = self.start("--next-file", str(self.proposal), env=env)
        self.assertEqual(r.returncode, 2)
        self.assertIn("not in a cmux tab", r.stderr)

    def test_refuses_an_empty_proposal(self):
        self.proposal.write_text("\n")
        r = self.start("--next-file", str(self.proposal))
        self.assertEqual(r.returncode, 2)
        self.assertIn("the proposal is empty", r.stderr)


if __name__ == "__main__":
    unittest.main()
