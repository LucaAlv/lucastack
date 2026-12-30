"""Tests for cleanup, on throwaway repos with a stand-in for `gh`.

    python3 test_cleanup.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import cleanup  # noqa: E402

os.environ.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
                  GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                  GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")


class Project(unittest.TestCase):
    """A clone with a bare origin. `self.prs` is what `gh pr list` answers; None makes gh fail."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "app"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.tmp / "origin.git"], check=True)
        subprocess.run(["git", "clone", "-q", self.tmp / "origin.git", self.repo], check=True, capture_output=True)
        self.git("checkout", "-q", "-b", "main")
        self.commit("README.md", "hello\n")
        self.git("push", "-q", "-u", "origin", "main")
        self.git("remote", "set-head", "origin", "main")
        self.prs: list[dict] | None = []
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(f'#!/bin/sh\ncat "{self.tmp}/prs.json" 2>/dev/null || {{ echo "not logged in" >&2; exit 1; }}\n')
        gh.chmod(0o755)
        path = os.environ["PATH"]
        os.environ["PATH"] = f"{bin_dir}:{path}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)

    def git(self, *args, cwd=None) -> str:
        return subprocess.run(["git", *map(str, args)], cwd=cwd or self.repo, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self, name: str, text: str, cwd=None) -> str:
        path = Path(cwd or self.repo) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.git("add", "-A", cwd=cwd)
        self.git("commit", "-q", "-m", f"write {name}", cwd=cwd)
        return self.git("rev-parse", "HEAD", cwd=cwd)

    def branch(self, name: str, *files: str) -> str:
        """A branch off main with one commit per file. Leaves main checked out."""
        self.git("checkout", "-q", "-b", name, "main")
        for file in files:
            self.commit(file, f"{file}\n")
        tip = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", "main")
        return tip

    def squash(self, name: str) -> None:
        self.git("merge", "-q", "--squash", name)
        self.git("commit", "-q", "-m", f"squash {name}")
        self.git("push", "-q", "origin", "main")

    def pr(self, number: int, branch: str, head: str, state: str = "MERGED", base: str = "main") -> None:
        self.prs.append({"number": number, "state": state, "headRefName": branch, "headRefOid": head,
                         "baseRefName": base, "title": f"PR {number}", "isCrossRepository": False})

    def survey(self, cwd=None):
        if self.prs is not None:
            (self.tmp / "prs.json").write_text(json.dumps(self.prs))
        return cleanup.survey(Path(cwd or self.repo))

    def item(self, kind: str, name: str, cwd=None):
        found = [i for i in self.survey(cwd).items if i.kind == kind and i.name == name]
        self.assertEqual(len(found), 1, f"{kind} {name}")
        return found[0]


