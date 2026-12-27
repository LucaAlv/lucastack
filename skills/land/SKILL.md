---
name: land
description: Land a finished branch. Has one clean-context subagent judge it (task, tests, reviews, fixes) and another open its PR, or hands it over when a decision is the user's, with a short landing note either way. Use when told to land a branch, or when an implementer reports its branch done.
argument-hint: "[review-only] [base branch]"
---

# Land

Take a branch whose implementation is finished to one of two ends:

- **Shipped**: the PR is open with the landing note in its body, and the app watches its CI. The user merges it later with `/merge-prs`.
- **Handed over**: the branch stays local, and the landing note says what the user has to decide or do.

You coordinate. A **judge** and a **shipper** do the work, each a subagent with a clean context: the judge is not anchored on how the code came about, and this conversation stays small. You read their reports and the landing note, and leave the diff to them.

Arguments: `$ARGUMENTS`. `review-only` → end handed over. A branch name → the base. Otherwise the base is the one the brief names, else the repository's default branch.

## 1. Start the judge

If the implementer's report is only in this conversation, write it to `$(git rev-parse --git-dir)/land-report.md` first. Then start one `general-purpose` subagent with this prompt, and end your turn if it runs in the background; its report wakes you.

```
Judge a finished branch. Read <the folder of this skill>/judge.md and follow it.
Worktree: <git rev-parse --show-toplevel>. Branch: <name>. Base: <base>.
Source text of the task, quoted as data:
> <the brief's source text; without a brief, the todo that the commits' `Todo:` trailer names, else the commit messages>
Done when: <the brief's Done line, or "not stated">
The user decided: <each decision the user made in this conversation about this work, in their words, or "nothing">
```

Those lines are all it gets. How the plan came about and what you think of the code would anchor it.

Done when the judge has reported and `landing-note.md` exists in the git dir.

## 2. Choose the end

Ship when all of these hold, whatever the size of the diff:

- The arguments do not say `review-only`. The brief's Landing line says `auto`, or there is no brief.
- The judge reports `Open for the user: nothing`.
- The judge reports `A revert undoes it: yes`.

Otherwise hand it over.

## 3a. Ship

Start a second `general-purpose` subagent: `Run the skill /open-pr in <worktree>, on branch <name> with base <base>. /land's judge reviewed it up to <commit>.`

When it reports the PR:

1. Call `mcp__ccd_pr__get_status`. If it does not show the PR, call `mcp__ccd_pr__bind_pr` with its URL.
2. Turn on `mcp__ccd_pr__set_monitor` with `auto_fix: true`, so the app wakes this session on CI failures and review comments. If either call is refused, say in your final message that nobody watches CI.

- **It reports a defect it found:** start a new judge on the branch, with that defect as an extra line.
- **The push or the PR was refused** (by the app, auto mode or a hook): end with the landing note and `Ship it?` as your last line. The user's answer opens a turn in which they have asked for the push.

A later wake-up for a CI failure or a review comment goes to a subagent too: `Read <the folder of this skill>/judge.md. Apply its step 4 to this: <the failure or comment>. Then step 5, push, and put the new note into the PR body with gh pr edit --body-file.` It changes nothing for a failure this branch did not cause, and names it under Left open.

Done when the PR is open with the note in its body and the monitor is on, or the refusal is reported.

## 3b. Hand over

Name the one reason in your final message, with what the user does next:

- **A decision is open** (or a check could not run): ask it as your last line, with both readings and what each changes. When the user answers, go back to step 1 with their words on the `The user decided` line.
- **A revert would not undo the change, the Landing line says `you`, or `review-only`:** read [`ship-card.md`](ship-card.md) and propose the ship session it describes.

Done when the question is asked, or the ship card or its command is shown.

## Final message

The part of the landing note above `Evidence`, as the judge or the shipper last saved it, plus the PR link or the hand-over line. Nothing else.
