# Dispatch sweep

Show where every dispatched todo stands and what the user does next, and nudge each owner that missed a wake-up.

A **missed wake-up**: the implementer ended a turn after its owner's last turn, and the app never woke the owner, so the branch waits with nobody landing it. It happens when the app has stopped the owner's process (`live: false`) by the time the implementer ends.

The sweep reads state and messages stalled owners. It starts no session and changes no branch. Run it from a session in the main checkout, such as the dispatch session: `list_sessions` leaves out the session that calls it, so a sweep inside an owner cannot see that owner. If this session's folder is one of the worktrees, stop and say so. Without session tools (plain CLI), classify from git and the PRs alone: a branch with `land-report.md` and no PR or landing note is ready, and the user says `land it` in its owner.

## 1. Gather

- **Base:** run `git fetch origin`, then test every done marker against `origin/<base>`. `/merge-prs` merges on GitHub, so the local base lags behind it.
- **Worktrees:** every entry of `git worktree list` after the first, which is the main checkout. For each, record its path, its branch (`git -C <path> branch --show-current`), and whether `land-report.md` and `landing-note.md` exist in `$(git -C <path> rev-parse --git-dir)`.
- **PRs:** `gh pr list --state all --head <branch> --json number,state,url,body` per branch. Keep the newest PR, and for an open one the `**Verdict:` line of its `## Landing note`.
- **Sessions:** `list_sessions` with `limit: 200`. If it returns 200, older sessions may be missing; say so in the report. A session belongs to a worktree when its `cwd` is that worktree's path. The **ship session** is the one whose `name` ends in `-ship`: `/land` proposed it for a handed-over branch. The **implementer** is the session whose `name` ends in `-impl`, or, apart from the ship session, whose `startedBy` is another session in the same worktree. With more than one, take the newest by creation time (`get_session` shows it). The **owner** is the session the implementer's `startedBy` names, else the worktree's one other session.
- **Dispatched:** a worktree is dispatched when it has an implementer, a `Todo:` trailer in its commits (`git log origin/<base>..<branch> --format=%B | grep '^Todo: '`), or a saved-plan row whose slug its branch matches. Match it to its row by the trailer, else by the slug. Every other worktree is **not dispatched**: list it and leave it alone.
- **Saved-plan rows with no worktree:** **merged** when the row's done marker is in `origin/<base>` (archiving an owner removes its worktree), else **not started**.

Done when every worktree has its branch, report and note files, PR and sessions, and every saved-plan row is matched to a worktree, merged, or not started.

## 2. Classify

Give each dispatched worktree the first state whose test matches:

| State | Test | Next step |
|---|---|---|
| **Merged** | its done marker is in `origin/<base>`, or its newest PR is merged | archive the owner session, if one is left; its implementer goes with it |
| **Needs you** | any of the worktree's sessions has `state` `needs_input` | answer it in that session. Name what waits: a plan approval, a permission, a question |
| **Working** | any of the worktree's sessions has `state` `working` | wait |
| **PR open** | its newest PR is open | `/merge-prs <PR>`, with its verdict |
| **PR closed** | its newest PR is closed without a merge | the user reopens it or drops the todo |
| **Handed over** | `landing-note.md` exists | read the owner's last message (`list_events`, `limit: 3`): a question to answer or a ship card to click. If it ends with neither, `/land` stopped between judging and shipping: the user opens it and says `land it`. With a ship session: that one has stopped, so the user opens it |
| **Missed wake-up** | the implementer's `lastActivityAt` is later than the owner's, and the owner is `live: false` or the implementer's last activity is over 2 minutes old | nudge the owner (step 3) |
| **Owner stopped** | any other owner session, in any `state` or none | read its last message (`list_events`, `limit: 3`) and give the gist: a question for the user, a failure, or `/land`'s "Ship it?". If it waits on an implementer that is not working, read the implementer's last message too: the implementer has stopped, and the user opens it |
| **No owner** | no owner session in this worktree | nothing: its sessions are archived, or older than the list reaches |

The 2-minute rule leaves a live owner to the wake-up the app is about to send, so its branch is not landed twice.

Done when every dispatched worktree has exactly one state.

## 3. Nudge

Send each owner with a missed wake-up one message, with `SendMessage` and `to` set to the owner's `local_…` id (load it with ToolSearch if deferred):

> Your implementer <name> ended a turn after your last one, and the app did not wake you. Continue /own from step 3 now. The user ran /dispatch sweep, which sent this.

The owner treats a message from another session as a teammate's request, not as the user's approval, so if auto mode blocks its push, `/land` ends with "Ship it?" for the user. Send each message once. Then run `list_sessions` again: an owner that is `working`, or whose `lastActivityAt` moved, is **nudged**. Every other one goes under **you**, with the step: open it and say `land it`.

Done when every missed wake-up is nudged or listed under you.

## 4. Report

Show one table, grouped by who acts next: **you** (Needs you, PR open, PR closed, Handed over, Owner stopped, and nudges that did not start), **nudged**, **running** (Working), **done** (Merged), **other** (No owner, and worktrees not dispatched).

| Todo | Owner session | State | Next |

Link each owner session as `[title](#local_…)` and each PR by its URL. Under the table, list the saved-plan rows not started: each row still blocked, with what it waits for, and the unblocked ones as one command, `/dispatch <row numbers>`. Name the rows rather than `wave N`, because `wave N` starts every row of its wave, including the ones already running.

Done when every worktree and every saved-plan row has a state and a next step. If a merged todo still has an owner session, end with one question: archive those owner sessions? Archive them with `archive_session` only on the user's yes.