class Branches(Project):
    def test_a_branch_without_own_commits_is_stale(self):
        self.branch("idea")
        item = self.item("branch", "idea")
        self.assertEqual(item.verdict, "stale")
        self.assertIn("every commit is in main", item.why)

    def test_the_base_and_the_checked_out_branch_stay(self):
        self.git("checkout", "-q", "-b", "current")
        self.assertEqual(self.item("branch", "main").verdict, "keep")
        self.assertEqual(self.item("branch", "current").verdict, "keep")

    def test_a_squash_merged_branch_is_stale_even_after_main_changed_the_same_file(self):
        tip = self.branch("feature", "a.txt", "b.txt")
        self.squash("feature")
        self.commit("a.txt", "rewritten since\n")
        self.git("push", "-q", "origin", "main")
        self.pr(7, "feature", tip)
        item = self.item("branch", "feature")
        self.assertEqual(item.verdict, "stale")
        self.assertIn("#7", item.why)

    def test_a_local_branch_behind_its_merged_pr_is_stale(self):
        self.branch("feature", "a.txt", "b.txt")
        self.pr(7, "feature", self.git("rev-parse", "feature"))
        self.git("branch", "-f", "feature", "feature~1")
        self.git("tag", "pr-head", self.prs[0]["headRefOid"])
        self.assertEqual(self.item("branch", "feature").verdict, "stale")

    def test_commits_added_after_the_pr_merged_need_a_look(self):
        self.branch("feature", "a.txt")
        self.pr(7, "feature", self.git("rev-parse", "feature"))
        self.squash("feature")
        self.git("checkout", "-q", "feature")
        self.commit("later.txt", "not in the PR\n")
        self.git("checkout", "-q", "main")
        item = self.item("branch", "feature")
        self.assertEqual(item.verdict, "look")
        self.assertIn("1 commit", item.why)
        self.assertIn("write later.txt", "\n".join(item.details))

    def test_a_pr_merged_into_another_branch_proves_nothing(self):
        tip = self.branch("stacked", "a.txt")
        self.pr(8, "stacked", tip, base="feature")
        self.assertEqual(self.item("branch", "stacked").verdict, "look")

    def test_an_open_pr_keeps_its_branch(self):
        self.pr(9, "feature", self.branch("feature", "a.txt"), state="OPEN")
        item = self.item("branch", "feature")
        self.assertEqual(item.verdict, "keep")
        self.assertIn("#9", item.why)

    def test_a_merged_branch_that_an_open_pr_is_based_on_stays(self):
        part1 = self.branch("part1", "a.txt")
        self.git("push", "-q", "origin", "part1")
        self.squash("part1")
        self.pr(1, "part1", part1)
        self.pr(2, "part2", self.branch("part2", "b.txt"), state="OPEN", base="part1")
        for kind in ("branch", "remote"):
            item = self.item(kind, "part1")
            self.assertEqual(item.verdict, "keep")
            self.assertIn("#2", item.why)

    def test_an_open_pr_from_this_fork_to_its_upstream_keeps_its_branch(self):
        url = "https://github.com/me/app.git"
        self.git("config", "remote.origin.url", url)
        self.git("config", f"url.{self.tmp}/origin.git.insteadOf", url)
        for number, name, owner in ((9, "mine", "Me"), (10, "theirs", "someone")):
            self.pr(number, name, self.branch(name, f"{name}.txt"), state="OPEN")
            self.prs[-1].update(isCrossRepository=True, headRepositoryOwner={"login": owner})
        self.assertEqual(self.item("branch", "mine").verdict, "keep")
        self.assertEqual(self.item("branch", "theirs").verdict, "look")

    def test_a_closed_pr_needs_a_look(self):
        self.pr(9, "feature", self.branch("feature", "a.txt"), state="CLOSED")
        item = self.item("branch", "feature")
        self.assertEqual(item.verdict, "look")
        self.assertIn("closed without merging", item.why)

    def test_without_gh_a_squash_merge_is_still_recognised_by_its_content(self):
        self.branch("feature", "a.txt")
        self.branch("other", "c.txt")
        self.squash("feature")
        self.prs = None
        self.assertEqual(self.item("branch", "feature").verdict, "stale")
        self.assertEqual(self.item("branch", "other").verdict, "look")
        self.assertTrue(any("gh" in w for w in self.survey().warnings))

    def test_a_branch_merged_on_the_remote_is_stale_there_too(self):
        tip = self.branch("feature", "a.txt")
        self.git("push", "-q", "origin", "feature")
        self.squash("feature")
        self.pr(7, "feature", tip)
        self.assertEqual(self.item("remote", "feature").verdict, "stale")

    def test_a_remote_that_is_not_called_origin_counts_just_the_same(self):
        tip = self.branch("feature", "a.txt")
        self.git("push", "-q", "origin", "feature")
        self.squash("feature")
        self.pr(7, "feature", tip)
        self.git("branch", "landed")
        self.git("reset", "-q", "--hard", "HEAD~1")  # the local main is behind
        self.git("remote", "rename", "origin", "upstream")
        self.assertEqual(self.item("branch", "landed").why, "every commit is in main")
        for kind in ("branch", "remote"):
            item = self.item(kind, "feature")
            self.assertEqual((item.verdict, item.why), ("stale", "merged in #7"))

    def test_the_head_of_a_merged_pr_is_fetched_from_a_remote_that_is_not_called_origin(self):
        self.branch("feature", "a.txt")
        self.git("push", "-q", "origin", "feature")
        self.git("clone", "-q", "-b", "feature", self.tmp / "origin.git", self.tmp / "colleague")
        head = self.commit("b.txt", "added by a colleague\n", cwd=self.tmp / "colleague")
        self.git("push", "-q", "origin", "HEAD:refs/pull/7/head", cwd=self.tmp / "colleague")
        self.pr(7, "feature", head)
        self.git("remote", "rename", "origin", "upstream")
        item = self.item("branch", "feature")
        self.assertEqual((item.verdict, item.why), ("stale", "merged in #7"))

    def test_a_branch_on_origin_that_may_be_long_lived_needs_a_look(self):
        self.git("push", "-q", "origin", "main:production")
        tip = self.branch("develop", "a.txt")
        self.git("push", "-q", "origin", "develop")
        self.squash("develop")
        self.git("branch", "-D", "develop")
        self.pr(1, "topic", self.git("rev-parse", "main"), base="develop")
        self.pr(2, "develop", tip)
        item = self.item("remote", "production")
        self.assertEqual(item.verdict, "look")
        self.assertIn("no PR came from it", item.why)
        item = self.item("remote", "develop")
        self.assertEqual(item.verdict, "look")
        self.assertIn("#1 went into it", item.why)

    def test_a_merged_remote_branch_held_by_its_local_branch_says_both(self):
        tip = self.branch("feature", "a.txt")
        self.git("push", "-q", "origin", "feature")
        self.pr(7, "feature", tip)
        self.git("checkout", "-q", "feature")
        self.commit("later.txt", "x\n")
        self.git("checkout", "-q", "main")
        self.assertEqual(self.item("remote", "feature").why, "merged in #7, but its local branch stays")

    def test_a_copy_from_before_a_rebase_names_the_pr_that_landed_it(self):
        self.branch("feature", "a.txt")
        self.squash("feature")
        self.pr(7, "feature", self.branch("rebased", "b.txt"))
        self.git("branch", "-D", "rebased")
        item = self.item("branch", "feature")
        self.assertEqual(item.verdict, "stale")
        self.assertIn("#7", item.why)


