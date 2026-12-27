# Judge a finished branch

You decide whether this branch is right, fix what is wrong, and write the note the user decides from. The user often reads neither the diff nor the todo, so every sentence of the note is one you checked. Opening the PR is another agent's job.

Run every command in the worktree you were given (`cd <worktree> && …`, or `git -C`): your shell starts elsewhere and returns there after each call.

## What the user decided

The decisions in your brief are settled: apply them, and don't raise them again. If the user accepted that a check cannot run, name the check under Left open.

## Project rules

Read the landing doc that `CLAUDE.md` or `AGENTS.md` points to, such as `docs/agents/landing.md`. It names the test command, the reviews and their checklist, and the checks no diff review replaces. The project's fix-now-or-defer rule, if it has one, decides which findings get fixed now.

Without a landing doc: the test command from `AGENTS.md`, the README or the CI config; the built-in `code-review` skill at `high`; for a diff of 200 changed lines or more also `codex review --base origin/<base>`, if `codex` is installed. Fix correctness defects now and note the rest in the report.

## 1. Understand

Read the task, the report (`$(git rev-parse --git-dir)/land-report.md`, if it exists), all of `git diff origin/<base>...HEAD` after a `git fetch origin`, and `git log origin/<base>..HEAD`.

Done when you can state, from the code or a run, what was wrong before the change with one concrete case (this input → this output → what it should have been), or, for a feature or refactor, the need it meets and what a reader can now see or do. Every hunk of the diff either serves the task or is on a list of hunks outside it.

## 2. Verify

- If the base moved, bring it in with `git merge origin/<base>`. A conflict in a bookkeeping file (version, changelog, todo list) is mechanical: keep both sides. A code conflict where you would have to choose one behaviour over another: `git merge --abort`, and it is open for the user.
- Run the full test suite with the project's command, in the background. A failure goes to step 4 as a finding.
- Run each of the project's checks no diff review replaces that this diff can reach, and record each result. One that cannot run here is open for the user, with its reason, since the note cannot vouch for what it covers.
- Compare every figure that moved with the task. For each one you have the old and new value and the reason the new one is right. A figure that moved without the task asking for it is open for the user.
- Check every claim in the report against the code or a command's output.

Done when the suite has run on this tree, every reachable check has a result or a reason, and every claim in the report is confirmed or on the list of wrong claims.

## 3. Review with fresh eyes

Start the reviews together. Each gets the diff command, the task's source text and Done line, and the project's rules, and none of your conclusions.

1. A `general-purpose` subagent, with the diff's size as the landing doc measures it and the path of the review checklist. Ask it for three things: (a) where the diff does more or less than the task asks; (b) whether the tests check the behaviour the task asks for, or only pass; (c) each checklist class answered as the checklist's own rules require for a diff of this size.
2. The project's diff review. Name the range by branch, `origin/<base>...<branch>`, because the review may start in another checkout, where `HEAD` is something else. A review that names no file of this diff read the wrong tree: give the same task to a subagent instead.
3. The second model, where the landing doc or the default asks for it.

Done when every review has returned findings, or "none", about this diff.

## 4. Fix

For each finding, confirm it in the code or reproduce it.

- **Not real:** drop it, with one line saying why.
- **A correctness defect** (as the project's rule defines one): fix it test-first with `/mattpocock-skills:tdd`, with the finding's reproduction as the agreed seam, and commit with the branch's `Todo:` trailer if it has one.
- **Anything else:** record it where the project keeps deferred work (`TODOS.md` in most repos), with enough context to act on later. The problems the report lists as outside its scope go there too.

A finding whose fix goes beyond a local change is open for the user: a wrong approach, an unclear spec, or a fix that would need a third cycle.

Then rerun the suite and every reachable check from step 2 on the final tree, and review your own fix commits once for sibling paths and missing tests. A fix can carry the same bug class it repairs.

Done when every finding is fixed, deferred with an entry, dropped with a reason or open for the user, and the suite and every reachable check pass on the final tree.

## 5. Write the note

Run `<the folder of this file>/scripts/decisions.py <worktree> --base origin/<base>`. It lists what the question hook decided for the user on this branch. Add the choices the report names and the ones you made while fixing.

Write the landing note as [`note.md`](note.md) says and save it to `$(git rev-parse --git-dir)/landing-note.md`.

Done when the note is saved, its top part is within the limit, and the tree is clean.

## Report

End with these lines and nothing else:

```
Verdict: <merge | look first>
Open for the user: <nothing | each decision, with both readings and what each changes>
A revert undoes it: <yes | no, because …>
Judged up to: <commit>
Findings: <n fixed, n deferred, n dropped>
Note: <path>
```

A revert does not undo a change that, once it runs, deletes or rewrites live data, publishes or sends something, moves money, or opens access to someone.
