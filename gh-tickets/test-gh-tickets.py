#!/usr/bin/env python3
"""Tests for gh-tickets, run against a stub `gh` that answers from fixed pages.

Run: python3 gh-tickets/test-gh-tickets.py
"""

import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "gh-tickets"


def issue(number, state="OPEN", kind=None, status=None, labels=()):
    return {
        "status": {"name": status} if status else None,
        "content": {
            "number": number, "title": f"Issue {number}", "url": f"https://github.com/o/r/issues/{number}",
            "state": state, "repository": {"nameWithOwner": "o/r"},
            "issueType": {"name": kind} if kind else None,
            "labels": {"nodes": [{"name": name} for name in labels]},
        },
    }


PAGE_1 = [
    issue(3, kind="Bug", status="Backlog", labels=["staging-failure", "P0"]),
    issue(1, kind="Task", status="Ready", labels=["bug"]),
    {"status": None, "content": {}},  # a draft item
    {"status": {"name": "Done"}, "content": {}},  # a pull request: the Issue fragment does not match
]
PAGE_2 = [
    issue(2, state="CLOSED", kind="Bug", status="Done", labels=["staging-failure"]),
    issue(4, kind="bug", status="backlog", labels=["Staging-Failure"]),
]

STUB = textwrap.dedent("""\
    #!/usr/bin/env python3
    import json, os, sys
    args = sys.argv[1:]
    with open(os.environ["STUB_LOG"], "a") as log:
        log.write(json.dumps(args) + "\\n")
    query = next(a for a in args if a.startswith("query="))
    kind = "organization" if "organization(login" in query else "user"
    cursor = next((a[7:] for a in args if a.startswith("cursor=")), None)
    pages = json.loads(os.environ["STUB_PAGES"])
    if kind != os.environ["STUB_KIND"]:
        print(json.dumps({"data": {kind: None}, "errors": [
            {"type": "NOT_FOUND", "path": [kind], "message": "Could not resolve to an owner"}]}))
        sys.exit(1)
    if not pages:
        print(json.dumps({"data": {kind: {"projectV2": None}}, "errors": [
            {"type": "NOT_FOUND", "path": [kind, "projectV2"], "message": "Could not resolve to a ProjectV2"}]}))
        sys.exit(1)
    index = 0 if cursor is None else int(cursor)
    if os.environ.get("STUB_PARTIAL") and index == 0:
        page = {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": pages[0]}
        print(json.dumps({"data": {kind: {"projectV2": {"items": page}}}, "errors": [
            {"type": "MAX_NODE_LIMIT_EXCEEDED", "path": [kind, "projectV2", "items"], "message": "resource limit"}]}))
        sys.exit(1)
    more = index + 1 < len(pages)
    page = {"pageInfo": {"hasNextPage": more, "endCursor": str(index + 1) if more else None}, "nodes": pages[index]}
    print(json.dumps({"data": {kind: {"projectV2": {"items": page}}}}))
""")


class GhTickets(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        bin_dir = Path(self.dir.name)
        stub = bin_dir / "gh"
        stub.write_text(STUB)
        stub.chmod(0o755)
        self.log = bin_dir / "calls.log"
        self.env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", STUB_LOG=str(self.log),
                        STUB_PAGES=json.dumps([PAGE_1, PAGE_2]), STUB_KIND="organization")

    def tearDown(self):
        self.dir.cleanup()

    def run_tool(self, *args, **env):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                                env=dict(self.env, **env))
        return result

    def numbers(self, *args, **env):
        result = self.run_tool("--project", "o/3", *args, **env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [issue["number"] for issue in json.loads(result.stdout)]

    def test_reads_every_page_and_keeps_open_issues_only(self):
        self.assertEqual(self.numbers(), [1, 3, 4])
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertIn("cursor=1", calls[1])
        self.assertIn("number=3", calls[0])

    def test_state_all_and_closed(self):
        self.assertEqual(self.numbers("--state", "all"), [1, 2, 3, 4])
        self.assertEqual(self.numbers("--state", "closed"), [2])

    def test_state_ignores_case(self):
        self.assertEqual(self.numbers("--state", "ALL"), [1, 2, 3, 4])
        self.assertEqual(self.numbers("--state", "Closed"), [2])
        self.assertEqual(self.numbers("--state", "OPEN"), [1, 3, 4])

    def test_a_partial_reply_with_errors_fails(self):
        result = self.run_tool("--project", "o/3", STUB_PARTIAL="1")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("resource limit", result.stderr)

    def test_type_ignores_case_and_never_reads_labels(self):
        self.assertEqual(self.numbers("--type", "BUG"), [3, 4])
        self.assertNotIn(1, self.numbers("--type", "Bug"))  # labelled bug, but its type is Task

    def test_every_label_must_be_present(self):
        self.assertEqual(self.numbers("--label", "staging-failure"), [3, 4])
        self.assertEqual(self.numbers("--label", "staging-failure", "--label", "P0"), [3])

    def test_status_ignores_case(self):
        self.assertEqual(self.numbers("--status", "Backlog"), [3, 4])
        self.assertEqual(self.numbers("--status", "ready", "--type", "task"), [1])

    def test_output_fields(self):
        result = self.run_tool("--project", "o/3", "--label", "p0")
        self.assertEqual(json.loads(result.stdout), [{
            "number": 3, "title": "Issue 3", "url": "https://github.com/o/r/issues/3", "repository": "o/r",
            "state": "open", "type": "Bug", "status": "Backlog", "labels": ["staging-failure", "P0"],
        }])

    def test_falls_back_to_a_user_project(self):
        self.assertEqual(self.numbers("--label", "p0", STUB_KIND="user"), [3])

    def test_missing_project_exits_2(self):
        result = self.run_tool("--project", "o/9", STUB_PAGES="[]")
        self.assertEqual(result.returncode, 2)
        self.assertIn("cannot read project o/9", result.stderr)

    def test_bad_project_argument_exits_2(self):
        result = self.run_tool("--project", "o")
        self.assertEqual(result.returncode, 2)
        self.assertIn("<owner>/<number>", result.stderr)

    def test_table(self):
        result = self.run_tool("--project", "o/3", "--label", "p0", "--format", "table")
        lines = result.stdout.splitlines()
        self.assertTrue(lines[0].startswith("#"))
        self.assertIn("o/r#3", lines[1])
        self.assertIn("staging-failure,P0", lines[1])


if __name__ == "__main__":
    unittest.main()
