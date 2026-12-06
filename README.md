# lucastack

My own Claude Code skills.

Each skill lives in `skills/<name>/` and is symlinked into `~/.claude/skills/<name>`, so Claude Code loads it under its plain name (`/dispatch`) and edits here take effect immediately.

| Skill | What it does |
|---|---|
| [`dispatch`](skills/dispatch/SKILL.md) | Triage the next todos (`TODOS.md` or GitHub issues), map dependencies and parallel waves, then start one routed session per picked todo. |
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
