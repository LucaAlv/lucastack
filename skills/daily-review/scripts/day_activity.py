#!/usr/bin/env python3
"""Show what happened in this project on one day: sessions, commits, PRs, issues, open work.

    day_activity.py [today | yesterday | YYYY-MM-DD] [--session ID ...]

With --session it prints only those sessions: the reply that closed each turn of the day, in full.

Run it from any checkout or worktree of the project, or from a folder without git,
where it lists only sessions. A day runs from 04:00 to
04:00 local time, so work past midnight counts towards the evening it belongs to.
It runs `git fetch`; everything else only reads.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

DAY_STARTS = time(4)
TRANSCRIPTS = Path.home() / ".claude" / "projects"
INJECTED = re.compile(r"\s*<(system-reminder|ide_opened_file|ide_selection|browser_instruction)>.*?</\1>", re.S)
SHELL = re.compile(r"<bash-input>(.*?)</bash-input>", re.S)
COMMAND = re.compile(r"(?:<command-message>.*?</command-message>\s*)?<command-name>(.*?)</command-name>(?:\s*<command-args>(.*?)</command-args>)?", re.S)


def day_window(day: date) -> tuple[datetime, datetime]:
    """Start and end of `day`. Each end gets its own UTC offset, so clock changes are handled."""
    return (datetime.combine(day, DAY_STARTS).astimezone(),
            datetime.combine(day + timedelta(days=1), DAY_STARTS).astimezone())


def day_of(moment: datetime) -> date:
    local = moment.astimezone()
    return local.date() if local.time() >= DAY_STARTS else local.date() - timedelta(days=1)


def records(path: Path) -> list[dict]:
    found = []
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                found.append(json.loads(line))
            except ValueError:
                continue  # a session that is still running can end in half a line
    return found


def is_queued_prompt(record: dict) -> bool:
    """A prompt typed while Claude was working is stored only as an attachment, not as a `user` record."""
    attachment = record.get("attachment") or {}
    return attachment.get("type") == "queued_command" and (attachment.get("origin") or {}).get("kind") == "human"


def text_of(record: dict) -> str:
    content = record["attachment"]["prompt"] if is_queued_prompt(record) else record.get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
    if record["type"] == "assistant":
        return content.strip()  # tags in an answer are just text it talks about
    while injected := INJECTED.match(content):
        content = content[injected.end():]
    content = content.strip()
    # Claude Code writes its own tags at the start of a record. Further in, they belong to what is quoted.
    if content.startswith("<bash-"):  # keep the command only: its output can hold secrets
        shell = SHELL.match(content)
        return f"! {shell[1].strip()}" if shell else ""
    command = COMMAND.match(content)
    if command:
        return " ".join(part.strip() for part in command.groups("") if part.strip())
    return INJECTED.sub("", content).strip()


def typed_by_user(record: dict) -> bool:
    """Claude Code also stores notifications, skill texts and peer messages as `user` records."""
    return is_queued_prompt(record) or record["type"] == "user" and (record.get("origin") or {}).get("kind") == "human"


def starts_turn(record: dict) -> bool:
    """Skill texts and compaction summaries are `user` records too, but arrive in the middle of a turn."""
    return record["type"] == "user" and bool(text_of(record)) and bool(
        record.get("origin") or not (record.get("isMeta") or record.get("isCompactSummary")))


def closing_replies(today: list[dict]) -> list[str]:
    """The last answer of every turn: what the user read when the session stopped, without its progress notes."""
    replies, latest = [], ""
    for record in today:
        if starts_turn(record) and latest:
            replies.append(latest)
            latest = ""
        elif record["type"] == "assistant":
            latest = text_of(record) or latest
    return replies + [latest] if latest else replies


def transcripts(roots: list[Path], window: tuple[datetime, datetime], store: Path) -> list[Path]:
    """Files that can hold records of these roots, written to since the window opened.

    Claude Code names a folder after the session's path with every other character as `-`. Removed
    worktrees leave their folders behind, so match by prefix and let `belongs_to` drop neighbours.
    """
    prefixes = tuple(re.sub(r"[^A-Za-z0-9]", "-", str(root)) for root in roots)
    return sorted((path for path in store.glob("*/*.jsonl")
                   if path.parent.name.startswith(prefixes) and path.stat().st_mtime >= window[0].timestamp()),
                  key=lambda path: (created(path), path.name))


def created(path: Path) -> float:
    stat = path.stat()
    return getattr(stat, "st_birthtime", stat.st_mtime)


def belongs_to(record: dict, roots: list[Path]) -> bool:
    cwd = Path(record.get("cwd") or "/")
    return any(root == cwd or root in cwd.parents for root in roots)


def sessions(roots: list[Path], window: tuple[datetime, datetime], store: Path = TRANSCRIPTS) -> list[dict]:
    """Claude Code sessions that were active in the window, oldest first."""
    found, seen = [], set()
    for path in transcripts(roots, window, store):
        everything = records(path)
        today = [r for r in everything if (r.get("type") in ("user", "assistant") or is_queued_prompt(r))
                 and in_window(r.get("timestamp"), window) and r.get("uuid") not in seen]  # a forked session starts with a copy of its parent's records
        seen.update(r.get("uuid") for r in today)
        if not today or not belongs_to(today[0], roots):
            continue
        titles = [r["customTitle"] for r in everything if r.get("type") == "custom-title"]
        replies = closing_replies(today)
        found.append({
            "title": titles[-1] if titles else "(untitled)",
            "prompts": [text_of(r) for r in today if typed_by_user(r) and text_of(r)],
            "replies": replies,
            "last_answer": replies[-1] if replies else "",
            "start": parse_time(today[0]["timestamp"]).astimezone(),
            "end": parse_time(today[-1]["timestamp"]).astimezone(),
            "branch": today[-1].get("gitBranch") or "no branch",
            "id": path.stem,
        })
    return sorted(found, key=lambda s: s["start"])


def in_window(stamp: str | None, window: tuple[datetime, datetime]) -> bool:
    return bool(stamp) and window[0] <= parse_time(stamp) < window[1]


def parse_time(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout


def commits(repo: Path, base: str | None, window: tuple[datetime, datetime]) -> list[dict]:
    """Commits on any branch, local or remote, whose commit date is in the window, oldest first.

    Without a base nothing counts as landed."""
    # --since-as-filter, not --since: that one stops at the first older commit it meets.
    dates = [f"--since-as-filter={window[0].isoformat()}", f"--until={window[1].isoformat()}"]
    on_base = set(git(repo, "rev-list", *dates, base).split()) if base else set()
    log = git(repo, "log", "--reverse", "--source", "--no-merges", *dates,
              "--format=%H%x1f%S%x1f%aI%x1f%cI%x1f%an%x1f%s", *([base] if base else []), "--branches", "--remotes")
    found = []
    for line in log.splitlines():
        sha, ref, authored, committed, author, subject = line.split("\x1f", 5)
        found.append({
            "sha": sha[:9], "subject": subject, "author": author, "landed": sha in on_base,
            "branch": re.sub(r"^refs/(heads|remotes)/", "", ref),
            "at": parse_time(committed), "written_earlier": parse_time(authored) < window[0],
        })
    return found


def without_merged_branches(found: list[dict], prs: list[dict]) -> list[dict]:
    """Drop the branch commits that landed through a PR; keep what was committed after its merge."""
    merged = {p["headRefName"]: parse_time(p["mergedAt"]) for p in prs if p["mergedAt"] and not p["isCrossRepository"]}
    return [c for c in found if c["landed"] or c["branch"].removeprefix("origin/") not in merged
            or c["at"] > merged[c["branch"].removeprefix("origin/")]]


def events(items: list[dict], window: tuple[datetime, datetime]) -> list[dict]:
    """The PRs or issues that were opened, merged, closed or committed to in the window, each with its `events`."""
    found = []
    for item in items:
        happened = [name for name, field in (("opened", "createdAt"), ("merged", "mergedAt"), ("closed", "closedAt"))
                    if in_window(item.get(field), window)]
        if "merged" in happened:  # GitHub also closes a PR when it merges it
            happened = [name for name in happened if name != "closed"]
        made = [c for c in item.get("commits", []) if in_window(c["committedDate"], window)]
        if made:  # the only trace of the day once a branch is squash-merged and deleted
            earlier = sum(parse_time(c["authoredDate"]) < window[0] for c in made)  # only rebased or amended that day
            happened.append(f"{len(made)} commit{'s' if len(made) > 1 else ''}"
                            + (f", {earlier} written earlier" if earlier else ""))
        if happened:
            found.append({**item, "events": happened})
    return found


def base_ref(repo: Path) -> str | None:
    """The branch that work lands on. None when the repo doesn't tell."""
    def remote_default() -> list[str]:
        """Asked only when `origin/HEAD` is missing: `git remote add` with an older git doesn't set it."""
        answer = subprocess.run(["git", "ls-remote", "--symref", "origin", "HEAD"], cwd=repo, capture_output=True, text=True)
        return re.findall(r"^ref: refs/heads/(\S+)", answer.stdout)

    def only_branch() -> list[str]:
        branches = git(repo, "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes").split()
        return branches if len(branches) == 1 else []

    def candidates():
        yield "origin/HEAD"
        yield from (f"origin/{name}" for name in remote_default())
        yield from ("origin/main", "origin/master", "main", "master")
        yield from only_branch()

    for ref in candidates():
        if subprocess.run(["git", "rev-parse", "-q", "--verify", ref], cwd=repo, capture_output=True).returncode == 0:
            return git(repo, "rev-parse", "--abbrev-ref", ref).strip()
    return None


