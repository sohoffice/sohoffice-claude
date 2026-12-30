#!/usr/bin/env python3
"""Tests for doc-items, run on documents written to a temporary folder.

Run: python3 doc-items/test-doc-items.py
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "doc-items"

DESIGN = """\
# SYS-000 Design

- [Clock](#clock)

## Clock

The clock's own text.

#### SYS-DD-01 One clock

It is decided that there is one clock.

- Reason: SYS-DD-02 depends on it.

### Zones

Zones are fixed.

#### SYS-DD-02

It is decided that zones are fixed.

## Storage

Storage comes first.

- **SYS-DD-03** It is decided to store rows.
  - Reason: rows are small.

  A paragraph of the same item.
- **SYS-DD-04**（備註）store dates as text.
- A plain bullet about **SYS-DD-03**.

Text after the list.

## Examples

```markdown
#### SYS-DD-90 Not an item
- **SYS-DD-91** Not an item either
```

## <a id="old-name"></a>Limits (v1.2)

#### <a id="sys-dd-05"></a>SYS-DD-05 Anchored

Anchored text.
"""

TESTING = """\
# Testing

## Cases

| ID | Case | Result |
| :--- | :--- | :--- |
| SYS-TC-01 | the first | ok |
| **SYS-TC-02** | the second | ok |
| [SYS-DD-01](design.md) | a mention | - |

- **SYS-DD-03** is verified by review.
"""


def block(size):
    return "word " * (size // 5)


BIG = f"""\
# Big

## Work

#### BIG-DD-01 A large one

It is decided to be large.

- **The layout.** {block(3000)}
  - **Inner one.** {block(200)}
- **The layout of the tail**: {block(3000)}
- **Justification**: {block(3000)}

A closing paragraph.

#### BIG-DD-02 Only a table

| A | B |
| :--- | :--- |
""" + f"| 1 | {block(100)} |\n" * 100 + f"""
## Long section

Opening words.

### First child

{block(5000)}

#### BIG-DD-03 Inside a child

{block(5000)}

### Second child

{block(5000)}
"""


class DocItems(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.write("design.md", DESIGN)
        self.write("testing.md", TESTING)

    def write(self, name, text):
        path = self.root / "docs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def run_it(self, *args, cwd=None):
        return subprocess.run([sys.executable, "-B", SCRIPT, *args], cwd=cwd or self.root, capture_output=True,
                              text=True, encoding="utf-8")

    def ok(self, *args, cwd=None):
        done = self.run_it(*args, cwd=cwd)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout

    def fails(self, *args):
        done = self.run_it(*args)
        self.assertEqual(done.returncode, 1)
        return done.stderr

    # read: where each kind of item begins and ends

    def test_heading_item_ends_at_a_higher_heading(self):
        self.assertEqual(self.ok("read", "SYS-DD-01"),
                         "<!-- docs/design.md:9-13 -->\n#### SYS-DD-01 One clock\n\n"
                         "It is decided that there is one clock.\n\n- Reason: SYS-DD-02 depends on it.\n")

    def test_bullet_item_keeps_its_indented_text_only(self):
        out = self.ok("read", "design.md#SYS-DD-03")
        self.assertIn("rows are small", out)
        self.assertIn("A paragraph of the same item.", out)
        self.assertNotIn("SYS-DD-04", out)
        self.assertNotIn("Text after the list", out)

    def test_bullet_item_ends_at_a_plain_bullet_and_may_be_followed_by_chinese(self):
        self.assertEqual(self.ok("read", "SYS-DD-04"),
                         "<!-- docs/design.md:31 -->\n- **SYS-DD-04**（備註）store dates as text.\n")

    def test_anchor_before_the_id(self):
        self.assertIn("Anchored text.", self.ok("read", "SYS-DD-05"))

    def test_table_row_comes_with_the_header(self):
        for wanted, text in (("SYS-TC-01", "the first"), ("SYS-TC-02", "the second")):
            out = self.ok("read", wanted).splitlines()
            self.assertEqual(out[1:3], ["| ID | Case | Result |", "| :--- | :--- | :--- |"])
            self.assertIn(text, out[3])
            self.assertEqual(len(out), 4)

    def test_several_items_and_any_case(self):
        out = self.ok("read", "sys-dd-02", "SYS-DD-01")
        self.assertLess(out.index("SYS-DD-02"), out.index("One clock"))

    # read: IDs that are not there, or there twice

    def test_unknown_id_fails_and_the_others_are_still_read(self):
        done = self.run_it("read", "SYS-DD-99", "SYS-DD-01")
        self.assertEqual(done.returncode, 1)
        self.assertIn("no work item SYS-DD-99", done.stderr)
        self.assertIn("One clock", done.stdout)

    def test_code_blocks_and_the_top_heading_define_nothing(self):
        for wanted in ("SYS-DD-90", "SYS-DD-91", "SYS-000"):
            self.assertIn(f"no work item {wanted}", self.fails("read", wanted))

    def test_repeated_id_prints_every_definition(self):
        out = self.ok("read", "SYS-DD-03")
        self.assertIn("docs/design.md:27-30", out)
        self.assertIn("docs/testing.md:11", out)
        self.assertNotIn("design.md", self.ok("read", "testing.md#SYS-DD-03"))

    def test_large_repeated_id_lists_the_places(self):
        self.write("a.md", f"# A\n\n#### X-1 First\n\n{block(5000)}\n")
        self.write("b.md", f"# B\n\n#### X-1 Second\n\n{block(5000)}\n")
        out = self.ok("read", "X-1")
        self.assertIn("X-1 is defined 2 times", out)
        self.assertIn("docs/a.md:3", out)
        self.assertIn("docs/b.md:3", out)
        self.assertNotIn("word word", out)
        self.assertIn("word word", self.ok("read", "b.md#X-1"))
        self.assertIn("defined 2 times", self.fails("read", "X-1#1"))

    def test_large_repeated_id_in_one_document_is_read_by_its_line(self):
        self.write("a.md", f"# A\n\n## X-1 First\n\n{block(5000)}\n\n## X-1 Second\n\n- **Why.** {block(5000)}\n")
        for wanted in ("X-1", "a.md#X-1"):
            out = self.ok("read", wanted)
            self.assertIn("defined 2 times", out)
            self.assertIn("docs/a.md:7", out)
            self.assertNotIn("word word", out)
        out = self.ok("read", "docs/a.md:7")
        self.assertIn("Second", out)
        self.assertNotIn("First", out)
        self.assertNotIn("Second", self.ok("read", "a.md:7#why"))
        self.assertEqual(self.ok("read", "--full", "X-1").count("## X-1"), 2)
        self.assertIn("begins at docs/a.md:6", self.fails("read", "a.md:6"))

    def test_bullet_item_ends_at_a_code_block_that_is_not_indented(self):
        self.write("a.md", "# A\n\n- **X-1** One.\n\n  ```\n- inside\n  ```\n\n  Still X-1.\n\n```\noutside\n```\n")
        out = self.ok("read", "X-1")
        self.assertIn("- inside", out)
        self.assertIn("Still X-1.", out)
        self.assertNotIn("outside", out)

    def test_large_table_row_is_cut(self):
        self.write("a.md", f"# A\n\n| ID | Text |\n| :--- | :--- |\n| X-1 | {block(10000)} |\n| X-2 | {block(5000)} |\n")
        self.write("b.md", f"# B\n\n| X-2 | {block(5000)} |\n")
        out = self.ok("read", "X-1")
        self.assertLess(len(out), 1000)
        self.assertIn("| ID | Text |", out)
        self.assertIn("docs/a.md:5, 9.", out)
        self.assertGreater(len(self.ok("read", "--full", "X-1")), 10000)
        self.assertIn("docs/a.md:6", self.ok("read", "X-2"))  # two rows, together over the limit
        self.assertIn("| X-2 |", self.ok("read", "a.md:6"))
        self.assertIn("has no subtopics", self.fails("read", "X-1#1"))

    # read: large items

    def test_large_item_lists_every_part(self):
        self.write("big.md", BIG)
        out = self.ok("read", "BIG-DD-01")
        self.assertLess(len(out), 1200)
        self.assertIn("It is decided to be large.", out)
        names = [line.split("KB  ")[1] for line in out.splitlines() if "KB  " in line]
        self.assertEqual(names, ["The layout", "The layout of the tail", "Justification", "A closing paragraph."])
        self.assertGreater(len(self.ok("read", "--full", "BIG-DD-01")), 9000)

    def test_one_part_by_number_or_name(self):
        self.write("big.md", BIG)
        by_name = self.ok("read", "BIG-DD-01#the layout")  # the whole name wins over the longer one
        self.assertEqual(by_name, self.ok("read", "BIG-DD-01#1"))
        self.assertIn("Inner one", by_name)
        self.assertNotIn("tail", by_name)
        self.assertIn("Justification", self.ok("read", "BIG-DD-01#justif"))
        self.assertIn("It is decided", self.ok("read", "BIG-DD-01#0"))
        self.assertIn("has no subtopic “nothing”", self.fails("read", "BIG-DD-01#nothing"))
        self.assertIn("2 subtopics of BIG-DD-01 match", self.fails("read", "BIG-DD-01#the"))

    def test_large_item_without_parts_says_where_it_is(self):
        self.write("big.md", BIG)
        self.assertIn("no parts found", self.ok("read", "BIG-DD-02"))

    # read: sections

    def test_section_text_without_its_items(self):
        out = self.ok("read", "design.md#clock")
        self.assertIn("The clock's own text.", out)
        self.assertIn("Zones are fixed.", out)
        self.assertNotIn("It is decided", out)
        self.assertIn("left out: 1 work item, SYS-DD-01", out)

    def test_section_by_anchor_title_or_item(self):
        for wanted in ("limits-v12", "Limits (v1.2)", "limits"):
            self.assertIn("## <a id", self.ok("read", f"docs/design.md#{wanted}"))
        self.assertIn("One clock", self.ok("read", "design.md#sys-dd-01"))
        self.assertIn("no section or work item “none”", self.fails("read", "design.md#none"))
        self.assertIn("no document other.md", self.fails("read", "other.md#clock"))

    def test_section_inside_an_item_keeps_its_text(self):
        self.write("log.md", "# Log\n\n### L-1 Probes\n\n#### Round one\n\nWhat was found.\n\n#### Round two\n\nMore.\n")
        out = self.ok("read", "log.md#round-one")
        self.assertIn("What was found.", out)
        self.assertNotIn("More.", out)

    def test_large_section_lists_its_children(self):
        self.write("big.md", BIG)
        out = self.ok("read", "big.md#long-section")
        self.assertIn("Opening words.", out)
        self.assertRegex(out, r"1 +4\.9 KB  First child  \(and 1 work item\)")
        self.assertRegex(out, r"2 +4\.9 KB  Second child\n")
        self.assertIn("### Second child", self.ok("read", "big.md#long-section#2"))

    # index

    def test_index_of_all_documents(self):
        out = self.ok("index", cwd=self.root / "docs")
        self.assertRegex(out, r"design\.md  \d\.\d KB, 5 work items")
        self.assertRegex(out, r" 5 .* 2  Clock  \[SYS-DD\]")
        self.assertRegex(out, r" 0  Examples")
        self.assertNotIn("Zones", out)

    def test_index_of_one_document_lists_child_sections(self):
        self.assertRegex(self.ok("index", "design.md"), r" 1    Zones  \[SYS-DD\]")

    def test_index_lists_the_levels_a_document_uses(self):
        self.write("deep.md", "# D\n\n#### Requirements\n\n##### REQ-1 One\n\n##### Notes\n")
        self.write("tops.md", "# One\n\n# Two\n")
        self.write("bare.md", "# B\n\n- **BARE-1** One.\n")
        out = self.ok("index")
        self.assertRegex(out, r" 1  Requirements  \[REQ\]")
        self.assertNotIn("Notes", out)
        self.assertRegex(out, r" 0  One\n.* 0  Two")
        self.assertIn("1 work items  [BARE]", out)
        self.assertIn("Notes", self.ok("index", "deep.md"))
        self.assertIn("Notes", self.ok("index", "--full"))

    def test_long_index_lists_a_level_higher(self):
        for n in range(4):
            self.write(f"many/{n}.md", "# Many\n" + "".join(f"\n## Section {i}\n\n### Child {i}\n" for i in range(100)))
        out = self.ok("index")
        self.assertIn("docs/many/3.md", out)
        self.assertNotIn("Section 1", out)
        self.assertIn("Section 99", self.ok("index", "--full"))
        out = self.ok("index", "many/3.md")
        self.assertIn("Section 99", out)
        self.assertNotIn("Child 1", out)
        self.assertIn("Child 7", self.ok("index", "many/3.md", "section 7"))

    def test_index_of_a_section_or_prefix(self):
        out = self.ok("index", "design.md", "clock")
        self.assertRegex(out, r"(?m)^SYS-DD-01  9  0\.1 KB  One clock$")
        self.assertRegex(out, r"(?m)^SYS-DD-02  19  0\.1 KB  It is decided that zones are fixed\.$")
        self.assertIn("— line 15: Zones", out)
        self.assertNotIn("SYS-DD-03", out)
        out = self.ok("index", "design.md", "sys-dd")
        self.assertEqual(out.count("SYS-DD-"), 5)

    def test_index_indents_an_item_inside_another(self):
        self.write("stories.md", "# S\n\n## All\n\n### US-1 Play\n\n- **REQ-1** One.\n- **REQ-2** Two.\n")
        self.assertRegex(self.ok("index", "stories.md", "all"), r"\nUS-1 .*\n  REQ-1 .*\n  REQ-2 ")
        self.assertIn("REQ-2", self.ok("read", "US-1"))

    def test_index_of_many_items_lists_the_sections_that_hold_them(self):
        items = "".join(f"\n- **M-{n}** {block(70)}\n" for n in range(100))
        self.write("many.md", f"# M\n\n## All\n\n### One\n{items}\n### Two\n\nNone.\n")
        out = self.ok("index", "many.md", "M-")
        self.assertIn("100 work items", out)
        self.assertIn("One", out)
        self.assertNotIn("Two", out)
        self.assertIn("M-99", self.ok("index", "--full", "many.md", "M-"))

    def test_index_of_a_section_without_items(self):
        self.assertIn("doc-items read 'docs/design.md#examples'", self.fails("index", "design.md", "examples"))

    # check

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                        *args], cwd=self.root, check=True, capture_output=True)

    def commit(self, message="docs"):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def based(self, **documents):
        """A repository whose main holds these documents, on a branch cut from it."""
        self.git("init", "-q", "-b", "main")
        for name, text in documents.items():
            self.write(f"{name}.md", text)
        self.commit()
        self.git("checkout", "-q", "-b", "work")

    def over(self, *args):
        """What `check` lists, where it fails for the size of work items."""
        done = self.run_it("check", *args)
        self.assertEqual(done.returncode, 1)
        self.assertIn("over 8 KB", done.stderr)
        return done.stdout

    def test_check_lists_the_items_over_the_limit(self):
        self.assertIn("none of 8 work items is over 8 KB", self.ok("check"))
        self.write("big.md", BIG)
        out = self.over()
        self.assertRegex(out, r"(?m)^docs/big\.md:5  9\.\d KB  BIG-DD-01$")
        self.assertRegex(out, r"(?m)^docs/big\.md:16  \d+\.\d KB  BIG-DD-02$")
        self.assertEqual(len(out.splitlines()), 2)

    def test_check_limit_is_exact(self):
        head = "# A\n\n#### X-1 One\n\n"
        room = 8 * 1024 - len("#### X-1 One\n\n") - 1
        self.write("a.md", head + "x" * room + "\n")
        self.ok("check")
        self.write("a.md", head + "x" * (room + 1) + "\n")
        self.assertIn("X-1", self.over())

    def test_check_counts_an_item_without_those_inside_it(self):
        requirements = "".join(f"- **REQ-{n}** {block(3000)}\n" for n in range(4))
        self.write("stories.md", f"# S\n\n### US-1 Play\n\n{requirements}")
        self.ok("check")
        self.write("stories.md", f"# S\n\n### US-1 Play\n\n{block(9000)}\n\n{requirements}- **REQ-9** {block(9000)}\n")
        self.assertEqual([line.split()[-1] for line in self.over().splitlines()], ["US-1", "REQ-9"])

    def test_check_counts_a_table_row_only_where_it_defines_the_id(self):
        self.write("terms.md", f"# T\n\n| ID | Term |\n| :--- | :--- |\n| T-1 | {block(9000)} |\n"
                               f"| SYS-DD-01 | {block(9000)} |\n")
        self.assertRegex(self.over(), r"^docs/terms\.md:5  8\.\d KB  T-1\n$")

    def test_check_counts_a_table_row_inside_an_item_by_itself(self):
        rows = "".join(f"| REQ-{n} | {block(3000)} |\n" for n in range(4))
        self.write("stories.md", f"# S\n\n## US-1 Play\n\n| ID | Text |\n| :--- | :--- |\n{rows}")
        self.ok("check")

    def test_check_against_a_base_lets_the_old_ones_be(self):
        self.based(big=BIG, a=f"# A\n\n#### X-1 One\n\n{block(5000)}\n")
        self.assertIn("2 that already were", self.ok("check", "--base", "main"))
        self.write("big.md", BIG.replace("It is decided to be large.", "It is large."))  # smaller, still too large
        self.ok("check", "--base", "main")
        self.write("big.md", BIG.replace("to be large.", "to be larger."))
        self.write("a.md", f"# A\n\n#### X-1 One\n\n{block(9000)}\n\n#### X-2 Two\n\n{block(9000)}\n")
        out = self.over("--base", "main")
        self.assertRegex(out, r"BIG-DD-01  1 byte larger\n")
        self.assertRegex(out, r"X-1  4000 bytes larger\n")
        self.assertRegex(out, r"X-2  new\n")
        self.assertNotIn("BIG-DD-02", out)
        self.commit()
        self.assertEqual(self.over("--base", "main"), out)

    def test_check_follows_an_item_to_another_document(self):
        self.based(big=BIG)
        (self.root / "docs/big.md").rename(self.root / "docs/moved.md")
        self.ok("check", "--base", "main")

    def test_check_finds_another_definition_of_an_old_id(self):
        one = f"#### X-1 One\n\n{block(10000)}\n"
        self.based(a=f"# A\n\n{one}")
        other = one.replace("One", "Two").replace(block(10000), block(9000))
        self.write("b.md", f"# B\n\n{other}")
        self.assertRegex(self.over("--base", "main"), r"^docs/b\.md:3  8\.\d KB  X-1  new\n$")
        (self.root / "docs/b.md").unlink()
        self.write("a.md", f"# A\n\n{one}\n{other}")
        self.assertRegex(self.over("--base", "main"), r"^docs/a\.md:7  8\.\d KB  X-1  new\n$")

    def test_check_compares_with_where_the_branch_began(self):
        self.based(big=BIG)
        self.git("checkout", "-q", "main")
        self.write("big.md", "# Big\n\n#### BIG-DD-01 Split\n")
        self.commit()
        self.git("checkout", "-q", "work")
        self.ok("check", "--base", "main")

    def test_check_ignores_how_lines_end(self):
        self.based(big=BIG.replace("\n", "\r\n"))
        self.write("big.md", BIG.replace("to be large.", "to be larger."))
        self.assertIn("1 byte larger", self.over("--base", "main"))

    def test_check_without_the_base(self):
        self.write("big.md", BIG)
        self.assertIn("git", self.fails("check", "--base", "main"))  # not a repository
        self.based()
        self.assertIn("nowhere", self.fails("check", "--base", "nowhere"))
        self.git("checkout", "-q", "--orphan", "other")
        self.commit("a root of its own")
        self.assertIn("no commit in common with main", self.fails("check", "--base", "main"))

    # folders

    def test_docs_folder(self):
        self.assertIn("One clock", self.ok("read", "--docs", str(self.root / "docs"), "SYS-DD-01", cwd="/"))
        empty = self.root / "empty"
        empty.mkdir()
        (empty / ".git").mkdir()
        done = self.run_it("index", cwd=empty)
        self.assertEqual(done.returncode, 1)
        self.assertIn("no docs/ folder", done.stderr)


if __name__ == "__main__":
    unittest.main()
