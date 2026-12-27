# Propose a ship session

For a branch the user ships themselves: a revert would not undo it, the brief's Landing line says `you`, or the run was `review-only`. The ship session runs the project's hand-over tool, which the landing doc names, with a fresh context, and leaves this transcript intact.

Call `mcp__ccd_session__start_session` (load it with ToolSearch if deferred):

- `initiation: "own_initiative"`. A turn opened by a wake-up or another session's message cannot start a session, but it can propose one, and the card waits in this session until the user clicks it.
- `context: "fresh"`, `use_worktree: false`, so it works on this branch in this worktree.
- `effort`: `high`, or your own when that is lower, since a session cannot start one above itself. Read your own with `mcp__ccd_session_mgmt__get_session` (`"self"`); if it shows none, omit `effort`, so the session inherits yours. Omit `model`.
- `title`: `Ship: <the task in a few words>`. `name`: `-ship` after the branch's slug, cut to 24 characters of `[a-z0-9-]` in all.
- `background`: the project's goal in two sentences, and that `/land` reviewed this branch and handed it over.
- `prompt`:

```
Run <the hand-over tool> on the branch checked out here (`git branch --show-current`). /land reviewed it, fixed what it found, and handed it over because <the reason>. Its landing note is in `$(git rev-parse --git-dir)/landing-note.md`: read it first, since it says what was checked and what is left open. When you open the PR, start its body with that note under `## Landing note`.
```

Without a hand-over tool in the landing doc, the prompt runs `/open-pr`. Without a session-starting tool (plain CLI), print the command instead: `cd <worktree path> && claude "<the prompt>"`.

The hand-over line of your final message points at the card (or the command) and says what the user does there: answer the tool's questions and merge its PR.
