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


ANCHORED = """\
# Anchored

## Map

The map's own text.

<a id="map-dd-01"></a>**MAP-DD-01 One map.** It is decided to draw one map.

A second paragraph, of the same decision.

**Amended (v2).** Still the same decision.

```
# not a heading
---
<a id="map-dd-90"></a>**MAP-DD-90 Not an item.**
```

| Zone | Size |
| :--- | :--- |
| north | 1 |

- *Justification:* one is enough.
- *Requirement Links:*
  - MAP-REQ-01

| MAP-REQ-01 | a row after the links |

From v3 it also holds the sea.

**Status:** accepted.

**Dragging the map: by hand** ([MAP-DD-01](#map-dd-01)). Text of the section, **not a label**: a mention.

<a id="map-dd-02"></a>**MAP-DD-02** It is decided to zoom.

---

After the rule.

<a id="map-dd-03"></a>**MAP-DD-03 The last.** It is decided to stop.

### Notes

<a id="map-size"></a>**Size plan** (MAP-DD-03). Not an item.

**MAP-DD-04 No anchor.** Not an item either.

- **MAP-DD-05** A bullet.
<a id="map-dd-06"></a>**MAP-DD-06 Right after a bullet.** Not the bullet's.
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

    def test_anchored_paragraph_keeps_the_text_of_its_decision_only(self):
        self.write("map.md", ANCHORED)
        out = self.ok("read", "MAP-DD-01")
        for text in ("A second paragraph", "**Amended (v2).**", "MAP-DD-90", "| north | 1 |", "- MAP-REQ-01",
                     "From v3", "**Status:** accepted."):
            self.assertIn(text, out)
        self.assertNotIn("Dragging", out)
        self.assertNotIn("The map's own text", out)
        self.assertIn("**Dragging the map: by hand**", self.ok("read", "map.md#map"))
        self.assertNotIn("rule", self.ok("read", "MAP-DD-02"))
        self.assertNotIn("Notes", self.ok("read", "map.md:41"))
        self.assertNotIn("Right after", self.ok("read", "MAP-DD-05"))
        for wanted in ("MAP-DD-90", "MAP-DD-04"):
            self.assertIn(f"no work item {wanted}", self.fails("read", wanted))

    def test_anchored_paragraph_without_requirement_links_goes_on(self):
        self.write("a.md", "# A\n\n<a id=\"x-1\"></a>**X-1 One.** Text.\n\n**More of it.** Text.\n\n- A bullet.\n")
        self.assertIn("- A bullet.", self.ok("read", "X-1"))

    def test_only_the_label_of_the_requirement_links_closes_a_decision(self):
        for links, closes in (("Requirement links are discussed below.", False), ("**Requirement Links**", True),
                              ("Requirement Links: REQ-1", True), ("- **Requirement Link**：REQ-1", True)):
            self.write("a.md", f"# A\n\n<a id=\"x-1\"></a>**X-1** One.\n\n{links}\n\n**Details** of it.\n")
            with self.subTest(links):
                self.assertEqual("Details" not in self.ok("read", "X-1"), closes)

    def test_anchored_paragraph_ends_at_a_horizontal_rule(self):
        for text, ends in (("Text.\n***", True), ("Text.\n___", True), ("Text.\n- - -", True), ("Text.\n\n---", True),
                           ("- A\n---", True), ("- A\n  - B\n---", True), ("- A\n  more\n---", True),
                           ("1. A\n2. B\n---", True), ("Text.\n- A\n---", True), ("```\ncode\n```\n---", True),
                           ("- A\n  <https://example.org>\n---", True), ("- A\n  <me@example.org>\n---", True),
                           ("- A\n  <user!tag@example.org>\n---", True), (" # B\n123456789. C\n---", True),
                           ("- A\n  # B\n---", True), ("- A\n # B\n2. C\n---", True),
                           ("Text.\n---", False), ("#123 issue\n---", False), ("  Text.\n---", False),
                           ("Text.\n2. more\n---", False), ("Text.\n    - more\n---", False),
                           ("```\ncode\n```\nText.\n---", False), ("- A\n<!-- end -->\nText.\n---", False),
                           ("- A\n <!-- end -->\n  Text.\n---", False), ("<div>\n- A\n---", False),
                           ("<https://example.org>\n---", False), ("- A\n # B\nText.\n---", False),
                           ("Text.\n    # more\n2. more\n---", False), ("<div>\n # B\n- A\n---", False),
                           (" # B\n1234567890. C\n---", False), ("- A\n  <!user@example.org>\n---", False)):
            self.write("a.md", f"# A\n\n<a id=\"x-1\"></a>**X-1** One.\n\n{text}\n\nAfter it.\n")
            with self.subTest(text):
                self.assertEqual("After it" not in self.ok("read", "X-1"), ends)

    def test_a_rule_below_a_list_counts_with_a_heading_right_above_the_item(self):
        self.write("a.md", "# A\n<a id=\"x-1\"></a>**X-1** One.\n- A\n---\n\n" + "x" * 9000)
        self.assertNotIn("X-1", self.ok("check"))

    def test_a_rule_in_a_document_without_a_blank_line(self):
        self.write("a.md", "# A\n<a id=\"x-1\"></a>**X-1** One.\n- A\n---")
        self.assertIn("- A", self.ok("read", "X-1"))

    def test_check_counts_the_text_below_a_heading_made_by_hyphens(self):
        self.write("a.md", "# A\n\n<a id=\"x-1\"></a>**X-1** One.\n\n- A\n<!-- end -->\nDetails\n---\n\n" + "x" * 9000)
        self.assertIn("X-1", self.over())

    def test_only_an_anchor_with_an_id_defines(self):
        self.write("a.md", '# A\n\n<a href="#x-1"></a>**X-1** is mentioned.\n\n| X-1 | the row |\n\n'
                           '<a class="b" id="x-2"></a>**X-2** Two.\n')
        self.assertIn("the row", self.ok("read", "X-1"))
        self.assertIn("Two.", self.ok("read", "X-2"))
        self.write("a.md", '# A\n\n<a title="see id=x-3"></a>**X-3** is mentioned.\n\n'
                           '<a id = "x-4"></a>**X-4** Four.\n')
        self.assertIn("no work item X-3", self.fails("read", "X-3"))
        self.assertIn("Four.", self.ok("read", "X-4"))

    def test_document_of_work_items_alone(self):
        for end in ("", "\n"):
            self.write("a.md", f'<a id="x-1"></a>**X-1 One.** Text.{end}')
            self.assertIn("no text outside its work items", self.fails("read", "a.md"))

    def test_anchored_paragraph_comes_before_a_row_of_another_document(self):
        self.write("a-list.md", "# L\n\n| ID | Verified by |\n| :--- | :--- |\n| MAP-DD-01 | review |\n")
        self.assertIn("review", self.ok("read", "MAP-DD-01"))
        self.write("map.md", ANCHORED)
        out = self.ok("read", "MAP-DD-01")
        self.assertIn("one map", out)
        self.assertNotIn("review", out)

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

    def test_index_lists_anchored_paragraphs(self):
        self.write("map.md", ANCHORED)
        out = self.ok("index", "map.md", "map")
        self.assertRegex(out, r"(?m)^MAP-DD-01  7  0\.\d KB  One map\. It is decided to draw one map$")
        self.assertEqual([line.split()[0] for line in out.splitlines() if line.startswith("MAP-")],
                         ["MAP-DD-01", "MAP-DD-02", "MAP-DD-03", "MAP-DD-05", "MAP-DD-06"])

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

    def over(self):
        """What `check` lists, where it fails for the size of work items."""
        done = self.run_it("check")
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

    def test_check_counts_an_anchored_paragraph_without_the_text_after_it(self):
        head = "# A\n\n<a id=\"x-1\"></a>**X-1 One.** It is decided.\n\n"
        links = "- *Requirement Links:*\n  - REQ-1\n\n"
        self.write("a.md", f"{head}{links}**Another subject.** {block(9000)}\n")
        self.ok("check")
        self.write("a.md", f"{head}{block(9000)}\n\n{links}")
        self.assertRegex(self.over(), r"^docs/a\.md:3  8\.\d KB  X-1\n$")

    def test_check_leaves_out_worklogs(self):
        text = f"# Log\n\n### X-1 probes\n\n{block(9000)}\n"
        logs = ("prototype/worklog/phase-1.md", "task-worklog/task-worklog-phase-1.md", "task-worklog-phase-2.md",
                "planning/7-map/worklog.md", "planning/8-sea/8-worklog.md")
        for name in logs:
            self.write(name, text)
        self.assertIn("none of 8 work items", self.ok("check"))
        self.assertIn("probes", self.ok("read", "--full", "worklog/phase-1.md#X-1"))
        self.assertIn("X-1", self.ok("index", "worklog/phase-1.md", "X-"))
        for name in ("task-worklog-phase-2-design.md", "map-worklog.md"):
            self.write(name, text)
            self.assertEqual(self.over(), f"docs/{name}:3  8.8 KB  X-1\n")
            (self.root / "docs" / name).unlink()
        # A worklog's heading does not define the ID, so the row elsewhere counts.
        self.write("worklog-format.md", f"# F\n\n| X-1 | {block(9000)} |\n")
        self.assertRegex(self.over(), r"^docs/worklog-format\.md:3  8\.\d KB  X-1\n$")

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
