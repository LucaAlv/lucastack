"""Tests for pr_overview.conflicting_files, on real branches in a throwaway repo.

    python3 test_pr_overview.py
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pr_overview  # noqa: E402


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


def commit(repo: Path, files: dict, message: str) -> None:
    for name, text in files.items():
        (repo / name).write_text(text, encoding="utf-8")
    git(repo, "add", *files)
    git(repo, "commit", "-qm", message)


class ConflictingFiles(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "config", "user.email", "t@example.invalid")
        git(self.repo, "config", "user.name", "t")
        commit(self.repo, {"CHANGELOG.md": "base\n", "a.py": "x = 1\n", "b.py": "y = 1\n"}, "base")
        git(self.repo, "checkout", "-qb", "one")
        commit(self.repo, {"CHANGELOG.md": "one\nbase\n", "a.py": "x = 2\n"}, "one")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-qb", "two")
        commit(self.repo, {"CHANGELOG.md": "two\nbase\n", "a.py": "x = 3\n"}, "two")
        git(self.repo, "checkout", "-q", "main")
        git(self.repo, "checkout", "-qb", "three")
        commit(self.repo, {"b.py": "y = 2\n"}, "three")
        git(self.repo, "checkout", "-q", "main")

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_each_conflicting_file_once(self):
        self.assertEqual(pr_overview.conflicting_files("one", "two", cwd=self.repo), ["CHANGELOG.md", "a.py"])

    def test_clean_merge_lists_nothing(self):
        self.assertEqual(pr_overview.conflicting_files("one", "three", cwd=self.repo), [])

    def test_unknown_ref_is_none_not_a_crash(self):
        self.assertIsNone(pr_overview.conflicting_files("one", "no-such-branch", cwd=self.repo))

    def test_leaves_the_working_tree_and_refs_alone(self):
        before = subprocess.run(["git", "status", "--porcelain"], cwd=self.repo, capture_output=True, text=True).stdout
        heads = subprocess.run(["git", "for-each-ref"], cwd=self.repo, capture_output=True, text=True).stdout
        pr_overview.conflicting_files("one", "two", cwd=self.repo)
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=self.repo,
                                        capture_output=True, text=True).stdout, before)
        self.assertEqual(subprocess.run(["git", "for-each-ref"], cwd=self.repo,
                                        capture_output=True, text=True).stdout, heads)


if __name__ == "__main__":
    unittest.main()
