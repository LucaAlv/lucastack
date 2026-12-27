---
name: open-pr
description: Open the PR for a branch that is already reviewed. Corrects the docs the diff made wrong, closes test gaps, then writes version and changelog, pushes and opens the PR. Use after /land's judge, or when the user asks for a PR on a reviewed branch.
argument-hint: "[base branch]"
---

# Open the PR

The branch is reviewed: whether the code is right has been settled. You check the two things a code review tends to miss, the docs and the test gaps, and then open the PR.

Run every command in the branch's worktree. Read the project's landing doc (`CLAUDE.md` or `AGENTS.md` points to it, such as `docs/agents/landing.md`) for the test command and the ship steps. Without one: no version bump and no changelog, unless the repo keeps them.

## 1. Check that the review covers this branch

`$(git rev-parse --git-dir)/landing-note.md` and the commit you were given say what was reviewed. Commits after it may merge the base, touch the version, the changelog and the todo list, or come from an earlier run of steps 2 and 3 here (docs and tests only). Anything else, or no review at all: stop and report that `/land` has to run first.

If the base moved, `git merge origin/<base>`. One in a bookkeeping file keeps both sides. For a conflict in code, `git merge --abort`, stop and report it.

## 2. Correct the docs

List every name, option, file, number, rule and behaviour the diff changes. Search all the docs for each (`git grep -n`, over README, `docs/`, ADRs, changelog drafts, code docstrings and user-facing text), including docs the diff does not touch: that is where the wrong sentences are. Correct each sentence the diff made false, in place. Where a doc and the code disagree and the code might be the wrong one, that is a defect (step 3).

Done when every item on the list has been searched, and every hit is true, corrected, or about something else.

## 3. Close the test gaps

List each behaviour the diff adds or changes, with its error and empty cases, and name the test that would fail without it. For a gap, write that test. A new test that passes at once has to earn its place: break the code for a moment and see it fail.

A new test that fails on the branch's own code has found a defect. Leave the code as it is, stop, and report the defect with the test.

Done when every behaviour has its test, or a reason it cannot have one.

## 4. Release steps

Follow the project's ship steps: version, changelog, todo list, commit. Then run the full suite once on the final tree. If it fails, stop and report the failing test.

## 5. Open the PR

1. Set the note's `Next` line to `/merge-prs` (with the PR's number once it is open), and add to its Evidence what steps 2 and 3 changed. If one of them changes what the user should know, change the top part too, within its limit, and save the note.
2. `git push -u origin HEAD`.
3. `gh pr create --base <base>`, with the title in the project's format. The body is the landing note under `## Landing note`, then the tests you ran and their results. Afterwards put the PR's number into the `Next` line, in the body and in the saved note.

If the push or the PR is refused, stop there and report the refusal in its own words.

## Report

```
PR: <url> | refused: <the refusal> | stopped: <the defect with its test, the conflict or the failing test>
Docs corrected: <n, the most important one named>
Tests added: <n, for which behaviour>
Suite: <count, result, commit>
```
