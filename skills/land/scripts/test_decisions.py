"""Tests for decisions.py, run as a command on a throwaway repo and a made-up log.

    python3 test_decisions.py
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("decisions.py")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *args],
                   cwd=repo, check=True, capture_output=True)


def entry(cwd, header="Badge", ts="2030-01-02T10:00:00", outcome="decided", **verdict):
    return {"ts": ts, "cwd": str(cwd), "outcome": outcome, "left_to_user": verdict.pop("left", []),
            "questions": [{"header": header, "question": f"{header}: which one?", "options": ["Left (Recommended)", "Right"]}],
            "result": {"questions": [{"index": 0, "verdict": "DECIDE", "option": "Left (Recommended)",
                                      "reasoning": "It is the convention.", "agrees_with_recommendation": True, **verdict}]}}


class Decisions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        git(self.repo, "commit", "-qm", "base", "--allow-empty")
        self.tree = self.repo / ".claude" / "worktrees" / "badge"
        git(self.repo, "worktree", "add", "-qb", "badge", str(self.tree))

    def run_on(self, where, *entries):
        log = self.root / "log.jsonl"
        log.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return subprocess.run([sys.executable, str(SCRIPT), str(where), "--base", "main", "--log", str(log)],
                              capture_output=True, text=True, check=True).stdout

    def test_lists_a_decision_with_its_runner_up_and_what_would_change_it(self):
        out = self.run_on(self.tree, entry(self.tree / "src", runner_up="Right", would_change="A right-to-left page."))
        for text in ("1 decision", "Badge: which one?", "Left", "as recommended", "Right", "A right-to-left page.", "It is the convention."):
            self.assertIn(text, out)

    def test_a_decision_against_the_recommendation_comes_first_and_says_so(self):
        out = self.run_on(self.tree, entry(self.tree, "Same"), entry(self.tree, "Other", option="Right", agrees_with_recommendation=False))
        self.assertIn("against the recommendation (Left)", out)
        self.assertLess(out.index("Other: which"), out.index("Same: which"))

    def test_leaves_out_other_worktrees_older_work_and_what_the_user_answered(self):
        out = self.run_on(self.tree, entry(self.repo, "Main"), entry(self.tree, "Old", ts="2001-01-01T00:00:00"),
                          entry(self.tree, "Asked", outcome="escalated", verdict="ESCALATE", left=[0]))
        self.assertEqual(out.strip(), "No decisions were made for the user on this branch.")
        self.assertNotIn("Badge", self.run_on(self.repo, entry(self.tree)), "a worktree inside the main checkout is its own place")

    def test_keeps_the_decisions_after_the_base_was_merged_in(self):
        git(self.tree, "commit", "-qm", "work", "--allow-empty")
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "later on main",
                        "--allow-empty"], cwd=self.repo, check=True, env={"GIT_COMMITTER_DATE": "2040-01-01T00:00:00", "PATH": "/usr/bin:/bin"})
        git(self.tree, "merge", "-q", "main", "-m", "merge main")
        self.assertIn("1 decision", self.run_on(self.tree, entry(self.tree)))


if __name__ == "__main__":
    unittest.main()
