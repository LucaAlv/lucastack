# lucastack

My own Claude Code skills.

Each skill lives in `skills/<name>/` and is symlinked into `~/.claude/skills/<name>`, so Claude Code loads it under its plain name (`/dispatch`) and edits here take effect immediately.

| Skill | What it does |
|---|---|
| [`dispatch`](skills/dispatch/SKILL.md) | Triage the next todos (`TODOS.md` or GitHub issues), map dependencies and parallel waves, then start one owner session per picked todo (`/own`), detach it and stop. `/dispatch sweep` later shows where every todo stands and nudges owners the app failed to wake. |
| [`own`](skills/own/SKILL.md) | Own one dispatched todo from plan to landing: plan it by its gate, start a fresh implementer session in the same worktree, then land the branch with `/land`. Dispatch's brief starts it. |
| [`land`](skills/land/SKILL.md) | Land a finished branch. A judge in a clean context checks it against its task, runs the tests and fresh-eyes reviews and fixes real bugs; then `/open-pr` ships it, or the branch is handed over when a decision is the user's. Ends in a landing note of at most 250 words that also says what was decided for the user and where the agent stumbled. Reads the project's rules from the landing doc its `CLAUDE.md` points to. |
| [`open-pr`](skills/open-pr/SKILL.md) | Open the PR for a branch that is already reviewed: correct the docs the diff made wrong, close test gaps, then version, changelog, push and PR. No second code review. `/land` runs it. |
| [`merge-prs`](skills/merge-prs/SKILL.md) | Merge reviewed PRs one after another (`/merge-prs 249 250 251`): scan for conflicts that need a decision before merging anything, combine each PR with what landed before it (preparing the next while CI runs), renumber versions, test each tree once and wait for CI before each merge. |
| [`daily-review`](skills/daily-review/SKILL.md) | Review one day of work on the project you run it in (`/daily-review`, `/daily-review yesterday`): what was completed, what is still in progress and how the project moved forward. Reads commits, PRs, issues and Claude Code sessions across all branches and worktrees. |
| [`cleanup`](skills/cleanup/SKILL.md) | Clean up the project you run it in (`/cleanup`): find the branches, worktrees and scratch files (`.context` and the like) that hold no work any more, rescue what is still relevant, and delete the rest after one go-ahead. Recognises squash-merged branches by their PR and leaves worktrees that a running session uses. |
| [`sharpen-brief`](skills/sharpen-brief/SKILL.md) | Review and rewrite a prompt that hands a task to another agent, so the receiver can finish without guessing. Dispatch runs it on every brief; call it yourself on any prompt. |

## Install

```bash
git clone https://github.com/LucaAlv/lucastack.git ~/Projects/lucastack
```

```bash
for d in ~/Projects/lucastack/skills/*/; do ln -sfn "${d%/}" ~/.claude/skills/; done
```

## Add a skill

New skill: create `skills/<name>/SKILL.md`, then run the link loop above.

Existing skill in `~/.claude/skills`:

```bash
mv ~/.claude/skills/<name> ~/Projects/lucastack/skills/ && ln -s ~/Projects/lucastack/skills/<name> ~/.claude/skills/<name>
```