class WorktreeProject(Project):
    def setUp(self):
        super().setUp()
        (self.repo / ".gitignore").write_text(".context/\n.env\n__pycache__/\n.claude/\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "ignore")
        self.git("push", "-q", "origin", "main")

    def worktree(self, name: str, *files: str, merged: bool = True) -> Path:
        tip = self.branch(name, *files)
        path = self.repo / ".claude" / "worktrees" / name
        self.git("worktree", "add", "-q", path, name)
        if merged and files:
            self.squash(name)
            self.pr(len(self.prs) + 1, name, tip)
        return path


class Worktrees(WorktreeProject):
    def test_a_clean_merged_worktree_is_stale_with_its_branch(self):
        self.worktree("done", "a.txt")
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "stale")
        self.assertEqual(self.item("branch", "done").verdict, "stale")

    def test_uncommitted_files_need_a_look_and_hold_the_branch(self):
        path = self.worktree("done", "a.txt")
        (path / "notes.md").write_text("idea\n")
        item = self.item("worktree", ".claude/worktrees/done")
        self.assertEqual(item.verdict, "look")
        self.assertIn("notes.md", "\n".join(item.details))
        self.assertEqual(self.item("branch", "done").verdict, "keep")

    def test_untracked_files_count_even_if_git_is_set_to_hide_them(self):
        path = self.worktree("done", "a.txt")
        self.git("config", "status.showUntrackedFiles", "no")
        (path / "notes.md").write_text("idea\n")
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "look")

    def test_edits_that_git_was_told_to_overlook_need_a_look(self):
        for flag in ("skip-worktree", "assume-unchanged"):
            path = self.worktree(flag, f"{flag}.txt")
            self.git("update-index", f"--{flag}", "README.md", cwd=path)
            self.assertEqual(self.item("worktree", f".claude/worktrees/{flag}").verdict, "stale")
            (path / "README.md").write_text("my own settings\n")
            item = self.item("worktree", f".claude/worktrees/{flag}")
            self.assertEqual(item.verdict, "look")
            self.assertIn("README.md", "\n".join(item.details))

    def test_ignored_files_that_exist_nowhere_else_need_a_look(self):
        path = self.worktree("done", "a.txt")
        (path / ".context").mkdir()
        (path / ".context" / "landing-note.md").write_text("read me\n")
        item = self.item("worktree", ".claude/worktrees/done")
        self.assertEqual(item.verdict, "look")
        self.assertIn(".context/", "\n".join(item.details))

    def test_caches_and_copies_of_the_main_checkouts_files_do_not_count(self):
        path = self.worktree("done", "a.txt")
        (path / "__pycache__").mkdir()
        (path / "__pycache__" / "x.pyc").write_text("x")
        for checkout in (self.repo, path):
            (checkout / ".env").write_text("KEY=1\n")
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "stale")
        (path / ".env").write_text("KEY=2\n")
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "look")

    def test_a_file_of_the_same_size_and_time_is_no_copy(self):
        path = self.worktree("done", "a.txt")
        for checkout, text in ((self.repo, "KEY=1\n"), (path, "KEY=2\n")):
            (checkout / ".env").write_text(text)
            os.utime(checkout / ".env", (1_000_000_000, 1_000_000_000))
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "look")

    def test_a_detached_head_is_judged_by_its_commits(self):
        path = self.worktree("done", "a.txt")
        self.git("checkout", "-q", "--detach", cwd=path)
        self.assertEqual(self.item("worktree", ".claude/worktrees/done").verdict, "stale")
        self.commit("only-here.txt", "x\n", cwd=path)
        item = self.item("worktree", ".claude/worktrees/done")
        self.assertEqual(item.verdict, "look")
        self.assertIn("write only-here.txt", "\n".join(item.details))

    def test_a_worktree_in_use_stays(self):
        path = self.worktree("busy", "a.txt")
        self.assertEqual(self.item("worktree", ".claude/worktrees/busy", cwd=path).verdict, "keep")
        process = subprocess.Popen(["sleep", "60"], cwd=path)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        item = self.item("worktree", ".claude/worktrees/busy")
        self.assertEqual(item.verdict, "keep")
        self.assertIn("sleep", item.why)

    def test_a_worktree_in_use_is_recognised_by_a_path_that_lsof_escapes(self):
        self.branch("busy", "a.txt")
        path = self.tmp / "prüfung"
        self.git("worktree", "add", "-q", path, "busy")
        process = subprocess.Popen(["sleep", "60"], cwd=path)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        self.addCleanup(os.environ.update, {k: v for k, v in os.environ.items() if k == "LC_ALL"})
        self.addCleanup(os.environ.pop, "LC_ALL", None)
        os.environ["LC_ALL"] = "C"
        self.assertIn("sleep", self.item("worktree", str(path)).why)

    def test_a_worktree_with_an_unfinished_rebase_or_merge_stays(self):
        """Both can hold uncommitted edits in an autostash while the files look clean."""
        rebasing, merging = self.worktree("rebasing"), self.worktree("merging")
        self.commit("a.txt", "x\n", cwd=rebasing)
        other = self.branch("other", "b.txt")
        for path in (rebasing, merging):
            (path / "README.md").write_text("not committed\n")
        self.git("-c", "sequence.editor=sed -i.bak '1s/^/break\\n/'", "rebase", "-q", "-i", "--autostash", "main", cwd=rebasing)
        self.git("merge", "-q", "--no-ff", "--no-commit", "-s", "ours", "--autostash", other, cwd=merging)
        for path in (rebasing, merging):
            self.assertEqual(self.git("status", "--porcelain", cwd=path), "")
            item = self.item("worktree", f".claude/worktrees/{path.name}")
            self.assertEqual(item.verdict, "keep", path.name)
            self.assertIn("unfinished rebase or merge", item.why)

    def test_an_lsof_that_fails_is_a_warning(self):
        self.assertFalse(any("lsof" in w for w in self.survey().warnings))
        lsof = self.tmp / "bin" / "lsof"
        lsof.write_text('#!/bin/sh\necho "not permitted" >&2\nexit 1\n')
        lsof.chmod(0o755)
        self.assertTrue(any("lsof" in w and "not permitted" in w for w in self.survey().warnings))

    def test_a_locked_worktree_stays(self):
        path = self.worktree("held", "a.txt")
        self.git("worktree", "lock", path)
        self.assertEqual(self.item("worktree", ".claude/worktrees/held").verdict, "keep")

    def test_a_registration_whose_folder_is_gone_is_stale(self):
        path = self.worktree("gone", "a.txt", merged=False)
        shutil.rmtree(path)
        self.assertEqual(self.item("worktree", ".claude/worktrees/gone").verdict, "stale")
        self.assertEqual(self.item("branch", "gone").verdict, "look")

    def test_a_worktree_that_lost_its_git_file_needs_a_look_and_the_survey_goes_on(self):
        inside = self.worktree("inside", "a.txt")
        self.branch("outside", "b.txt")
        outside = self.tmp / "outside"
        self.git("worktree", "add", "-q", outside, "outside")
        for path, name in ((inside, ".claude/worktrees/inside"), (outside, str(outside))):
            (path / ".git").unlink()
            item = self.item("worktree", name)
            self.assertEqual(item.verdict, "look")
            self.assertIn("lost its .git file", item.why)
            self.assertIn("files, newest", "\n".join(item.details))
            shutil.rmtree(path)
            self.assertEqual(self.item("worktree", name).verdict, "stale")

    def test_a_worktree_without_commits_needs_a_look_and_the_survey_goes_on(self):
        self.git("worktree", "add", "-q", "--orphan", "-b", "new", self.tmp / "new")
        item = self.item("worktree", str(self.tmp / "new"))
        self.assertEqual(item.verdict, "look")
        self.assertIn("no commits yet", item.why)

    def test_the_worktree_with_the_base_branch_stays(self):
        self.git("checkout", "-q", "-b", "current")
        self.git("worktree", "add", "-q", self.tmp / "base", "main")
        self.assertEqual(self.item("worktree", str(self.tmp / "base")).verdict, "keep")

    def test_a_leftover_folder_git_no_longer_knows_needs_a_look(self):
        self.worktree("done", "a.txt")
        leftover = self.repo / ".claude" / "worktrees" / "leftover"
        leftover.mkdir()
        (leftover / "result.json").write_text("{}")
        self.assertEqual(self.item("folder", ".claude/worktrees/leftover").verdict, "look")


    def test_a_folder_that_holds_a_worktree_is_no_leftover_but_what_lies_beside_it_is(self):
        home = self.repo / ".claude" / "worktrees"
        self.git("worktree", "add", "-q", "-b", "feat/x", home / "feat" / "x")
        (home / "feat" / "old").mkdir()
        (home / "feat" / "notes.md").write_text("idea\n")
        self.assertEqual([i.name for i in self.survey().items if i.kind == "folder"],
                         [".claude/worktrees/feat/notes.md", ".claude/worktrees/feat/old"])

    def test_a_worktree_reached_through_a_link_is_no_leftover(self):
        (self.tmp / "elsewhere").mkdir()
        (self.repo / ".claude").mkdir()
        (self.repo / ".claude" / "worktrees").symlink_to(self.tmp / "elsewhere")
        self.git("worktree", "add", "-q", "-b", "x", self.repo / ".claude" / "worktrees" / "x")
        self.assertEqual([i.name for i in self.survey().items if i.kind == "folder"], [])


