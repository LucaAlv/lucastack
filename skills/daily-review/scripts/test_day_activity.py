"""Tests for day_activity, on throwaway repos and transcript folders.

    python3 test_day_activity.py
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timezone
from pathlib import Path

os.environ["TZ"] = "Europe/Berlin"
time.tzset()
sys.path.insert(0, str(Path(__file__).parent))
import day_activity  # noqa: E402


def utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class DayWindow(unittest.TestCase):
    def test_a_day_runs_from_4am_to_4am_local_time(self):
        start, end = day_activity.day_window(date(2026, 12, 18))
        self.assertEqual(start, utc("2026-12-18T03:00:00"))
        self.assertEqual(end, utc("2026-12-19T03:00:00"))

    def test_just_after_midnight_still_belongs_to_the_day_before(self):
        self.assertEqual(day_activity.day_of(utc("2026-12-18T23:55:00")), date(2026, 12, 18))
        self.assertEqual(day_activity.day_of(utc("2026-12-19T08:00:00")), date(2026, 12, 19))


def record(kind: str, text: str, at: str, cwd: str, uuid: str, **extra) -> dict:
    return {"type": kind, "uuid": uuid, "timestamp": at, "cwd": cwd, "gitBranch": "main",
            "message": {"content": [{"type": "text", "text": text}]}, **extra}


def prompt(text: str, at: str, cwd: str, uuid: str) -> dict:
    return record("user", text, at, cwd, uuid, origin={"kind": "human"})


class Sessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name)
        self.window = day_activity.day_window(date(2026, 12, 18))

    def transcript(self, folder: str, name: str, *records: dict) -> None:
        (self.store / folder).mkdir(exist_ok=True)
        with open(self.store / folder / f"{name}.jsonl", "a", encoding="utf-8") as f:
            f.writelines(json.dumps(r) + "\n" for r in records)

    def sessions(self) -> list:
        return day_activity.sessions([Path("/p/app")], self.window, self.store)

    def test_reports_title_prompts_and_last_answer_of_the_day(self):
        self.transcript("-p-app", "a",
                        prompt("the day before", "2026-12-17T10:00:00.000Z", "/p/app", "1"),
                        prompt("<system-reminder>\nnoise\n</system-reminder>\nadd a login", "2026-12-18T10:00:00.000Z", "/p/app", "2"),
                        record("assistant", "Login works.", "2026-12-18T10:30:00.000Z", "/p/app", "3"),
                        record("assistant", "next day", "2026-12-19T10:30:00.000Z", "/p/app", "4"),
                        {"type": "custom-title", "customTitle": "Old"},
                        {"type": "custom-title", "customTitle": "Login"})
        [s] = self.sessions()
        self.assertEqual((s["title"], s["prompts"], s["last_answer"]), ("Login", ["add a login"], "Login works."))

    def test_prompts_are_only_what_the_user_typed(self):
        at, cwd = "2026-12-18T10:00:00.000Z", "/p/app"
        self.transcript("-p-app", "a",
                        prompt("<command-message>review</command-message>\n<command-name>/review</command-name>\n<command-args>pr #1</command-args>", at, cwd, "1"),
                        record("user", "<task-notification>done", at, cwd, "2", origin={"kind": "task-notification"}),
                        record("user", "Another Claude session sent", at, cwd, "3", origin={"kind": "peer"}, isMeta=True),
                        record("user", "This session is being continued", at, cwd, "4", isCompactSummary=True))
        self.assertEqual(self.sessions()[0]["prompts"], ["/review pr #1"])

    def test_a_command_without_arguments_reads_as_typed(self):
        self.transcript("-p-app", "a", prompt("<command-message>ship</command-message>\n<command-name>/ship</command-name>",
                                              "2026-12-18T10:00:00.000Z", "/p/app", "1"))
        self.assertEqual(self.sessions()[0]["prompts"], ["/ship"])

    def test_a_shell_command_shows_without_its_output_which_can_hold_secrets(self):
        self.transcript("-p-app", "a", prompt("<bash-input>openssl rand -hex 10</bash-input><bash-stdout>c0ffee</bash-stdout><bash-stderr></bash-stderr>",
                                              "2026-12-18T10:00:00.000Z", "/p/app", "1"))
        self.assertEqual(self.sessions()[0]["prompts"], ["! openssl rand -hex 10"])

    def test_shell_output_stays_hidden_whatever_tags_it_contains(self):
        at, cwd = "2026-12-18T10:00:00.000Z", "/p/app"
        self.transcript("-p-app", "a", *(
            prompt(f"{before}<bash-input>cat x</bash-input><bash-stdout>{output}</bash-stdout><bash-stderr></bash-stderr>", at, cwd, output)
            for before, output in (("", "<command-name>c0ffee</command-name>"), ("", "a</bash-stdout>c0ffee"),
                                   ("", "<bash-input>c0ffee</bash-input>"),
                                   ("<system-reminder>noise</system-reminder>\n", "a</bash-stdout>c0ffee"))))
        self.assertEqual(self.sessions()[0]["prompts"], ["! cat x"] * 4)

    def test_a_prompt_that_mentions_a_command_tag_stays_whole(self):
        text = "why does <command-name>/x</command-name> fail?"
        self.transcript("-p-app", "a", prompt(text, "2026-12-18T10:00:00.000Z", "/p/app", "1"))
        self.assertEqual(self.sessions()[0]["prompts"], [text])

    def test_an_answer_that_mentions_a_command_tag_stays_whole(self):
        answer = "The parser reads <command-name>/x</command-name> now. Should I merge?"
        self.transcript("-p-app", "a", record("assistant", answer, "2026-12-18T10:00:00.000Z", "/p/app", "1"))
        self.assertEqual(self.sessions()[0]["last_answer"], answer)

    def test_includes_prompts_typed_while_claude_was_working(self):
        def queued(text, at: str, uuid: str, kind: str) -> dict:
            return {"type": "attachment", "uuid": uuid, "timestamp": at, "cwd": "/p/app", "gitBranch": "main",
                    "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": kind}}}
        self.transcript("-p-app", "a",
                        prompt("build it", "2026-12-18T10:00:00.000Z", "/p/app", "1"),
                        record("assistant", "Looking around.", "2026-12-18T10:01:00.000Z", "/p/app", "2"),
                        queued("in blue", "2026-12-18T10:02:00.000Z", "3", "human"),
                        queued([{"type": "text", "text": "and round"}], "2026-12-18T10:03:00.000Z", "4", "human"),
                        queued("<task-notification>done", "2026-12-18T10:04:00.000Z", "5", "task-notification"),
                        record("assistant", "Done.", "2026-12-18T10:05:00.000Z", "/p/app", "6"))
        [s] = self.sessions()
        self.assertEqual((s["prompts"], s["replies"]), (["build it", "in blue", "and round"], ["Done."]))

    def test_covers_worktrees_that_are_gone_but_not_neighbouring_projects(self):
        at = "2026-12-18T10:00:00.000Z"
        gone = "/p/app/.claude/worktrees/gone"
        self.transcript("-p-app--claude-worktrees-gone", "a", prompt("in a worktree", at, gone, "1"))
        self.transcript("-p-app-two", "b", prompt("another project", at, "/p/app-two", "2"))
        self.assertEqual([s["prompts"] for s in self.sessions()], [["in a worktree"]])

    def test_a_fork_shows_only_what_it_added(self):
        shared = prompt("plan it", "2026-12-18T10:00:00.000Z", "/p/app", "1")
        self.transcript("-p-app", "a", shared)
        self.transcript("-p-app", "b", shared, prompt("build it", "2026-12-18T11:00:00.000Z", "/p/app", "2"))
        self.assertEqual([s["prompts"] for s in self.sessions()], [["plan it"], ["build it"]])

    def test_gives_the_reply_that_closed_each_turn_in_full_with_the_session_id(self):
        long, cwd = "word " * 1000, "/p/app"
        self.transcript("-p-app", "0859ed65",
                        prompt("plan it", "2026-12-18T10:00:00.000Z", cwd, "1"),
                        record("assistant", "Looking around.", "2026-12-18T10:01:00.000Z", cwd, "2"),
                        record("user", "Base directory for this skill", "2026-12-18T10:02:00.000Z", cwd, "3", isMeta=True),
                        record("assistant", long, "2026-12-18T10:10:00.000Z", cwd, "4"),
                        record("user", "<task-notification>done", "2026-12-18T10:15:00.000Z", cwd, "5", origin={"kind": "task-notification"}),
                        record("assistant", "The run passed.", "2026-12-18T10:16:00.000Z", cwd, "6"),
                        prompt("build it", "2026-12-18T10:20:00.000Z", cwd, "7"),
                        record("assistant", "Done.", "2026-12-18T10:30:00.000Z", cwd, "8"))
        [s] = self.sessions()
        self.assertEqual((s["id"], s["replies"]), ("0859ed65", [long.strip(), "The run passed.", "Done."]))


class Command(unittest.TestCase):
    """Runs the script itself, with a throwaway home folder for the transcripts."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.folder = self.home / "letters"
        self.folder.mkdir()
        store = self.home / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(self.folder))
        store.mkdir(parents=True)
        self.question = "Should I send it?"
        with open(store / "0859ed65.jsonl", "w", encoding="utf-8") as f:
            for r in (prompt("write the letter", "2026-12-18T10:00:00.000Z", str(self.folder), "1"),
                      record("assistant", "word " * 1000 + self.question, "2026-12-18T10:10:00.000Z", str(self.folder), "2")):
                f.write(json.dumps(r) + "\n")

    def run_script(self, *args: str, cwd: Path | None = None, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, day_activity.__file__, "2026-12-18", *args], cwd=cwd or self.folder,
                              env={**os.environ, "HOME": str(self.home), **env}, capture_output=True, text=True)

    def git(self, *args: str, cwd: Path | None = None) -> None:
        at = "2026-12-18T12:00:00Z"
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=cwd or self.folder,
                       check=True, capture_output=True, env={**os.environ, "GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": at})

    def test_without_gh_installed_the_rest_is_still_listed(self):
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        only_git = self.home / "bin"
        only_git.mkdir()
        (only_git / "git").symlink_to(shutil.which("git"))
        result = self.run_script(PATH=str(only_git))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("## Pull requests\nunknown: `gh` failed", result.stdout)
        self.assertIn("open PRs unknown: `gh` failed", result.stdout)
        self.assertIn("asked: write the letter", result.stdout)

    def test_a_bare_repo_with_worktrees_lists_the_worktrees(self):
        self.git("init", "-q", "--bare", "-b", "main", "../app.git")
        self.git("worktree", "add", "-q", "--orphan", "-b", "main", "../app", cwd=self.home / "app.git")
        app = self.home / "app"
        self.git("commit", "-q", "--allow-empty", "-m", "first", cwd=app)
        (app / "draft.txt").touch()
        result = self.run_script(cwd=app)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"- main: 0 commits not on main, 1 uncommitted files ({app})", result.stdout)

    def test_a_repo_without_commits_still_lists_its_sessions_and_files(self):
        self.git("init", "-q", "-b", "main")
        (self.folder / "draft.txt").touch()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("asked: write the letter", result.stdout)
        self.assertIn("- main: 1 uncommitted files", result.stdout)

    def start_on(self, trunk: str) -> None:
        self.git("init", "-q", "-b", trunk)
        self.git("commit", "-q", "--allow-empty", "-m", "base")

    def unfinished_feature(self) -> None:
        self.git("checkout", "-qb", "feature")
        self.git("commit", "-q", "--allow-empty", "-m", "unfinished")

    def test_asks_the_remote_for_its_default_branch(self):
        self.start_on("trunk")
        self.git("init", "-q", "--bare", "-b", "trunk", "../origin.git")
        self.git("remote", "add", "origin", "../origin.git")
        self.git("config", "remote.origin.followRemoteHEAD", "never")  # newer git would set origin/HEAD when it fetches
        self.git("push", "-q", "origin", "trunk")
        self.unfinished_feature()
        out = self.run_script().stdout
        self.assertRegex(out, r"(?s)## Commits on origin/trunk\n- \w+ base .*## Commits not on origin/trunk\n- \w+ unfinished ")

    def test_never_calls_work_landed_when_the_base_branch_is_unknown(self):
        self.start_on("stable")
        self.unfinished_feature()
        out = self.run_script().stdout
        self.assertIn("Base branch unknown", out)
        self.assertRegex(out, r"- \w+ unfinished \(t, feature\)")

    def test_a_single_branch_is_its_own_base(self):
        self.start_on("stable")
        self.assertRegex(self.run_script().stdout, r"## Commits on stable\n- \w+ base ")

    def test_a_lone_local_branch_is_no_base_next_to_remote_branches(self):
        self.start_on("feature")
        self.git("update-ref", "refs/remotes/origin/trunk", "HEAD")  # and no remote that answers
        self.assertIn("Base branch unknown", self.run_script().stdout)

    def test_a_folder_without_git_still_lists_its_sessions(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("asked: write the letter", result.stdout)
        self.assertIn("Not a git repository", result.stdout)

    def test_the_list_keeps_the_end_of_the_last_answer_where_open_questions_are(self):
        self.assertIn(self.question, self.run_script().stdout)

    def test_session_works_without_git_too(self):
        self.assertIn(self.question, self.run_script("--session", "0859").stdout)


class Commits(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        self.window = day_activity.day_window(date(2026, 12, 18))

    def git(self, *args: str, at: str = "2026-12-18T12:00:00Z", authored: str | None = None) -> None:
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True,
                       env={**os.environ, "GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": authored or at})

    def commit(self, subject: str, **dates: str) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", subject, **dates)

    def test_separates_what_landed_from_what_is_still_on_a_branch(self):
        self.commit("yesterday", at="2026-12-17T12:00:00Z")
        self.commit("landed")
        self.git("checkout", "-qb", "feature")
        self.commit("unfinished")
        self.commit("tomorrow", at="2026-12-19T12:00:00Z")
        found = day_activity.commits(self.repo, "main", self.window)
        self.assertEqual({c["subject"]: (c["landed"], c["branch"]) for c in found},
                         {"landed": (True, "main"), "unfinished": (False, "feature")})

    def test_marks_older_work_that_was_only_rebased_today(self):
        self.commit("old", authored="2026-12-10T12:00:00Z")
        self.commit("new")
        found = day_activity.commits(self.repo, "main", self.window)
        self.assertEqual({c["subject"]: c["written_earlier"] for c in found}, {"old": True, "new": False})


class MergedBranches(unittest.TestCase):
    """A squash merge leaves the branch's own commits outside the base branch, although the work landed."""

    def left(self, branch: str, at: str = "2026-12-18T12:00:00Z", **pr) -> list:
        merged = {"headRefName": "feature", "mergedAt": "2026-12-18T15:00:00Z", "isCrossRepository": False, **pr}
        commit = {"landed": False, "branch": branch, "at": day_activity.parse_time(at)}
        return day_activity.without_merged_branches([commit], [merged])

    def test_drops_the_commits_of_a_merged_pr_local_and_remote(self):
        self.assertEqual(self.left("feature") + self.left("origin/feature"), [])

    def test_keeps_work_that_did_not_land(self):
        self.assertEqual(len(self.left("other")), 1)
        self.assertEqual(len(self.left("feature", mergedAt=None)), 1)
        self.assertEqual(len(self.left("feature", at="2026-12-18T16:00:00Z")), 1, "committed after the merge")
        self.assertEqual(len(self.left("feature", isCrossRepository=True)), 1, "a fork's branch of the same name")


class Tracker(unittest.TestCase):
    def test_says_what_happened_to_each_item_that_day(self):
        window = day_activity.day_window(date(2026, 12, 18))
        during, before = "2026-12-18T12:00:00Z", "2026-12-10T12:00:00Z"
        items = [
            {"number": 1, "createdAt": before, "mergedAt": during, "closedAt": during},
            {"number": 2, "createdAt": during, "mergedAt": None, "closedAt": None},
            {"number": 3, "createdAt": during, "mergedAt": None, "closedAt": during},
            {"number": 4, "createdAt": before, "mergedAt": None, "closedAt": None},
            {"number": 5, "createdAt": before, "mergedAt": "2026-12-19T12:00:00Z", "closedAt": "2026-12-19T12:00:00Z"},
        ]
        self.assertEqual({i["number"]: i["events"] for i in day_activity.events(items, window)},
                         {1: ["merged"], 2: ["opened"], 3: ["opened", "closed"]})


    def test_a_pr_opened_later_still_shows_the_day_its_commits_were_made(self):
        window = day_activity.day_window(date(2026, 12, 18))
        during, after = "2026-12-18T12:00:00Z", "2026-12-19T12:00:00Z"
        item = {"number": 6, "createdAt": after, "mergedAt": after, "closedAt": after,
                "commits": [{"committedDate": at, "authoredDate": at} for at in (during, during, after)]}
        self.assertEqual([i["events"] for i in day_activity.events([item], window)], [["2 commits"]])

    def test_tells_commits_that_were_only_rebased_that_day(self):
        window = day_activity.day_window(date(2026, 12, 18))
        during, before = "2026-12-18T12:00:00Z", "2026-12-10T12:00:00Z"
        rebased, new = {"committedDate": during, "authoredDate": before}, {"committedDate": during, "authoredDate": during}
        items = [{"number": 7, "commits": [rebased, new, new]}, {"number": 8, "commits": [rebased]}]
        self.assertEqual([i["events"] for i in day_activity.events(items, window)],
                         [["3 commits, 1 written earlier"], ["1 commit, 1 written earlier"]])


if __name__ == "__main__":
    unittest.main()
