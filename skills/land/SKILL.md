---
name: land
description: Land a finished branch. Checks it against its task, runs a fresh-eyes review, fixes real bugs, then opens the PR for a small diff or hands a large one over, with a plain-language landing note either way. Use when told to land a branch, or when an implementer reports its branch done.
argument-hint: "[review-only] [base branch]"
---

# Land

Take a branch whose implementation is finished to one of two ends:

- **Shipped**: the PR is open, the app watches its CI, and the landing note is in the PR body. The user merges it later with `/merge-prs`.
- **Handed over**: the branch is reviewed and its fixes are committed, it stays local, the landing note says what the user still has to do, and a ship card in this session runs the project's hand-over tool with a fresh context.

The user decides from the landing note, often without reading the diff or the todo. So the note is what this skill produces. Every sentence in it is one you checked, written for a reader who has never seen this code.

Arguments: `$ARGUMENTS`. `review-only` → end handed over, whatever the size. A branch name → the base. Otherwise the base is the one the brief names, else the repository's default branch.

## Project rules

Read the landing doc that `CLAUDE.md` or `AGENTS.md` points to, such as `docs/agents/landing.md`. It names the test command, the diff review and checklist, the checks no diff review replaces, the small-diff threshold, the ship steps, and the tool that takes a handed-over branch. The project's fix-now-or-defer rule, if it has one, decides which findings get fixed now.

If the project has no landing doc, use these defaults: the test command from `AGENTS.md`, the README or CI config. The built-in `code-review` skill at `high` on the branch. A threshold of 200 changed lines. Ship by pushing and running `gh pr create`, with no version bump. Fix correctness defects now and note the rest in the report.

## 1. Understand

Collect the task, the report and the diff:

- **Task:** the brief or todo text in this conversation: its source text and its Done line. Without one, use the todo that the commits' `Todo:` trailer names, then the commit messages.
- **Report:** `$(git rev-parse --git-dir)/land-report.md` if it exists. Without it, use the implementer's last report in this conversation.
- **Diff:** `git fetch origin`, then all of `git diff origin/<base>...HEAD` and `git log origin/<base>..HEAD`.

Done when you can state, from the code or a run, what was wrong before the change with one concrete case (this input → this output → what it should have been), or, for a feature or refactor, the need it meets and what a reader can now see or do. Every hunk of the diff either serves the task or is on a list of hunks outside it.

## 2. Verify

- If the base moved, bring it in with `git merge origin/<base>`. A conflict in a bookkeeping file (version, changelog, todo list) is mechanical: keep both sides. A code conflict where you would have to choose one behaviour over another: run `git merge --abort`, then hand over with the conflict as the open question.
- Run the full test suite with the project's command, in the background. A failure goes to step 4 as a finding.
- Run each of the project's checks no diff review replaces that this diff can reach, and record each result. A reachable check that cannot run here gets its reason, and the branch is handed over, since the landing note cannot vouch for what that check covers.
- Check every claim in the report against the code or a command's output.

Done when the suite has run on this tree, every reachable check has a result or a reason, and every claim in the report is confirmed or on the list of wrong claims.

## 3. Review with fresh eyes

The reviewers get the diff, the task and the project's rules, and none of this conversation. They read the code as it is, not as someone meant it. Run both:

1. Start one `general-purpose` subagent in the background. Give it the task's source text and Done line, the diff command, the diff's size as the landing doc measures it, and the path of the project's review checklist. Ask it for three things: (a) where the diff does more or less than the task asks; (b) whether the tests check the behaviour the task asks for, or only pass; (c) each checklist class answered as the checklist's own rules require for a diff of this size.
2. Run the project's diff review yourself while the subagent works.

Done when both reviews have returned.

## 4. Fix

For each finding, confirm it in the code or reproduce it.

