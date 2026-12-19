---
name: daily-review
description: Review one day of work on the current project, with what was completed, what is still in progress and how the project moved forward.
disable-model-invocation: true
argument-hint: "[today | yesterday | YYYY-MM-DD]"
---

# Daily review

Tell the user what their day on this project amounted to. They often run several sessions at once, so they remember pieces of the day, not the whole. The review is a message in this chat. It changes nothing in the project.

Arguments: `$ARGUMENTS`. A day, or nothing for today. A day runs from 04:00 to 04:00, so a review just after midnight covers the evening before.

## 1. Gather

Run `scripts/day_activity.py [day]` from this skill's folder, with the project as the working directory. Write its output to a temporary file outside the project and read that in full: a busy day's list is longer than a command may print. It lists the day's commits, pull requests, issues and Claude Code sessions across every branch and worktree, plus the work open right now. A pull request marked "3 commits" got that many commits that day, even if it was opened later. For branches merged and deleted since, that mark is the only trace of the day's commits.

In a folder without git it lists only sessions. Then the files modified that day (`find . -type f -newermt ...`) take the place of commits as evidence, and the project's own notes take the place of README and roadmap.

Then read what the list can't tell you:

- **What the project is for, and what it is heading to:** the README's opening, and the roadmap, milestone or release section of the project's docs or `TODOS.md`.
- **What merged work changed:** the body of each PR merged that day (`gh pr view N --json body`), and the day's new changelog entries. For commits without a PR, `git show --stat`.
- **Sessions whose outcome is unclear** from their title, prompts and last answer: `scripts/day_activity.py [day] --session <id> [<id> ...]` prints the reply that closed each turn that day.
- **Open questions:** every question or decision a session left for the user. They mostly stand at the end of a last answer. Where the user typed several prompts, earlier replies can hold some too: read those with `--session`. Check whether a later prompt, commit or session settled each one.

Done when you can say for every session and every commit which piece of work it belongs to and how that piece stood at the end of the day, and when you have a list of the questions that were still open then.

## 2. Sort into pieces of work

A **piece of work** is one thing the user wanted, such as a feature, a fix, a decision or an answered question. It often spans several sessions (plan, implement, review, ship), a branch and a PR. A session without prompts was started by another session and belongs to that one's piece. Leave out the session that is running this review, unless it did other work too.

Give each piece one state, from the evidence and not from what a session said about itself:

- **Completed:** merged or committed to the base branch that day. Work that produces no commit counts when its result exists: a question answered, a decision made, a document finished. A letter that is drafted but not sent is in progress. Work that merged with its manual checks still open is completed, but say that it is unchecked and put the check under what comes next.
- **In progress:** anything else that moved, including finished branches and open PRs that have not landed. Say what is missing, or that it is finished and waits to be merged.
- **Dropped:** tried and given up. Say why, because that is a result too.

A last answer is a snapshot: a later session, commit or PR overrides it. Commits marked "written earlier", also in the count on a pull request, were only rebased or amended that day: credit the day with landing them and say when the work was waiting from before. For a past day, the list's "now" states and open work describe the present. Report how things stood that evening, and add what has happened since in a few words. Running the script for the days after shows it.

## 3. Write the review

```
# <Project>, <weekday> <date>

<Two or three sentences: what the day was about and the most important result.>

## Completed
- **<piece of work>**: <what is different now for someone who uses or works on the project> (<PR link or commit>)

## Still in progress
- **<piece of work>**: <where it stands, and what it needs next>

## How the project moved forward
<One short paragraph.>

## Waiting for you
- <question or decision only the user can settle>

## Next
- <at most three steps>
```

- **Order** by importance to the project, not by time. Combine small chores into one line. Leave out a section that would be empty, and add `## Dropped` when there is something in it.
- **How the project moved forward** compares the project this morning with the project tonight, measured against the goal you found in step 1: what is possible, safer or decided now that wasn't before, and what still stands between here and the next milestone. Name the milestone only if the project's docs or the user name one. If the day was mostly upkeep or went sideways, say that.
- **Waiting for you** holds every open question from step 1, one line each, worded so the user can answer it without opening the session. Combine the ones that belong together.
- **Next** comes from open PRs and unfinished pieces.
- **For a past day,** both sections hold only what that day left open and what is still open now. Check it against later PRs, sessions and the project's todo list. Work that started later belongs to another day's review.
- **Length:** at most 450 words, even for a day with 25 sessions, so that it reads in two minutes. Give each piece one sentence, two for the most important one. Describe results in plain language. Counts of commits, lines and sessions are not results.

If the list is empty, say that nothing happened on this project that day, and name the open work if there is any. If the script reports that `git fetch` or `gh` failed, say in one line what the review may be missing. If it reports the base branch as unknown, find out from the project's docs or the branches themselves where work lands before you call anything completed.
