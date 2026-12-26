#!/usr/bin/env python3
"""Tests for installed-versions.py, on a temporary repo, its local origin and a temporary home folder.

Run: python3 -B scripts/test-installed-versions.py
"""

import contextlib
import importlib.machinery
import importlib.util
import io
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
loader = importlib.machinery.SourceFileLoader("installed_versions", str(HERE / "installed-versions.py"))
versions = importlib.util.module_from_spec(importlib.util.spec_from_loader("installed_versions", loader))
loader.exec_module(versions)

TOOL = {"tool/a": ".claude/tool/a", "tool/b": ".claude/tool/b"}
SKILLS = {"skills/": ".claude/skills/"}


class VersionsTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        self.home, self.repo, self.origin = (self.root / n for n in ("home", "repo", "origin.git"))
        self.home.mkdir()
        env = {"HOME": str(self.home), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for role in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{role}_NAME": "test", f"GIT_{role}_EMAIL": "test@example.com"}
        for patch in (mock.patch.dict(os.environ, env), mock.patch.object(versions, "REPO", self.repo)):
            patch.start()
            self.addCleanup(patch.stop)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.git("remote", "add", "origin", str(self.origin))

    def git(self, *args):
        return versions.git(*args, repo=self.repo)

    def commit(self, files):
        """Commit and push the files ({path: content, or None to delete}); returns the short commit ID."""
        for path, content in files.items():
            if content is None:
                (self.repo / path).unlink()
            else:
                self.write(self.repo / path, content)
        self.git("add", "-A")
        self.git("commit", "-qm", "change")
        self.git("push", "-q", "origin", "main")
        return self.git("rev-parse", "--short=7", "HEAD")

    def write(self, path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def install(self, files):
        for path, content in files.items():
            self.write(self.home / ".claude" / path, content)

    def check(self, paths, version, status):
        found = versions.copy_version("install-tool", paths)
        self.assertEqual(found[0].split()[0], version)
        self.assertRegex(found[1], status)

    def test_latest_is_the_commit_that_last_changed_the_component(self):
        first = self.commit({"tool/a": "1", "tool/b": "1"})
        self.commit({"other": "1", "tool/README.md": "1"})
        self.install({"tool/a": "1", "tool/b": "1"})
        self.check(TOOL, first, "^latest$")

    def test_outdated_counts_only_the_component_s_commits(self):
        self.commit({"tool/a": "0", "tool/b": "0"})
        old = self.commit({"tool/a": "1"})
        self.commit({"tool/b": "2"})
        self.commit({"other": "1"})
        new = self.commit({"tool/a": "3"})
        self.install({"tool/a": "1", "tool/b": "0"})
        self.check(TOOL, old, f"^outdated, 2 behind {new} .*: just install-tool$")

    def test_a_file_added_later_is_missing_from_an_older_version(self):
        old = self.commit({"tool/a": "1"})
        self.commit({"tool/b": "1"})
        self.install({"tool/a": "1"})
        self.check(TOOL, old, "^outdated, 1 behind ")

    def test_content_that_came_back_is_the_newest_commit_with_it(self):
        self.commit({"tool/a": "1"})
        self.commit({"tool/a": "2"})
        back = self.commit({"tool/a": "1"})
        self.install({"tool/a": "1"})
        self.check(TOOL, back, "^latest$")

    def test_changed_mixed_and_missing(self):
        self.commit({"tool/a": "1", "tool/b": "1"})
        new = self.commit({"tool/a": "2", "tool/b": "2"})
        self.check(TOOL, "-", "^not installed$")
        for files in ({"tool/a": "edited", "tool/b": "2"}, {"tool/a": "1", "tool/b": "2"}):
            with self.subTest(files):
                self.install(files)
                self.check(TOOL, "unknown", f"^matches no version on main; latest is {new} ")

    def test_an_unpushed_commit_is_not_a_version(self):
        self.commit({"tool/a": "1"})
        self.write(self.repo / "tool/a", "2")
        self.git("commit", "-qam", "local")
        self.install({"tool/a": "2"})
        self.check(TOOL, "unknown", "^matches no version")

    def test_a_component_main_does_not_have(self):
        self.commit({"other": "1"})
        self.check(TOOL, "-", "^not installed$")
        self.install({"tool/a": "1"})
        self.check(TOOL, "unknown", "^not on main yet$")

    def test_folders(self):
        old = self.commit({"skills/x/SKILL.md": "1", "skills/x/run.sh": "1"})
        self.check(SKILLS, "-", "^not installed$")
        self.install({"skills/x/SKILL.md": "1", "skills/x/run.sh": "1", "skills/x/.DS_Store": "",
                      "skills/other/SKILL.md": "not ours"})
        self.check(SKILLS, old, "^latest$")
        new = self.commit({"skills/y/SKILL.md": "1", "skills/x/run.sh": None})
        self.check(SKILLS, old, f"^outdated, 1 behind {new} ")
        # Half deployed: y is there, and x still holds the file main deleted.
        self.install({"skills/y/SKILL.md": "1"})
        self.check(SKILLS, "unknown", "^matches no version")
        (self.home / ".claude/skills/x/run.sh").unlink()
        self.check(SKILLS, new, "^latest$")
        gone = self.commit({"skills/y/SKILL.md": None})
        self.check(SKILLS, new, f"^outdated, 1 behind {gone} ")
        (self.home / ".claude/skills/y/SKILL.md").unlink()
        self.check(SKILLS, gone, "^latest$")

    def test_links(self):
        def check(version, status):
            found = versions.link_version("tool", "install-tool")
            self.assertEqual(found[0].split()[0], version)
            self.assertRegex(found[1], status)

        first = self.commit({"tool/a": "1"})
        check("-", "^not installed$")
        link = self.home / ".local/bin/tool"
        self.write(link, "a copy")
        check("unknown", "^not a link to a clone$")
        link.unlink()
        link.symlink_to(self.repo / "tool/a")
        check(first, f"^latest \\(runs from {re.escape(str(self.repo))}\\)$")
        self.write(self.repo / "tool/a", "edited")
        check(first, "^uncommitted changes ")
        self.git("checkout", "-q", "tool/a")
        self.commit({"tool/a": "2"})
        self.git("reset", "-q", "--hard", first)
        check(first, "^1 behind main: git pull there ")
        self.git("commit", "-q", "--allow-empty", "-m", "local")
        check(self.git("rev-parse", "--short=7", "HEAD"), "^1 behind main: git pull there, 1 not on main ")
        self.git("checkout", "-q", "-b", "topic", first)
        check(first, "^1 behind main, on branch topic ")
        self.git("checkout", "-q", "--detach")
        check(first, "^1 behind main, on no branch ")
        self.git("checkout", "-q", "main")
        # A clone of its own, without the commit main is at.
        other = self.root / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], check=True)
        cloned = versions.git("rev-parse", "--short=7", "HEAD", repo=other)
        self.git("reset", "-q", "--hard", "origin/main")
        self.commit({"tool/a": "3"})
        link.unlink()
        link.symlink_to(other / "tool/a")
        check(cloned, f"^behind main, which it has not fetched: git pull there .*{re.escape(str(other))}")
        self.write(self.root / "elsewhere/tool", "1")
        link.unlink()
        link.symlink_to(self.root / "elsewhere/tool")
        check("unknown", "which is not in a git clone$")
        (self.root / "elsewhere/tool").unlink()
        check("unknown", "^broken link to .*: just install-tool$")

    def test_main_fetches_and_goes_on_without_a_network(self):
        def run():
            with contextlib.redirect_stdout(io.StringIO()) as out, \
                    mock.patch.object(versions, "COPIES", [("tool", "install-tool", {"tool/a": ".claude/tool/a"})]), \
                    mock.patch.object(versions, "LINKS", []):
                versions.main()
            return out.getvalue().splitlines()

        old = self.commit({"tool/a": "1"})
        self.install({"tool/a": "1"})
        new = self.commit({"tool/a": "2"})
        self.git("update-ref", versions.REF, old)
        head, row = run()
        self.assertRegex(head, f"^origin/main: {new} \\S+$")
        self.assertRegex(row, f"^tool +{old} \\S+ +outdated, 1 behind {new} ")
        self.origin.rename(self.root / "gone")
        head, again = run()
        self.assertRegex(head, f"^origin/main: {new} \\S+ \\(as last fetched; fetch failed: fatal: .*origin.git")
        self.assertEqual(again, row)

    def test_fetch_gives_the_first_line_of_the_error(self):
        error = "ssh: Could not resolve hostname\nfatal: Could not read\n\nPlease make sure\nand the repo exists.\n"
        with mock.patch.object(versions.subprocess, "run", return_value=mock.Mock(returncode=128, stderr=error)):
            self.assertEqual(versions.fetch(), "ssh: Could not resolve hostname")


