---
name: merge-prs
description: Merge a set of open, already-reviewed GitHub PRs into the base branch one after another, updating each onto the previous merge, resolving the overlap mechanically, renumbering versions, testing and waiting for CI before each merge.
disable-model-invocation: true
argument-hint: "[249 250 251] [--repo owner/name]"
---

# Merge PRs

Land several reviewed PRs on the base branch in a fixed order. Each merge changes the base for the next PR, so every PR is brought up to date, combined with what landed before it, tested, and merged before the next one starts.

The user reviewed each PR **as it is now**. Your job is the mechanical combination: conflict resolution and version renumbering. Anything that changes what a reviewed PR does is the user's call, not yours.

Arguments: `$ARGUMENTS`. PR numbers merge in the order given. `--repo owner/name` when the checkout's origin is not the repo. With no numbers, go to step 1 and propose a set and an order.

## Ground rules

- **Approval covers exactly the PRs and order the user named.** Don't touch other PRs or branches, don't edit PR content beyond conflict resolution and renumbering, and don't publish releases or deploy.
- **Stop and ask, without merging, when:**
  - resolving a conflict means choosing one PR's behaviour over another's;
  - the combination changes a figure, a schema, a public format or user-facing output beyond what either PR already does on its own (two PRs bumping the same schema or format number counts);
  - tests or CI fail after the update and the fix isn't a mechanical part of combining the two changes;
  - a PR is a draft, has failing CI before you touch it, or its head moved since the user reviewed it (ask if unsure).

  Ask the user with one question that names the PR, the files and the two options. In a session started by another session, ask that session. While you wait, merge nothing after the PR in question; PRs before it are fine.
- **Work in scratch worktrees** (`git worktree add --detach <scratchpad>/wNNN …`). Never check out a PR branch in the user's checkouts, which other sessions may be using. Git refuses a branch that is checked out elsewhere anyway. Push with `HEAD:refs/heads/<branch>`.
- **Never type a SHA from memory.** Copy every SHA you pass to a command (`--match-head-commit`, `--force-with-lease`) from command output. A guessed one fails the merge.
- **Wait without polling.** Run test suites and `gh pr checks N --watch --interval 30` in the background and continue on their notification. No `sleep` loops.

## 0. Learn the repo (once)

Read `CLAUDE.md` / `AGENTS.md` / `README.md` / CI config (`.github/workflows/*`) for:

- **The full test command and interpreter.** Use the documented one, not a bare `python` or `pytest`: system Python may be too old or missing, and the documented runner may pin a version. Also run whatever CI runs before the tests, such as a compile or lint step.
- **The version scheme.** A `VERSION` file, `package.json`, `pyproject.toml`, the changelog header format, and whether PR titles carry the version (e.g. `v0.48.11.0 …`). The PR's own bump commit (`git show --stat <bump commit>`) tells you every file a version lives in.
- **The merge method.** `scripts/pr_overview.py` lists recent base commits. Single-parent `Title (#NNN)` subjects mean squash merges, and two-parent `Merge pull request #NNN` means merge commits. Use the same method.
- **Review rules.** A review checklist or "fix now or defer" rule in CLAUDE.md applies to the hunks you resolve. The PRs' own content was already reviewed.

## 1. Choose the set and the order

Run `scripts/pr_overview.py [PR ...] [--repo owner/name]` from the checkout. For each PR it shows CI, mergeability, whether it sits on the base tip, its merge commits and the version it claims. It also lists the files the PRs share, and which files would conflict for each pair and for each PR against the base (`git merge-tree`: no checkout, nothing written).

A PR opened by `/land` carries a `## Landing note` in its body (`gh pr view N --json body`). Under the overview, show one row per PR from it:

| PR | Verdict | What was wrong | Figures | Decided for you | Left open |

Shorten each field to a line without changing its meaning, and keep the verdict word as written. A PR without a landing note shows `—` in each field. For a landed PR, this table is how the user reviews it.

- **Numbers given:** use that order. Still run the overview to spot a draft, red CI or a PR that is already merged.
- **No numbers:** propose open, non-draft PRs with green CI. Put a PR before the PRs that build on it, then go oldest first. List a PR whose verdict is `look first` apart from the proposal, with the line that says what to look at. Show the overview and the landing table, and ask the user to confirm the set and order. "Reviewed" is theirs to say, since many repos have no formal GitHub reviews.

Done when you have an ordered list the user named or confirmed.

## 2. Find the decisions before merging anything

A conflict that needs the user is best asked while nothing is merged. Find those conflicts cheaply: no worktrees, no test runs.

PR *k* conflicts, roughly, where the overview shows a conflict between PR *k* and the base or any PR before it. Sort those files:

- **Bookkeeping** (version files, the changelog, the todo list): always mechanical, so don't open them now.
- **Docs:** usually mechanical (keep both). Open one only if both sides rewrote the same passage.
- **Code and tests:** open the hunks now. `git show $(git merge-tree --write-tree <earlier head> <PR head> | head -1):<path>` prints the merged file with its conflict markers, without a checkout. Decide whether both behaviours can survive.

Also look at shared code files that merge cleanly but where one PR adds a guard, query or constant and another PR adds new data or callers that reach it. A clean text merge can still combine two changes wrongly.

Ask every decision you find in one message, then continue. Build resolved previews of several PRs together in scratch worktrees only when code conflicts in two or more later PRs might interact, for example several PRs rewriting the same function. Usually that isn't the case, and the per-PR resolution in step 3 is enough.