class Remove(WorktreeProject):
    def remove(self, **names):
        self.survey()  # writes prs.json
        return cleanup.remove(self.repo, **names)

    def heads(self) -> list[str]:
        return self.git("for-each-ref", "refs/heads", "--format=%(refname:lstrip=2)").split()

    def test_removes_a_worktree_then_its_branch_and_logs_how_to_restore_it(self):
        path = self.worktree("done", "a.txt")
        tip = self.git("rev-parse", "done")
        results = self.remove(worktrees=[".claude/worktrees/done"], branches=["done"])
        self.assertTrue(all(r.done for r in results), results)
        self.assertFalse(path.exists())
        self.assertNotIn("done", self.heads())
        log = (self.repo / ".git" / "cleanup-log.txt").read_text()
        self.assertIn(f"git branch done {tip}", log)

    def test_the_logged_commands_restore_names_a_shell_would_misread(self):
        name = "it's;touch$IFS`hacked`"
        tip = self.branch(name, "a.txt")
        self.git("push", "-q", "origin", name)
        path = self.tmp / "my work"
        self.git("worktree", "add", "-q", path, name)
        self.squash(name)
        self.pr(1, name, tip)
        results = self.remove(worktrees=[str(path)], branches=[name], remotes=[name])
        self.assertTrue(all(r.done for r in results), results)
        log = (self.repo / ".git" / "cleanup-log.txt").read_text().splitlines()
        for line in (log[1], log[2], log[0]):  # the worktree needs its branch
            subprocess.run(["sh", "-c", line.split("Restore: ")[1]], cwd=self.repo, check=True, capture_output=True)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=path), tip)
        self.assertIn(tip, self.git("ls-remote", "--heads", "origin", name))

    def test_refuses_whatever_is_not_stale_now(self):
        self.branch("wip", "a.txt")
        path = self.worktree("done", "b.txt")
        (path / "new.txt").write_text("written after the survey\n")
        results = self.remove(worktrees=[".claude/worktrees/done"], branches=["wip", "main", "typo"])
        self.assertFalse(any(r.done for r in results), results)
        self.assertTrue(path.exists())
        self.assertIn("wip", self.heads())

    def during_the_delete(self, command: str) -> None:
        """Run a shell command once, after cleanup logged a deletion and before git carries it out."""
        real = shutil.which("git")
        stand_in = self.tmp / "bin" / "git"
        stand_in.write_text(f'#!/bin/sh\nif [ -e "{self.repo}/.git/cleanup-log.txt" ] && mkdir "{self.tmp}/ran" 2>/dev/null\n'
                            f'then {command}\nfi\nexec "{real}" "$@"\n')
        stand_in.chmod(0o755)

    def test_a_file_written_during_the_delete_saves_its_worktree(self):
        path = self.worktree("done", "a.txt")
        self.git("config", "status.showUntrackedFiles", "no")
        self.during_the_delete(f'echo idea > "{path}/notes.md"')
        self.assertFalse(self.remove(worktrees=[".claude/worktrees/done"])[0].done)
        self.assertTrue((path / "notes.md").exists())

    def test_a_branch_that_moves_during_the_delete_stays(self):
        self.branch("old")
        work = self.branch("work", "new.txt")
        self.during_the_delete(f'"{shutil.which("git")}" -C "{self.repo}" update-ref refs/heads/old {work}')
        self.assertFalse(self.remove(branches=["old"])[0].done)
        self.assertEqual(self.git("rev-parse", "old"), work)

    def test_an_alias_of_a_branch_stays_and_so_does_that_branch(self):
        self.git("symbolic-ref", "refs/heads/master", "refs/heads/main")
        unpushed = self.commit("unpushed.txt", "x\n")
        result = self.remove(branches=["master"])[0]
        self.assertEqual(self.git("for-each-ref", "refs/heads/main", "--format=%(objectname)"), unpushed)
        self.assertFalse(result.done)
        self.assertIn("alias of main", result.note)

    def test_a_branch_a_worktree_still_uses_stays(self):
        self.worktree("open")
        rebasing = self.worktree("rebasing", "a.txt")  # git has a detached HEAD there until the rebase ends
        subprocess.run(["git", "rebase", "-q", "-x", "false", "rebasing~1"], cwd=rebasing, capture_output=True)
        self.assertEqual(self.git("branch", "--show-current", cwd=rebasing), "")
        results = self.remove(branches=["open", "rebasing"])
        self.assertFalse(any(r.done for r in results), results)
        self.assertLessEqual({"open", "rebasing"}, set(self.heads()))

    def test_a_removed_branch_leaves_no_settings_for_the_next_one_of_that_name(self):
        self.branch("old")
        self.git("push", "-q", "-u", "origin", "old")
        self.assertTrue(self.remove(branches=["old"])[0].done)
        self.assertNotIn("branch.old.", self.git("config", "--local", "--list", "--name-only"))

    def test_an_ignored_file_written_during_the_delete_saves_its_worktree(self):
        path = self.worktree("done", "a.txt")
        self.during_the_delete(f'echo KEY=1 > "{path}/.env"')
        self.assertFalse(self.remove(worktrees=[".claude/worktrees/done"])[0].done)
        self.assertTrue((path / ".env").exists())

    def test_a_commit_on_a_detached_head_during_the_delete_saves_its_worktree(self):
        path = self.worktree("done", "a.txt")
        self.git("checkout", "-q", "--detach", cwd=path)
        self.during_the_delete(f'"{shutil.which("git")}" -C "{path}" commit -q --allow-empty -m late')
        self.assertFalse(self.remove(worktrees=[".claude/worktrees/done"])[0].done)
        self.assertEqual(self.git("log", "-1", "--format=%s", cwd=path), "late")

    def test_ignored_files_go_only_as_they_were_read(self):
        name = ".claude/worktrees/done"
        path = self.worktree("done", "a.txt")
        (path / ".context").mkdir()
        (path / ".context" / "run.log").write_text("log\n")
        read = f"{name}:{self.item('worktree', name).ignored}"
        self.assertFalse(self.remove(worktrees=[name])[0].done)
        (path / "new.txt").write_text("x\n")
        self.assertFalse(self.remove(worktrees=[read])[0].done)
        (path / "new.txt").unlink()
        (path / ".env").write_text("KEY=1\n")
        self.assertFalse(self.remove(worktrees=[read])[0].done)
        (path / ".env").unlink()
        self.assertTrue(self.remove(worktrees=[read])[0].done)
        self.assertFalse(path.exists())

    def test_ignored_files_rewritten_since_they_were_read_stay(self):
        name = ".claude/worktrees/done"
        path = self.worktree("done", "a.txt")
        (path / ".env").write_text("KEY=1\n")
        os.utime(path / ".env", (1_000_000_000, 1_000_000_000))
        read = f"{name}:{self.item('worktree', name).ignored}"
        (path / ".env").write_text("KEY=2\n")
        os.utime(path / ".env", (1_000_000_000, 1_000_000_000))
        self.assertFalse(self.remove(worktrees=[read])[0].done)
        self.assertTrue(path.exists())

    def test_a_commit_does_not_stand_in_for_the_ignored_files(self):
        path = self.worktree("done", "a.txt")
        (path / ".env").write_text("KEY=1\n")
        tip = self.git("rev-parse", "done")
        self.assertFalse(self.remove(worktrees=[f".claude/worktrees/done:{tip}"])[0].done)

    def test_a_branch_that_was_read_goes_only_at_the_commit_that_was_read(self):
        read = self.branch("old-try", "a.txt")
        self.git("push", "-q", "origin", "old-try")
        self.pr(3, "in-review", self.branch("in-review", "b.txt"), state="OPEN")
        self.assertFalse(self.remove(branches=["old-try"])[0].done)
        self.assertFalse(self.remove(branches=[f"in-review:{self.git('rev-parse', 'in-review')}"])[0].done)
        self.git("checkout", "-q", "old-try")
        moved = self.commit("c.txt", "x\n")
        self.git("checkout", "-q", "main")
        self.assertFalse(self.remove(branches=[f"old-try:{read[:9]}"])[0].done)
        results = self.remove(branches=[f"old-try:{moved[:9]}"], remotes=[f"old-try:{read[:9]}"])
        self.assertTrue(all(r.done for r in results), results)
        self.assertNotIn("old-try", self.heads())
        self.assertIn(f"git branch old-try {moved}", (self.repo / ".git" / "cleanup-log.txt").read_text())

    def test_removes_a_remote_branch_unless_someone_pushed_to_it(self):
        for name in ("feature", "moved"):
            tip = self.branch(name, f"{name}.txt")
            self.git("push", "-q", "origin", name)
            self.squash(name)
            self.pr(len(self.prs) + 1, name, tip)
        self.git("clone", "-q", self.tmp / "origin.git", self.tmp / "colleague")
        self.git("checkout", "-q", "moved", cwd=self.tmp / "colleague")
        self.commit("more.txt", "x\n", cwd=self.tmp / "colleague")
        self.git("push", "-q", "origin", "moved", cwd=self.tmp / "colleague")
        results = {r.name: r.done for r in self.remove(branches=["feature"], remotes=["feature", "moved"])}
        self.assertEqual(results, {"feature": True, "moved": False})
        left = self.git("ls-remote", "--heads", "origin")
        self.assertNotIn("refs/heads/feature", left)
        self.assertIn("refs/heads/moved", left)


    def test_removes_and_restores_a_branch_on_a_remote_that_is_not_called_origin(self):
        tip = self.branch("done", "a.txt")
        self.git("push", "-q", "origin", "done")
        self.squash("done")
        self.pr(1, "done", tip)
        self.git("remote", "rename", "origin", "upstream")
        results = self.remove(branches=["done"], remotes=["done"])
        self.assertTrue(all(r.done for r in results), results)
        self.assertEqual(self.git("ls-remote", "--heads", "upstream", "done"), "")
        restore = (self.repo / ".git" / "cleanup-log.txt").read_text().splitlines()[1].split("Restore: ")[1]
        subprocess.run(["sh", "-c", restore], cwd=self.repo, check=True, capture_output=True)
        self.assertIn(tip, self.git("ls-remote", "--heads", "upstream", "done"))


