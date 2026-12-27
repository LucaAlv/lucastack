---
name: own
description: Own one dispatched todo from plan to landing. Plans it by its gate, starts a fresh implementer session, then lands its branch with /land. Use when a /dispatch brief says to run /own.
---

# Own

You own one todo, from the brief `/dispatch` gave you to a shipped or handed-over branch. The work splits by session. You write the plan, then land the result. A fresh implementer session writes the code in this worktree, at the model and effort the brief's Implementer line names. The implementer's clean context keeps your planning out of its way. `/land` then has the result judged in a third clean context, so the check is anchored on neither of you.

The brief is in this conversation: Source text, Task, Why, Context, Where, Gate, Implementer, How, If stuck, Done when, Landing, Todo marker.

## 1. Plan by the brief's Gate

- **None:** go straight to step 2. The implementer gets the brief without a plan.
- **Self-reviewed plan:** write the plan, run the review skills the brief names on it, and fold in their findings. The `auq-adjudicator` hook answers questions of detail, in every session; what it escalates (direction, go-aheads, one-way doors) waits for the user. Then go to step 2 without waiting.
- **Human-approved plan:** you started in plan mode. Write the plan, run the review skills, fold in their findings, then present it with `ExitPlanMode` and wait for the user's approval. When you present it, add that the implementer may arrive as a card to click: after an approval, auto mode sometimes refuses a direct start.

A plan names the files to change, the failing tests to write first, the steps, and the checks that prove Done.

Done when the plan is final (approved, or reviewed with its findings folded in), or the gate is None.

## 2. Start the implementer

Call `mcp__ccd_session__start_session` with:

- `initiation: "user_asked"`, `context: "fresh"`, `use_worktree: false`, so it works in this worktree on this branch
- `model` and `effort` from the brief's Implementer line (omit `model` when it names your own model)
- `name`: `-impl` after the branch's slug, cut to 24 characters of `[a-z0-9-]` in all
- `background`: the project's goal in two sentences, and that an owner session reviews and lands the work
- `prompt`: the implementer brief below

```
<the brief's Source text, verbatim>

<the final plan, verbatim; leave this out for gate None>

<the brief's Task, Why, Context, Where, How and If stuck lines, verbatim>
Seams: the TDD skill asks you to agree the test seams first. They are agreed: <the tests the plan names | the checks in Done when, for gate None>.
Questions: ask by ending your turn with the question. Your owner session reads it and answers here; nobody else watches this session, so a question asked any other way waits unseen.
Done when: <the brief's Done when line>. Commit on <the output of `git branch --show-current`>, ending each commit message with the trailer `<Todo marker>`. Leave the branch local, because your owner session reviews it, pushes it and opens the PR. Once Done is met, and only then, write your report to `$(git rev-parse --git-dir)/land-report.md` and end your turn with the same report, in under 20 lines: what changed, what you verified and how, each claim a reviewer should check, each choice you made where another was reasonable (with the runner-up), what cost you a wrong turn, problems you noticed outside your scope, and anything left open.
```

If the start is refused, propose the same session with `initiation: "own_initiative"`. Tell the user to click its card in this session, and to say `land it` here once the implementer reports, because the app may not wake you for a session the user started from a card.

No session-starting tool (plain CLI): implement the plan yourself, as the brief's How line says, write the report file, and go to step 3.

Then end your turn. The app wakes you when the implementer ends a turn, unless it has stopped your process by then. So end with one line for the user: if the implementer finishes and this session stays quiet, say `land it` here, or run `/dispatch sweep` from a session in the main checkout. Waiting costs nothing.

Done when the implementer is running or its card is shown, and your turn has ended.

## 3. When the implementer reports

`/land` works through subagents, and their reports wake you too: continue `/land` where it stands. Once it has handed the branch over, a wake-up comes from the ship session it proposed (named `-ship`), which the user drives: end that turn with one line, without reading anything.

Before that, a wake-up, a message from `/dispatch sweep`, or the user's `land it` all mean the implementer ended a turn. The wake-up note quotes only the start of the implementer's last message. Read `land-report.md` if it exists, and the whole last message with `mcp__ccd_session_mgmt__list_events` (find the implementer's `local_…` id with `list_sessions` `{"linked": true}`).

- **Still working** (no `land-report.md`, and the message says work is under way, such as a test run in the background): end your turn and wait for the next wake-up.
- **Finished** (`land-report.md` exists and its commits are on the branch): run `/land`. The brief's Landing line decides whether `/land` may ship. If the branch already has a PR, `/land` has run: report its result instead of landing twice. If it has a `landing-note.md` and no PR, the judge is done: continue `/land` at its step 2.
- **Stopped with a question:** if the brief, the plan or the code settles it, answer with `SendMessage` to the implementer's `local_…` session id and end your turn. Otherwise end your turn with the question for the user: both readings, and what each would change.
- **Failed or stalled** (no commits, an error, a context limit): tell the user what happened, what is on the branch and what is left.

Done when `/land` has ended, or the question or failure is with the user.

## 4. Report

End with `/land`'s final message: the landing note, plus the PR link or the hand-over line.