Done when every conflict is either mechanical or answered by the user.

## 3. Merge each PR, in order, preparing the next while CI runs

Run every merge with `git -c rerere.enabled=true merge …`. Git records each resolution, and a later merge that meets the same conflict replays it ("Resolved 'X' using previous resolution"). Note whether `$(git rev-parse --git-common-dir)/rr-cache` existed before your first merge: once that directory exists, git turns rerere on for the whole repository, so step 4 removes it if you created it.

For PR *k*:

1. **Update the branch onto the current base.** `git fetch origin`, then in a scratch worktree at the PR's head:
   - **Already on the base tip** (the overview says so): nothing to do.
   - **Linear branch** (no merge commits): `git rebase origin/<base>` is fine.
   - **Branch with merge commits from the base:** merge `origin/<base>` into the branch instead. A linear rebase replays commits from before those merges and makes you redo conflicts they already resolved. With squash merges the result on the base is identical. Say in the report that you merged rather than rebased if the user asked for a rebase.

   If you prepared this PR while the previous one was in CI (item 5), rerere replays your resolutions here. A file it doesn't report as resolved met a conflict you didn't prepare for, so resolve that one now.
2. **Resolve the conflicts, keeping both PRs' changes:**
   - **Version:** each PR gets its own version, increasing in merge order. Keep the PR's bump level: if it went 0.48.10.0 → 0.48.11.0 and the base is now at 0.48.11.0, it becomes 0.48.12.0. Change it everywhere the PR's bump commit changed it, and in the PR title (`gh pr edit N --title`).
   - **Changelog (Keep a Changelog style):** `scripts/resolve_changelog.py CHANGELOG.md <new version>` puts the PR's entry on top under the new version and keeps the base's entries byte for byte. In a rebase the PR is the `theirs` side, so add `--pr-side theirs`. When the script refuses, resolve by hand to the same shape.
   - **Todo lists and docs:** keep every entry either side added. If one PR closed an item that the other PR amended, check in the combined code whether the closing change settles what the amendment describes. Drop the amendment only if it does, and report it. If two PRs rewrote the same sentence, write one sentence that makes both claims, check each claim against the combined code, and report it.
   - **Code and tests:** combine so both behaviours survive, as decided in step 2. A conflict step 2 didn't foresee that can't keep both behaviours means stop and ask.
3. **Test once.** Run CI's pre-test steps and the full suite with the repo's command, on this tree and only this tree. Every test must pass. Run it in the background. Apply the repo's review checklist to the hunks you resolved, not to the PRs' already-reviewed content.
4. **Commit and push.** Commit the merge with a message that names what it brings in, the new version and each resolution that wasn't purely textual. Then run `git push --force-with-lease=<branch>:<old head sha from gh pr view --json headRefOid> origin HEAD:refs/heads/<branch>`. The explicit lease matters because a detached worktree has no tracking ref, and a bare `--force-with-lease` would compare against nothing.
5. **Wait for CI in the background, and prepare PR *k+1* meanwhile.** In its scratch worktree, merge PR *k*'s pushed head into PR *k+1*'s head with rerere on, resolve as in item 2 (version *k+1*), and run no tests: this tree isn't final. Rerere records the resolution when you commit it locally or run `git rerere`. Once PR *k* is merged, throw the prepared merge away (`git checkout -f --detach origin/<branch>`) and do item 1 for PR *k+1* from its real head. A CI failure that isn't mechanical means stop and ask.
6. **Merge** with the repo's method. For squash merges: `gh pr merge N --squash --match-head-commit <headRefOid> --subject "<PR title> (#N)"`, and let GitHub write the body as it does for other merges.
7. **Verify** before updating the next PR: `gh pr view N --json state,mergeCommit` says MERGED, and after `git fetch`, `git rev-parse origin/<base>^{tree}` equals the tree of the commit you tested. That proves the base now holds exactly what passed. If the trees differ, something else landed or the merge method changed the tree: run the suite on `origin/<base>` before going on.

## 4. Finish

- Don't run the suite again on the base. Item 7's tree check for the last PR proves the base is the tree whose suite passed. Run it again only if that check failed or something landed after it.
- Remove the scratch worktrees (`git worktree remove`). Delete `rr-cache` only if you created it.
- Report, and nothing else:

```
Merged in order:
| PR | Final version | Merge commit |
|----|---------------|--------------|
| #249 | v0.48.11.0 | 4673ad9 |
| #250 | v0.48.12.0 (renumbered from v0.48.11.0) | d0faa50 |

<base> at <sha> is the tree that passed the full suite (<N> tests) on #250's branch. CI was green on each PR before its merge.

Resolutions that were not purely textual:
- #250, docs/adr/0007…: <what each side changed, what you kept, why it holds in the combined code>

Deviations from the request: <e.g. merged main into #250 instead of rebasing, and why>. Nothing else changed.
```

Link each PR as a markdown link to its GitHub URL. Leave out sections that are empty, except the table and the test line.

## Bundled scripts

Both run on Python 3.9+ and use only the standard library, so they work outside the repo's own environment. The conflict scan needs git 2.38 or newer.

- `scripts/pr_overview.py`: read-only planning view (`gh` + `git`), with the `git merge-tree` conflict scan. Tests: `python3 scripts/test_pr_overview.py`.
- `scripts/resolve_changelog.py`: resolves one changelog conflict hunk, refusing anything it can't do exactly. Tests: `python3 scripts/test_resolve_changelog.py`.