class ComponentsTest(unittest.TestCase):
    """The lists in the script against the repo: a component added or changed there must be listed."""

    def test_every_install_recipe_is_listed(self):
        recipes = set(re.findall(r"^(install-[\w-]+|deploy-skills)\b[^:\n]*:", (HERE.parent / "justfile").read_text(),
                                 re.M))
        listed = {recipe for _, recipe, _ in versions.COPIES} | {recipe for _, recipe in versions.LINKS}
        # The tunnel is a service entry for one host: it installs no file of this repo.
        self.assertEqual(recipes - {"install-md-preview-tunnel"}, listed)

    def test_every_linked_command_is_listed(self):
        linked, text = set(), (HERE.parent / "justfile").read_text()
        for recipe, body in re.findall(r"^(install-[\w-]+)[^:\n]*:\n((?:    .*\n)+)", text, re.M):
            loop = re.search(r"for f in ([^;]+);", body)
            for name in re.findall(r"ln -sf \S+ ~/\.local/bin/(\S+)", body):
                linked |= {(each, recipe) for each in (loop.group(1).split() if name == "$f" else [name])}
        self.assertEqual(linked, set(versions.LINKS))

    def test_the_files_each_install_script_copies_are_listed(self):
        copied = set()
        for script in HERE.parent.glob("*/install.sh"):
            text = script.read_text()
            dest = re.search(r"^dest=\$HOME/(\S+)$", text, re.M).group(1)
            for source, target in re.findall(r'^install -m \d+ "\$here/(\S+)" "\$dest/(\S+)"$', text, re.M):
                copied.add((os.path.normpath(f"{script.parent.name}/{source}"), f"{dest}/{target}"))
        listed = {pair for _, recipe, paths in versions.COPIES if recipe != "deploy-skills" for pair in paths.items()}
        self.assertEqual(copied, listed)


if __name__ == "__main__":
    unittest.main()