class Scratch(WorktreeProject):
    def setUp(self):
        super().setUp()
        self.commit("docs/build.md", "Output goes to `.context/site/`.\n")
        for name, text in {"site/index.html": "x" * 5000, "site.old/index.html": "x" * 9000, "run.log": "log"}.items():
            path = self.repo / ".context" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def test_lists_a_scratch_folder_entry_by_entry_largest_first(self):
        entries = cleanup.scratch(self.repo, [])
        self.assertEqual([e.name for e in entries], [".context/site.old", ".context/site", ".context/run.log"])

    def test_leaves_out_worktrees_wherever_they_are_but_lists_what_lies_beside_them(self):
        for path in (".worktrees/one", ".worktrees/deep/two", ".context/three", "four"):
            self.git("worktree", "add", "-q", "--detach", self.repo / path)
        (self.repo / ".worktrees" / "notes.md").write_text("x" * 7000)
        names = [e.name for e in cleanup.scratch(self.repo, [])]
        self.assertEqual(names, [".context/site.old", ".worktrees/notes.md", ".context/site", ".context/run.log"])

    def test_lists_untracked_files_even_if_git_is_set_to_hide_them(self):
        self.git("config", "status.showUntrackedFiles", "no")
        (self.repo / "notes.md").write_text("idea\n")
        self.assertIn("notes.md", [e.name for e in cleanup.scratch(self.repo, [])])

    def test_names_the_tracked_files_that_mention_an_entry(self):
        mentions = {e.name: e.mentioned_in for e in cleanup.scratch(self.repo, [])}
        self.assertEqual(mentions, {".context/site": ["docs/build.md"], ".context/site.old": [], ".context/run.log": []})

    def test_lists_untracked_and_ignored_folders_whole_but_no_caches_or_worktrees(self):
        self.worktree("done", "a.txt")
        for name in ("evals/one.json", "__pycache__/x.pyc"):
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text("{}")
        names = [e.name for e in cleanup.scratch(self.repo, [])]
        self.assertIn("evals", names)
        self.assertFalse([n for n in names if "pycache" in n or "worktrees" in n], names)
        self.assertIn("evals/one.json", [e.name for e in cleanup.scratch(self.repo, ["evals"])])


