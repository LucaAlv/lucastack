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

If the judge ends without its report, look at `git status` and `git log` in the worktree and start a new judge; its commits so far count as part of the branch.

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

- **It reports `stopped`** (a defect, a code conflict, a failing suite): start a new judge, with the reason as an extra line `The shipper stopped: …`. A second stop for the same reason is open for the user.
- **It reports `refused`** (by the app, auto mode or a hook): end with the landing note and `Ship it?` as your last line. A yes opens a turn in which the user has asked for the push. Everything before the push is done by then, so do only step 5 of `/open-pr` yourself, from the push on.

A later wake-up for a CI failure or a review comment goes to a subagent too, with this prompt:

```
Read <the folder of this skill>/judge.md. Worktree: <path>. Branch: <name>. Base: <base>. PR: <number>.
Apply its step 4 to this: <the failure or comment>. A failure this branch did not cause changes nothing; name it under Left open.
Then do its step 5 and push. In the PR body, replace only the text under `## Landing note` with the new note.
```

Done when the PR is open with the note in its body and the monitor is on, or the refusal is reported.

## 3b. Hand over

Name the one reason in your final message, with what the user does next:

- **A decision is open** (or a check could not run): ask it as your last line, with both readings and what each changes. When the user answers, go back to step 1 with their words on the `The user decided` line.
- **A revert would not undo the change, the Landing line says `you`, or `review-only`:** read [`ship-card.md`](ship-card.md) and propose the ship session it describes.

Done when the question is asked, or the ship card or its command is shown.

## Final message

The part of the landing note above `Evidence`, as the judge or the shipper last saved it, plus the PR link or the hand-over line. Nothing else.