- **Not real:** drop it, with one line saying why.
- **A correctness defect** (as the project's rule defines one): fix it test-first with `/mattpocock-skills:tdd`, with the finding's reproduction as the agreed seam, and commit with the done marker if the brief names one.
- **Anything else:** record it where the project keeps deferred work (`TODOS.md` in most repos), with enough context to act on later. The problems the implementer's report lists as outside its scope go there too.

After the fixes, rerun the suite and every reachable check from step 2 on the final tree. Then review your own fix commits once for sibling paths and missing tests. A fix can carry the same bug class it repairs.

A finding whose fix goes beyond a local change ends this skill handed over, with the finding named. That covers a wrong approach, an unclear spec, and a fix that would need a third cycle.

Done when every finding is fixed, deferred with an entry, or dropped with a reason, and the suite and every reachable check pass on the final tree.

## 5. Choose the end

Ship only when all of these hold:

- The arguments do not say `review-only`. The brief's Landing line says `auto`, or there is no brief.
- The diff is under the project's small-diff threshold, measured the way the landing doc says.
- Every reachable check ran on the final tree and passed.
- Every figure that moved is one the task asked to move. For each one you have the old and new value and the reason the new one is right.
- Nothing from steps 2–4 is waiting on a decision.

Otherwise, hand it over.

## 6a. Ship

1. Follow the project's ship steps: version, changelog, todo list, then the commit.
2. `git push -u origin HEAD`.
3. `gh pr create --base <base>` with the project's title format. The body opens with the landing note under `## Landing note`, followed by the tests you ran and their results.
4. Call `mcp__ccd_pr__get_status`. If it does not show the PR, call `mcp__ccd_pr__bind_pr` with the PR's URL. Then turn on `mcp__ccd_pr__set_monitor` with `auto_fix: true`, so the app wakes this session on CI failures and review comments.

If the push or the PR is refused (by the app, auto mode or a hook), stop there. End with the landing note and the question `Ship it?` as your last line. The user's answer opens a turn in which they have asked for the push. A refused `bind_pr` or `set_monitor` does not stop shipping; say in your final message that the app is not watching CI.

After the PR is open, the app may wake this session for a CI failure or a review comment. Fix what this branch caused, test-first. Before each push, rerun the suite and the reachable checks and review the new commits as in step 4. After it, rewrite the landing note in the PR body (`gh pr edit --body-file`), with the verdict `look first` if something now needs the user. A failure this branch did not cause goes on the note's Left open line.

Done when the PR is open with the landing note in its body and the monitor is on or its refusal is noted, or the push refusal is reported with the question.

## 6b. Hand over

Commit every fix and leave the branch local. Write the landing note with the verdict `look first`, and save it to `$(git rev-parse --git-dir)/landing-note.md`, so the PR that later ships the branch can carry it. On its Next line, name the tool the landing doc gives for a handed-over branch, and why this branch went there.

Then put that tool one click away: propose a **ship session** with `mcp__ccd_session__start_session` (load it with ToolSearch if deferred). The user would otherwise clear this session and type the tool themselves; a fresh session gives it the same clean context and leaves this transcript intact.

- `initiation: "own_initiative"`. A turn opened by a wake-up or another session's message cannot start a session, but it can propose one, and the card waits in this session until the user clicks it.
- `context: "fresh"`, `use_worktree: false`, so it works on this branch in this worktree.
- `effort`: `high`, or your own when that is lower, since a session cannot start one above itself. Read your own with `mcp__ccd_session_mgmt__get_session` (`"self"`); if it shows none, omit `effort`, so the session inherits yours. Omit `model`.
- `title`: `Ship: <the task in a few words>`. `name`: `-ship` after the branch's slug, cut to 24 characters of `[a-z0-9-]` in all.
- `background`: the project's goal in two sentences, and that `/land` reviewed this branch and handed it over.
- `prompt`:

```
Run <the hand-over tool> on the branch checked out here (`git branch --show-current`). /land reviewed it, fixed what it found, and handed it over because <the reason on the Next line>. Its landing note is in `$(git rev-parse --git-dir)/landing-note.md`: read it first, since it says what was checked and what is left open. When you open the PR, start its body with that note under `## Landing note`.
```

No session-starting tool (plain CLI): put the command on the hand-over line instead, `cd <worktree path> && claude "<the prompt>"`.

Done when the tree is clean, the landing note is saved, and the ship card is shown or the command is printed.

## Landing note

```
**Verdict: merge** | **Verdict: look first** — <one line: why>

**What was wrong:** <the problem as a reader of the output would meet it, with the concrete case from step 1>.
**Why it matters:** <who or what it affected, and how widely>.
**What changed:** <the fix in two or three plain sentences; name a file only where it helps>.
**Figures:** <none moved, and how you know> | <name: old → new, and why the new one is right> | <unchecked, and why>.
**Checked:** <the suite (test count), each reachable check with its result, the two reviews: n fixed, n deferred (where), n dropped>.
**Left open:** <deferred items, claims you could not check, and what a reader of the PR should look at> | nothing.
**Next:** /merge-prs <PR> | <the hand-over tool, and why>
```

`merge` means the user can merge without reading the diff. A shipped branch always has it, since anything that needs the user's eyes ends handed over. `look first` names what to look at.

Your final message is the landing note plus the PR link or the hand-over line. The hand-over line points at the ship card (or the command) and says what the user does there: answer the tool's questions and merge its PR. Nothing else.
