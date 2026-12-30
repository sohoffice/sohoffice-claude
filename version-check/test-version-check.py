#!/usr/bin/env python3
"""Tests for version-check, with a temporary home folder, canned lookups and a GitHub kept in memory: nothing here uses
the network, runs a tool or touches the installed files.

Run: python3 -B version-check/test-version-check.py
"""

import contextlib
import datetime
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("version_check", str(HERE / "version-check"))
check = importlib.util.module_from_spec(importlib.util.spec_from_loader("version_check", loader))
loader.exec_module(check)

ROW = "| Claude API ID | `claude-fable-5-2` | `claude-opus-5-6` | `claude-sonnet-5-6` | `claude-haiku-4-5-20251001` |"


class World(unittest.TestCase):
    """One machine on which everything is up to date; each test changes what it needs."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.home)
        self.installed = {"claude": "2.1.358 (Claude Code)", "codex": "codex-cli 0.180.0"}
        self.latest = {"@anthropic-ai/claude-code": "2.1.358", "@openai/codex": "0.180.0"}
        self.offered = ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-sol"]
        self.page = f"# Models\n{ROW}\n"
        self.issues, self.closed, self.offline, self.calls = {}, {}, False, 0
        self.fetched_at(time.time())
        self.reviewer("gpt-6.2-sol")
        self.transcript("a/new.jsonl", "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-4-5-20251001")
        env = {"HOME": str(self.home), "PATH": "/nowhere", "SOHOFFICE_MACHINE": "one"}
        for patch in (mock.patch.dict(os.environ, env, clear=True), mock.patch.object(check, "run", self.run_command),
                      mock.patch.object(check, "fetch", self.fetch)):
            patch.start()
            self.addCleanup(patch.stop)

    def write(self, path, text):
        path = self.home / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def fetched_at(self, seconds):
        at = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(seconds))
        self.write(".codex/models_cache.json", json.dumps({"fetched_at": f"{at}.858565018Z"}))

    def reviewer(self, model):
        self.write(".claude/skills/pr-review/reviewers.json", json.dumps(
            {"reviewers": [{"tool": "codex", "model": model}, {"tool": "claude", "model": "opus"}]}))

    def transcript(self, name, *models, age=0):
        """A transcript whose answers are `age` days old, in a file written now."""
        at = time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() - age * 86400))
        lines = [json.dumps({"type": "assistant", "message": {"model": model}, "timestamp": at}, separators=(",", ":"))
                 for model in models]
        return self.write(f".claude/projects/{name}", "\n".join(lines) + "\n")

    def fetch(self, url):
        self.calls += 1
        if url == check.MODELS_PAGE:
            if self.page is None:
                raise OSError("no network")
            return self.page
        package = url.split("/-/package/")[1].rsplit("/", 1)[0]
        return json.dumps({"latest": self.latest[package], "alpha": "9.9.9"})

    def run_command(self, *command, stdin=None):
        if command[0] == "gh":
            return self.github(command[2], command, stdin)
        if command[1] == "--version":
            if not self.installed.get(command[0]):
                raise FileNotFoundError(command[0])
            return self.installed[command[0]]
        self.assertEqual(command, ("codex", "debug", "models"))
        return json.dumps({"models": [{"slug": s, "visibility": "list"} for s in self.offered]
                           + [{"slug": "gpt-9-sol", "visibility": "hide"}]})

    def github(self, verb, command, stdin):
        if self.offline:
            raise OSError("no network")
        if verb == "list":
            self.assertIn("@me", command)
            return json.dumps([{"number": n, "body": body} for n, body in self.issues.items()])
        if verb == "create":
            new = max([*self.issues, *self.closed, 100]) + 1
            self.issues[new] = stdin
            return f"https://github.com/{check.REPO}/issues/{new}\n"
        issue = int(command[3])
        if verb == "edit":
            self.issues[issue] = stdin
        else:
            self.assertEqual(verb, "close")
            self.closed[issue] = self.issues.pop(issue)
        return ""

    def go(self, *args, day=0, machine="one"):
        """Run the script on a day, on a machine; returns its exit code and keeps its output."""
        class Date(datetime.date):
            @classmethod
            def today(cls):
                return cls(2026, 12, 30) + datetime.timedelta(days=day)

        out = io.StringIO()
        with mock.patch.object(check.datetime, "date", Date), mock.patch.object(sys, "argv", ["version-check", *args]), \
                mock.patch.dict(os.environ, {"SOHOFFICE_MACHINE": machine}), contextlib.redirect_stdout(out):
            code = check.main()
        self.out = out.getvalue()
        return code

    def the_issue(self):
        self.assertEqual(len(self.issues), 1, self.issues)
        return next(iter(self.issues.values()))


class ItemsTest(World):
    def test_everything_up_to_date_opens_nothing(self):
        self.assertEqual(self.go(), 0)
        self.assertEqual((self.issues, self.closed), ({}, {}))
        self.assertEqual(self.out.count(": current: "), 6)

    def test_reviewer_model_behind(self):
        self.reviewer("gpt-6.1-sol")
        self.go()
        self.assertRegex(self.the_issue(), r"\| Codex reviewer 的模型 \| `gpt-6.1-sol` \| `gpt-6.2-sol` \| 由 Owner 決定")
        self.assertNotIn("Codex CLI", self.the_issue())

    def test_codex_behind_compares_numbers_not_text(self):
        self.installed["codex"] = "codex-cli 0.99.0"
        self.go()
        self.assertIn("| Codex CLI | 0.99.0 | 0.180.0 | `codex update` |", self.the_issue())

    def test_a_version_newer_than_the_latest_is_not_behind(self):
        self.installed["codex"] = "codex-cli 0.181.0-alpha.34"
        self.go()
        self.assertEqual(self.issues, {})

    def test_claude_code_behind_counts_once_a_day_passed_without_an_update(self):
        self.latest["@anthropic-ai/claude-code"] = "2.1.359"
        self.go()
        self.assertEqual(self.issues, {})
        self.installed["claude"], self.latest["@anthropic-ai/claude-code"] = "2.1.359 (Claude Code)", "2.1.360"
        self.go(day=1)
        self.assertEqual(self.issues, {})
        self.go(day=2)
        self.assertIn("| Claude Code | 2.1.359 | 2.1.360 | `claude update` |", self.the_issue())

    def test_claude_code_behind_since_today_does_not_keep_an_issue_open(self):
        self.installed["codex"] = "codex-cli 0.174.0"
        self.go()
        self.installed["codex"], self.latest["@anthropic-ai/claude-code"] = "codex-cli 0.180.0", "2.1.359"
        self.go(day=1)
        self.assertEqual((self.issues, list(self.closed)), ({}, [101]))

    def test_alias_behind_once_every_recent_answer_is_later_than_the_newest_model(self):
        self.transcript("a/new.jsonl", "claude-opus-5-5", "claude-sonnet-5-6", "claude-sonnet-5-5")
        for day in (0, 7):
            self.go(day=day)
            self.assertIn("`opus` 別名: behind", self.out)
            self.assertEqual(self.issues, {})
        self.go(day=8)
        self.assertIn("| `opus` 別名 | `claude-opus-5-5` | `claude-opus-5-6` |", self.the_issue())
        self.assertNotIn("sonnet", self.the_issue())
        self.assertIn("`haiku` 別名: unused", self.out)

    def test_old_transcripts_and_quoted_models_do_not_count(self):
        self.transcript("a/new.jsonl", "claude-opus-5-5")
        old = self.transcript("a/old.jsonl", "claude-opus-5-6")
        os.utime(old, (time.time() - 8 * 86400,) * 2)
        self.write(".claude/projects/b/quoted.jsonl",
                   '{"type":"user","toolUseResult":{"model":"claude-opus-5-6"}}\n{"type":"assistant","message":{"mod')
        self.transcript("a/open-for-weeks.jsonl", "claude-opus-5-6", age=8)
        self.assertEqual(check.used_models(), {"claude-opus-5-5"})

    def test_only_the_end_of_a_long_transcript_is_read(self):
        self.transcript("a/new.jsonl", "claude-opus-5-5", *["claude-opus-5-6"] * 9)
        with mock.patch.object(check, "TAIL", 300):
            self.assertEqual(check.used_models(), {"claude-opus-5-6"})

    def test_a_date_is_not_part_of_a_version(self):
        self.assertEqual(check.newest_claude(["claude-haiku-4-5-20251001", "claude-opus-4-20250514", "claude-opus-5-6[1m]",
                                              "<synthetic>"]), {"haiku": "4-5", "opus": "5-6"})


class UnknownTest(World):
    def test_a_failed_lookup_is_said_and_the_others_go_on(self):
        self.page = None
        self.installed["codex"] = "codex-cli 0.174.0"
        self.go()
        self.assertIn("| Codex CLI | 0.174.0 | 0.180.0 |", self.the_issue())
        self.assertIn("| `opus` 別名 | 查不到 | 查不到 | 讀不到官方的 Claude 模型頁 |", self.the_issue())
        self.assertNotIn("no network", self.the_issue())
        self.assertIn("no network", self.out)

    def test_a_lookup_that_keeps_failing_opens_an_issue_on_the_third_day(self):
        self.page = "a page in another format"
        for day in (0, 1):
            self.go(day=day)
            self.assertEqual(self.issues, {})
            self.assertIn("`opus` 別名: unknown: 官方的 Claude 模型頁裡找不到 opus", self.out)
        self.go(day=2)
        self.assertIn("找不到 opus", self.the_issue())

    def test_a_lookup_that_works_again_starts_over(self):
        page, self.page = self.page, None
        self.go()
        self.page = page
        self.go(day=1)
        self.page = None
        self.go(day=2)
        self.assertEqual(self.issues, {})

    def test_a_failed_lookup_does_not_restart_the_days_an_item_was_behind(self):
        self.transcript("a/new.jsonl", "claude-opus-5-5")
        self.go()
        page, self.page, self.offline = self.page, None, True
        self.assertEqual(self.go(day=6), 1)
        self.page, self.offline = page, False
        self.go(day=6)
        self.assertEqual(self.issues, {})
        self.go(day=8)
        self.assertIn("| `opus` 別名 | `claude-opus-5-5` | `claude-opus-5-6` |", self.the_issue())

    def test_codex_s_old_list_is_not_trusted(self):
        self.reviewer("gpt-6.1-sol")
        self.fetched_at(time.time() - 2 * 86400)
        self.go()
        self.assertIn("Codex reviewer 的模型: unknown: Codex 的模型清單不是最新的", self.out)

    def test_other_causes(self):
        for change, text in ((lambda: (self.home / ".codex/models_cache.json").unlink(), "讀不到 Codex 的模型清單"),
                             (lambda: self.reviewer("gpt-6.-sol"), "讀不到 pr-review 設定的模型"),
                             (lambda: self.installed.update(claude=None), "讀不到這台機器安裝的版本"),
                             (lambda: self.latest.update({"@openai/codex": "new"}), "查不到官方發布的最新版本")):
            change()
            self.go("--dry-run")
            self.assertIn(f"unknown: {text}", self.out)

    def test_an_unexpected_error_is_reported_and_the_others_go_on(self):
        self.installed["codex"] = "codex-cli 0.174.0"
        with mock.patch.object(check, "used_models", side_effect=FileNotFoundError("/a/path")):
            self.assertEqual(self.go(), 0)
        self.assertIn("| Codex CLI | 0.174.0 | 0.180.0 |", self.the_issue())
        self.assertIn("| `opus` 別名 | 查不到 | 查不到 | 檢查時發生錯誤", self.the_issue())
        self.assertNotIn("/a/path", self.the_issue())
        self.assertIn("/a/path", self.out)

    def test_a_family_codex_no_longer_offers(self):
        self.offered = ["gpt-7-astra"]
        self.go()
        self.assertIn("unknown: Codex 的模型清單裡沒有 sol 系列", self.out)


class IssueTest(World):
    def setUp(self):
        super().setUp()
        self.installed["codex"] = "codex-cli 0.174.0"

    def test_once_a_day(self):
        self.go()
        calls = self.calls
        self.assertEqual(self.go(), 0)
        self.assertEqual((self.calls, self.out), (calls, ""))
        self.go("--force")
        self.assertGreater(self.calls, calls)
        self.assertIn("#101 is up to date", self.out)

    def test_two_machines_share_one_issue_which_closes_when_both_are_up_to_date(self):
        self.go()
        (self.home / ".claude/version-check/state.json").unlink()
        self.go(machine="two")
        self.assertEqual(set(check.sections(self.the_issue())), {"one", "two"})
        self.installed["codex"] = "codex-cli 0.180.0"
        self.go(day=1)
        self.assertIn("## one\n\n沒有要處理的項目。", self.the_issue())
        self.assertIn("| Codex CLI | 0.174.0 |", self.the_issue())
        self.go(day=2, machine="two")
        self.assertEqual((self.issues, list(self.closed)), ({}, [101]))

    def test_a_machine_that_is_up_to_date_adds_nothing_to_an_open_issue(self):
        self.go()
        before = dict(self.issues)
        self.installed["codex"] = "codex-cli 0.180.0"
        self.go(day=1, machine="two")
        self.assertEqual(self.issues, before)

    def test_text_others_wrote_in_the_issue_stays(self):
        self.go()
        self.issues[101] = "筆記\r\n" + self.issues[101].replace("\n", "\r\n") + "\r\n決定"
        self.installed["codex"] = "codex-cli 0.175.0"
        self.go(day=1)
        self.assertRegex(self.the_issue(), r"(?s)^筆記\n.*0\.175\.0.*決定$")
        self.assertNotIn("0.174.0", self.the_issue())

    def test_other_issues_are_left_alone(self):
        self.issues[7] = "模型的版本落後"
        self.go()
        self.assertEqual((self.issues[7], len(self.issues)), ("模型的版本落後", 2))

    def test_two_issues_opened_at_the_same_moment_become_one(self):
        plain = self.github

        def github(verb, command, stdin):
            url = plain(verb, command, stdin)
            if verb == "create":  # another machine opened one just before, which the first listing did not show
                other = check.section("two", [check.Item("Codex CLI", "behind", "1", "2", "x")])
                self.issues[50] = f"{check.INTRO}\n{other}\n"
            return url

        with mock.patch.object(self, "github", github):
            self.go()
        self.assertEqual((list(self.issues), list(self.closed)), ([50], [101]))
        self.assertEqual(set(check.sections(self.issues[50])), {"one", "two"})

    def test_a_second_issue_left_by_a_run_that_failed_is_closed_by_the_next(self):
        self.go()
        self.issues[102] = self.issues[101]
        self.go(day=1)
        self.assertEqual((list(self.issues), list(self.closed)), ([101], [102]))

    def test_github_out_of_reach_is_tried_again_on_the_next_run(self):
        self.offline = True
        self.assertEqual(self.go(), 1)
        self.assertIn("not reported", self.out)
        self.offline = False
        self.assertEqual(self.go(), 0)
        self.the_issue()

    def test_dry_run_writes_nothing(self):
        self.go("--dry-run")
        self.assertEqual(self.issues, {})
        self.assertFalse((self.home / ".claude/version-check").exists())
        self.assertIn("would open an issue", self.out)
        self.assertIn("| Codex CLI | 0.174.0 |", self.out)

    def test_machine_label(self):
        with mock.patch.dict(os.environ, {"SOHOFFICE_MACHINE": ""}):
            self.assertIn(check.machine(), ("Mac", "Linux"))
            self.write(".config/sohoffice-claude/machine", "agent host\n")
            self.assertEqual(check.machine(), "agent-host")


if __name__ == "__main__":
    unittest.main()
