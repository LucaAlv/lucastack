"""Tests for resolve_changelog.py, run on real git conflicts in a throwaway repo.

    python3 test_resolve_changelog.py
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("resolve_changelog.py")

BASE = """# Changelog

All notable changes to this project will be documented in this file.

## [1.2.0.0] - 2026-01-01

- Base entry.
"""


def entry(version: str, date: str, body: str) -> str:
    return f"## [{version}] - {date}\n\n{body}\n\n"


def with_entry(text: str, new: str) -> str:
    head, sep, rest = text.partition("## [")
    return head + new + sep + rest


class ConflictRepo:
    """A repo where `main` and `pr` each added a CHANGELOG entry on top of BASE."""

    def __init__(self, tmp: str, main_entry: str, pr_entry: str):
        self.dir = Path(tmp)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        self.write(BASE)
        self.git("add", "CHANGELOG.md")
        self.git("commit", "-qm", "base")
        self.git("checkout", "-qb", "pr")
        self.write(with_entry(BASE, pr_entry))
        self.git("commit", "-qam", "pr entry")
        self.git("checkout", "-q", "main")
        self.write(with_entry(BASE, main_entry))
        self.git("commit", "-qam", "main entry")

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.dir, capture_output=True, text=True, check=check)

    def write(self, text: str) -> None:
        (self.dir / "CHANGELOG.md").write_text(text, encoding="utf-8")

    def read(self) -> str:
        return (self.dir / "CHANGELOG.md").read_text(encoding="utf-8")

    def merge_main_into_pr(self) -> None:
        self.git("checkout", "-q", "pr")
        self.git("merge", "main", check=False)

    def rebase_pr_onto_main(self) -> None:
        self.git("checkout", "-q", "pr")
        self.git("rebase", "main", check=False)

    def resolve(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(SCRIPT), "CHANGELOG.md", *args],
                              cwd=self.dir, capture_output=True, text=True)


def headers(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("## [")]


class ResolveChangelog(unittest.TestCase):
    def test_same_version_claimed_merge_mode(self):
        # Both PRs claimed 1.2.1.0; main merged first, so the PR becomes 1.2.2.0.
        with tempfile.TemporaryDirectory() as tmp:
            repo = ConflictRepo(tmp, entry("1.2.1.0", "2026-01-02", "Main change."),
                                entry("1.2.1.0", "2026-01-03", "PR change."))
            repo.merge_main_into_pr()
            self.assertIn("<<<<<<<", repo.read())
            result = repo.resolve("1.2.2.0")
            self.assertEqual(result.returncode, 0, result.stderr)
            text = repo.read()
            self.assertNotIn("<<<<<<<", text)
            self.assertEqual(headers(text)[:3], ["## [1.2.2.0] - 2026-01-03", "## [1.2.1.0] - 2026-01-02",
                                                 "## [1.2.0.0] - 2026-01-01"])
            self.assertLess(text.index("PR change."), text.index("Main change."))
            self.assertIn("PR change.\n\n## [1.2.1.0]", text)

    def test_same_version_claimed_rebase_mode(self):
        # In a rebase, "ours" is main and "theirs" is the PR commit being replayed.
        with tempfile.TemporaryDirectory() as tmp:
            repo = ConflictRepo(tmp, entry("1.2.1.0", "2026-01-02", "Main change."),
                                entry("1.2.1.0", "2026-01-02", "PR change."))
            repo.rebase_pr_onto_main()
            result = repo.resolve("1.2.2.0", "--pr-side", "theirs")
            self.assertEqual(result.returncode, 0, result.stderr)
            text = repo.read()
            self.assertEqual(headers(text)[:2], ["## [1.2.2.0] - 2026-01-02", "## [1.2.1.0] - 2026-01-02"])
            self.assertLess(text.index("PR change."), text.index("Main change."))

    def test_different_versions_claimed(self):
        # The PR claimed 1.2.2.0 while main already holds 1.2.1.0 and another merge: hunk holds headers.
        with tempfile.TemporaryDirectory() as tmp:
            main = entry("1.2.2.0", "2026-01-02", "Main two.") + entry("1.2.1.0", "2026-01-02", "Main one.")
            repo = ConflictRepo(tmp, main, entry("1.2.2.0", "2026-01-04", "PR change.\n\n### Fixed\n\n- A fix."))
            repo.merge_main_into_pr()
            result = repo.resolve("1.2.3.0")
            self.assertEqual(result.returncode, 0, result.stderr)
            text = repo.read()
            self.assertEqual(headers(text), ["## [1.2.3.0] - 2026-01-04", "## [1.2.2.0] - 2026-01-02",
                                             "## [1.2.1.0] - 2026-01-02", "## [1.2.0.0] - 2026-01-01"])
            self.assertIn("- A fix.\n\n## [1.2.2.0]", text)

    def test_keeps_mains_text_byte_for_byte(self):
        # Older entries with odd spacing (no blank line before a header, two blank lines) stay as they are.
        odd = BASE + "- Tail line.\n## [1.1.0.0] - 2025-12-01\n\n\n- Old.\n"
        with tempfile.TemporaryDirectory() as tmp:
            repo = ConflictRepo(tmp, entry("1.2.1.0", "2026-01-02", "Main change."),
                                entry("1.2.1.0", "2026-01-02", "PR change."))
            repo.git("checkout", "-q", "main")
            main_text = with_entry(BASE, entry("1.2.1.0", "2026-01-02", "Main change.")) + odd[len(BASE):]
            repo.write(main_text)
            repo.git("commit", "-qam", "odd tail")
            repo.merge_main_into_pr()
            result = repo.resolve("1.2.2.0")
            self.assertEqual(result.returncode, 0, result.stderr)
            text = repo.read()
            pr_block = "## [1.2.2.0] - 2026-01-02\n\nPR change.\n\n"
            self.assertEqual(text, main_text.replace("## [1.2.1.0]", pr_block + "## [1.2.1.0]", 1))

    def test_refuses_a_version_that_does_not_increase(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = ConflictRepo(tmp, entry("1.2.1.0", "2026-01-02", "Main change."),
                                entry("1.2.1.0", "2026-01-02", "PR change."))
            repo.merge_main_into_pr()
            before = repo.read()
            result = repo.resolve("1.2.1.0")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not above", result.stderr)
            self.assertEqual(repo.read(), before, "a refused resolution must leave the file untouched")

    def test_refuses_a_file_without_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "CHANGELOG.md"
            path.write_text(BASE, encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), "1.3.0.0"],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no conflict", result.stderr)

    def test_refuses_two_hunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "CHANGELOG.md"
            hunk = "<<<<<<< HEAD\na\n=======\nb\n>>>>>>> main\n"
            path.write_text("## [1.0.0] - 2026-01-01\n\n" + hunk + "\n" + hunk, encoding="utf-8")
            result = subprocess.run([sys.executable, str(SCRIPT), str(path), "1.1.0"],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("2 conflict hunks", result.stderr)


if __name__ == "__main__":
    unittest.main()