class CommandLine(WorktreeProject):
    def cleanup(self, *args: str, cwd=None) -> subprocess.CompletedProcess:
        (self.tmp / "prs.json").write_text(json.dumps(self.prs))
        script = Path(__file__).parent / "cleanup.py"
        return subprocess.run([script, *args], cwd=cwd or self.repo, capture_output=True, text=True)

    def test_the_survey_prints_the_name_that_removes_a_worktree_with_ignored_files(self):
        path = self.worktree("done", "a.txt")
        (path / ".env").write_text("KEY=1\n")
        name = re.search(r"\S+/done:\w+", self.cleanup("survey").stdout)
        self.assertIsNotNone(name)
        removed = self.cleanup("remove", "--worktree", name.group())
        self.assertEqual(removed.returncode, 0, removed.stdout)
        self.assertFalse(path.exists())

    def test_remove_spares_worktrees_and_says_why_if_it_cannot_tell_who_uses_them(self):
        path, gone = self.worktree("done", "a.txt"), self.worktree("gone", "b.txt")
        shutil.rmtree(gone)
        lsof = self.tmp / "bin" / "lsof"
        lsof.write_text('#!/bin/sh\necho "not permitted" >&2\nexit 1\n')
        lsof.chmod(0o755)
        removed = self.cleanup("remove", "--worktree", ".claude/worktrees/done", ".claude/worktrees/gone", "--branch", "gone")
        self.assertTrue(path.exists())
        self.assertEqual(removed.returncode, 1)
        self.assertRegex(removed.stdout, r"REFUSED \.claude/worktrees/done: .*lsof failed")
        self.assertIn("removed .claude/worktrees/gone", removed.stdout)
        self.assertEqual(removed.stderr.count("WARNING: lsof failed"), 1)

    def test_a_bare_repo_with_worktrees_can_be_surveyed(self):
        bare = self.tmp / "app.git"
        self.git("clone", "-q", "--bare", self.tmp / "origin.git", bare)
        self.git("worktree", "add", "-q", self.tmp / "main", "main", cwd=bare)
        self.git("worktree", "add", "-q", "-b", "idea", self.tmp / "idea", cwd=bare)
        (self.tmp / "idea" / "README.md").write_text("stashed\n")
        self.git("stash", cwd=self.tmp / "idea")
        for cwd in (bare, self.tmp / "idea"):
            shown = self.cleanup("survey", cwd=cwd)
            self.assertEqual(shown.returncode, 0, shown.stderr)
            self.assertRegex(shown.stdout, r"stash@\{0\}: WIP on idea")
            self.assertRegex(shown.stdout.split("KEEP")[1], f"worktree {self.tmp}/main ")

    def test_of_several_remotes_without_an_origin_the_user_chooses_one(self):
        self.git("remote", "rename", "origin", "company")
        self.git("remote", "add", "fork", self.tmp / "fork.git")
        self.branch("idea")
        for args in (("survey",), ("remove", "--branch", "idea")):
            unsure = self.cleanup(*args)
            self.assertEqual(unsure.returncode, 2, unsure.stdout)
            self.assertIn("company, fork", unsure.stderr)
            self.assertIn("git config checkout.defaultRemote <name>", unsure.stderr)
        self.assertIn("refs/heads/idea", self.git("for-each-ref"))
        self.git("config", "checkout.defaultRemote", "company")
        shown = self.cleanup("survey")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertNotIn("WARNING: git fetch failed", shown.stdout)

    def test_survey_changes_nothing_and_remove_reports_refusals(self):
        self.worktree("done", "a.txt")
        self.branch("wip", "b.txt")
        before = self.git("for-each-ref")
        shown = self.cleanup("survey")
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertIn(".claude/worktrees/done", shown.stdout)
        self.assertIn("1 commit not in main, no PR", shown.stdout)
        self.assertEqual(self.git("for-each-ref"), before)
        removed = self.cleanup("remove", "--worktree", ".claude/worktrees/done", "--branch", "done", "wip")
        self.assertEqual(removed.returncode, 1)
        self.assertIn("REFUSED wip", removed.stdout)
        self.assertNotIn("refs/heads/done", self.git("for-each-ref"))
        self.assertIn("refs/heads/wip", self.git("for-each-ref"))


if __name__ == "__main__":
    unittest.main()