def worktrees(repo: Path) -> list[Path]:
    """Every checkout of the project that still exists, the main one first. A bare repo has no files, so it is none."""
    entries = [entry.splitlines() for entry in git(repo, "worktree", "list", "--porcelain").split("\n\n")]
    paths = [Path(lines[0].split(" ", 1)[1]) for lines in entries if lines and "bare" not in lines]
    return [path for path in paths if path.is_dir()]


def gh(repo: Path, *args: str) -> str | None:
    """What `gh` printed. None when it failed or is not installed."""
    try:
        result = subprocess.run(["gh", *args], cwd=repo, capture_output=True, text=True)
    except FileNotFoundError:
        return None
    return result.stdout if result.returncode == 0 else None


def from_github(repo: Path, kind: str, fields: str, window: tuple[datetime, datetime]) -> list[dict] | None:
    """PRs (`pr`) or issues (`issue`) with events in the window. None when `gh` can't tell."""
    # Not `gh pr list --json commits`: it also asks for every commit's authors and hits GitHub's query size limit.
    query = """query($search: String!, $endCursor: String) {
      search(type: ISSUE, query: $search, first: 50, after: $endCursor) {
        pageInfo { hasNextPage endCursor }
        nodes { ... on %s { number title state createdAt closedAt %s } }
      }
    }""" % ({"pr": "PullRequest", "issue": "Issue"}[kind], fields)
    name = gh(repo, "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
    if name is None:
        return None
    since = window[0].astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    nodes = gh(repo, "api", "graphql", "--paginate", "-f", f"query={query}",
               "-f", f"search=repo:{name.strip()} is:{kind} updated:>={since}", "--jq", ".data.search.nodes[]")
    if nodes is None:
        return None
    items = [json.loads(line) for line in nodes.splitlines()]
    for item in items:
        item["commits"] = [node["commit"] for node in item.get("commits", {}).get("nodes", [])]
    return events(sorted(items, key=lambda item: item["number"]), window)


def state_now(item: dict, window: tuple[datetime, datetime]) -> str:
    ended = item.get("mergedAt") or item.get("closedAt")
    later = f" since {parse_time(ended).astimezone():%Y-%m-%d %H:%M}" if ended and parse_time(ended) >= window[1] else ""
    return f"now {item['state'].lower()}{later}"


def open_prs(repo: Path) -> list[str]:
    listed = gh(repo, "pr", "list", "--limit", "100", "--json", "number,title,isDraft,headRefName")
    if listed is None:
        return ["- open PRs unknown: `gh` failed"]
    return [f"- PR #{p['number']} open{' (draft)' if p['isDraft'] else ''}: {p['title']} ({p['headRefName']})"
            for p in json.loads(listed)]


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rstrip() + " […]"


def section(title: str, lines: list[str] | None) -> None:
    print(f"\n## {title}")
    print("\n".join(lines) if lines else "none" if lines is not None else "unknown: `gh` failed")


def show_sessions(active: list[dict]) -> None:
    section("Sessions", [f"### {s['start']:%H:%M}-{s['end']:%H:%M} {s['title']} ({s['branch']})\n"
                         + "".join(f"- asked: {clip(p, 250)}\n" for p in s["prompts"])
                         + f"- last answer: {' '.join(s['last_answer'].split()) or '(none)'}\n- id: {s['id'][:8]}" for s in active])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("day", nargs="?", default="today")
    parser.add_argument("--session", nargs="+", metavar="ID")
    args = parser.parse_args()
    asked, today = args.day, day_of(datetime.now().astimezone())
    if asked in ("today", "yesterday"):
        day = today - timedelta(days=asked == "yesterday")
    else:
        try:
            day = date.fromisoformat(asked)
        except ValueError:
            parser.error(f"not a day: {asked}")
    window = day_window(day)

    here = Path.cwd()
    in_git = subprocess.run(["git", "rev-parse"], cwd=here, capture_output=True).returncode == 0
    checkouts = worktrees(here) if in_git else [here]
    active = sessions(checkouts or [here], window)
    if args.session:
        for s in active:
            if s["id"].startswith(tuple(args.session)):
                print(f"# {s['title']} ({s['id'][:8]})\n\n" + "\n\n---\n\n".join(s["replies"]) + "\n")
        return
    if not in_git:
        print(f"# {here.name}: {day:%A %Y-%m-%d}, {window[0]:%H:%M} to {window[1]:%H:%M} the next day")
        print("Not a git repository: only sessions are listed.")
        show_sessions(active)
        return
    repo = checkouts[0] if checkouts else here
    fetched = subprocess.run(["git", "fetch", "--quiet", "--all"], cwd=repo, capture_output=True).returncode == 0
    base = base_ref(repo)

    print(f"# {repo.name}: {day:%A %Y-%m-%d}, {window[0]:%H:%M} to {window[1]:%H:%M} the next day; base {base or 'unknown'}")
    if not base:
        print("Base branch unknown: the list can't tell which commits landed.")
    if not fetched:
        print("`git fetch` failed: remote branches may be out of date.")

    prs = from_github(repo, "pr", "mergedAt headRefName isCrossRepository additions deletions "
                                  "commits(last: 100) { nodes { commit { committedDate authoredDate } } }", window)
    everything = commits(repo, base, window)
    found = without_merged_branches(everything, prs or [])
    groups = ((f"Commits on {base}", True), (f"Commits not on {base}", False)) if base else (("Commits", False),)
    for title, landed in groups:
        section(title, [f"- {c['sha']} {c['subject']} ({c['author']}{'' if landed else ', ' + c['branch']})"
                        + (" [written earlier, rebased or amended today]" if c["written_earlier"] else "")
                        for c in found if c["landed"] == landed])
    if len(found) < len(everything):
        print(f"Left out: {len(everything) - len(found)} branch commits that landed through the merged PRs below.")

    section("Pull requests", prs and [f"- #{p['number']} {', '.join(p['events'])} ({state_now(p, window)}): {p['title']} "
                                      f"({p['headRefName']}, +{p['additions']} -{p['deletions']})" for p in prs])
    issues = from_github(repo, "issue", "stateReason", window)
    section("Issues", issues and [f"- #{i['number']} {', '.join(i['events'])} ({state_now(i, window)}): {i['title']}" for i in issues])

    show_sessions(active)

    open_work = open_prs(repo)
    for path in checkouts:
        changed = len(git(path, "status", "--porcelain").splitlines())
        ahead = int(git(path, "rev-list", "--count", f"{base}..HEAD")) if base else 0
        if changed or ahead:
            branch = git(path, "branch", "--show-current").strip() or "detached"
            unlanded = f"{ahead} commits not on {base}, " if base else ""
            open_work.append(f"- {branch}: {unlanded}{changed} uncommitted files ({path})")
    section("Open work right now", open_work)


if __name__ == "__main__":
    main()
