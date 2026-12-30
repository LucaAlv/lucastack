---
name: cleanup
description: Clean up a project's branches, worktrees and scratch folders. Finds the ones that hold no work any more, rescues what is still relevant, and deletes the rest after one go-ahead.
disable-model-invocation: true
argument-hint: "[extra scratch folder ...]"
---

# Cleanup

Leave the project with only the branches, worktrees and scratch files that still hold work. Parallel sessions leave many behind, and the user can't tell from a name which ones matter. Find out for them, then delete what they approve.

Arguments: `$ARGUMENTS`. Folders to look through besides `.context`, `.scratch`, `scratch` and `tmp`. Usually empty.

## 1. Survey

Run `scripts/cleanup.py survey [--scratch <folder> ...]` from this skill's folder, with the project as the working directory. Write its output to a temporary file outside the project and read that in full. It gives every branch, worktree and branch on the remote one verdict:

- **stale**: proven to hold no work. Every commit is in the base branch or in a PR merged into it, or merging it would change nothing, and a worktree has no files of its own.
- **look**: may hold work. You find out in step 2.
- **keep**: in use, or tied to something that stays. It is the base branch, has an open PR or is what an open PR is based on, is a worktree that has the base branch, is locked, has a program running in it or has an unfinished rebase or merge, is only an alias of another branch, or belongs to one of these. The reason says which: "merged in #7, but its local branch stays" can go together with that local branch.

Trust these verdicts over `git branch --merged` and `git cherry`, which both report a squash-merged branch as unmerged. Pass on every `WARNING` line: without `gh`, for example, merged branches can show up under look. If the script stops because it can't tell which of several remotes holds the project, the user picks it.

Below the verdicts it lists stashes and everything in the main checkout that git doesn't track, with the tracked files that name each entry.

If `list_sessions` is available, call it with `limit: 200`. A worktree that is the `cwd` of a session in state `working` or `needs_input` is in use, whatever its verdict. For any other session in a worktree, note its title for the plan. Archived sessions don't count.

## 2. Find the work that is left

Settle every **look** item, stash and scratch entry by reading it, not by its name or age. A worktree often holds a different branch than its folder name says.

- **Commits that didn't land:** read the diff (`git diff <base>...<branch>`). Then check whether the base has the same change in another form, and whether the todo list, an issue or a later PR took it up or dropped it. The result is one of: *unfinished work*, *finished but never landed*, or *superseded by* a commit or PR you can name.
- **Branches on the remote that may be long-lived:** a deploy or release branch such as `production` holds no commits of its own either. Search the CI workflows, the deploy settings and the docs for its name. If something uses it, it stays. If nothing in the repository does, ask the user, because a hosting service can deploy from it without a trace here.
- **Uncommitted files:** the same question, for `git -C <worktree> diff` and the untracked files. That diff leaves out files the survey calls "hidden from git status", because someone told git to overlook them. Compare each with `git -C <worktree> show :<file>`.
- **A worktree that lost its `.git` file:** git can't compare its files any more. Compare them with the commit the survey printed, for example `git diff --no-index` against a fresh checkout of it, and look for files of its own.
- **Ignored files in a worktree:** git deletes these with the worktree, without a warning. Open notes, reports, results and settings. Tool folders mix both kinds: browser logs, hook caches and build output in `.gstack`, `.impeccable` or `.svelte-kit` hold nothing, while a QA report, a review or a mock in them is a result. Files that the project generates from tracked ones, such as an Xcode project, hold nothing either. A result needs rescuing only if its findings aren't recorded elsewhere: check the PR, the issues and the docs.
- **Scratch entries:** find out what each one is and whether it can be made again. Read the passages that name it in the project's docs and todo list, because some output can't be rebuilt and some waits for an open task. Judge groups together (`*-tests.log`, old copies of one build). An entry is *needed* (named as an input, a baseline or evidence for something open), *replaceable* (an older copy of something current, or output nobody uses now that a command rebuilds) or *unclear*. Settings, secrets and the build output the project currently works with are needed.

Done when every look item, stash and scratch entry has one of these results and the evidence for it. What you can't settle stays, and goes to the user as a question.

## 3. Show the plan and ask once

```
## Delete
| What | Why it is safe |
|---|---|
| 9 local branches: <names> | merged in #311 to #319 |
| the same 9 branches on the remote | same PRs |
| worktree <path>, <size if large> | merged in #318, only tool logs left in it |
| .context/<entries>, <size> | older copies of .context/site |

## Rescue first
- <file> from <worktree> goes to <main checkout's scratch folder>/<worktree name>/, because <what it says that is recorded nowhere else>

## Still relevant
- **<branch or folder>**: <what work is in it, and what it needs next>

## Your call
- <item>: <what it is, and what deleting it would lose>
```

A project without a scratch folder has no place for rescued files that git ignores. Offer to record the finding where the project keeps its todos instead.

List each name that will be deleted, and combine rows that share a reason. Put branches on the remote in their own row, because others see those. In a repository with other contributors, leave their branches out. Leave out empty sections.

End with one question that asks for the go-ahead. The user may take rows out. Delete nothing before they answer, and afterwards only what they approved.

## 4. Delete

1. Copy the rescued files, and check that they arrived.
2. `scripts/cleanup.py remove --worktree <paths> --branch <names> --remote <names>`, with the names as the survey prints them. It checks each one again, refuses what has changed since, and logs how to restore it in `.git/cleanup-log.txt`. For a branch you found superseded in step 2, write `<name>:<commit>` with the commit the survey printed: that removes it only if it hasn't moved since you read it. For a worktree whose ignored files you read in step 2, write `<path>:<code>` as that survey printed it: that removes it only if none of those files changed and none came or went since. After a refusal, read them again before you use a new code.
3. Scratch entries, leftover folders and worktrees that lost their `.git` file: `trash <paths>`. Then run `remove --worktree` for the last kind, to clear git's record of them. Things in the Trash stay recoverable, and the disk space comes back when the user empties the Trash.
4. Things under **Your call** that the user gave up: save uncommitted changes as patches in the scratch folder first. For files hidden from git status, first run `git -C <worktree> update-index --no-skip-worktree <files>` and the same with `--no-assume-unchanged`, or the patch won't have them. If something is staged, start with `git -C <worktree> diff --cached --binary HEAD > <name>-staged.patch`, because the next step overwrites a staged version that differs from the file. Then `git -C <worktree> add -A` and `git -C <worktree> diff --cached --binary HEAD > <name>.patch`. Check that the patches aren't empty. Then `git worktree remove --force <path>`, `git branch -D <name>` or `git stash drop <stash>`, and keep the hash it prints for the report.

A refusal means something changed, is in use, or can't be checked: without a working `lsof`, no worktree that still has its folder is removed. Read the reason, leave the item and report it, with any `WARNING` line.

## 5. Report

Run the survey again and report from it, in a few lines: what is gone, what was rescued and where it is, what was refused and why, and what still holds work with its next step. Say that `.git/cleanup-log.txt` holds the command that restores each branch, and that it works until git's garbage collection drops the commits, which can come soon for old ones. If scratch files went to the Trash, name the space that emptying it frees.

## Bundled script

`scripts/cleanup.py` runs on Python 3.9+ with only the standard library, and needs git 2.38 or newer. Tests: `python3 scripts/test_cleanup.py`.
