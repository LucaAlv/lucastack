"""Tests for day_activity, on throwaway repos and transcript folders.

    python3 test_day_activity.py
"""
from __future__ import annotations

import json
import os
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
    def test_gives_every_answer_of_the_day_in_full_with_its_session_id(self):
        long = "word " * 1000
        self.transcript("-p-app", "0859ed65",
                        prompt("go", "2026-12-18T10:00:00.000Z", "/p/app", "1"),
                        record("assistant", long, "2026-12-18T10:10:00.000Z", "/p/app", "2"),
                        record("assistant", "Done.", "2026-12-18T10:20:00.000Z", "/p/app", "3"))
        [s] = self.sessions()
        self.assertEqual((s["id"], s["answers"]), ("0859ed65", [long.strip(), "Done."]))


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
                "commits": [{"committedDate": during}, {"committedDate": during}, {"committedDate": after}]}
        self.assertEqual([i["events"] for i in day_activity.events([item], window)], [["2 commits"]])


if __name__ == "__main__":
    unittest.main()
