#!/usr/bin/env python3
"""List what the question hook (auq-adjudicator) decided for the user on one branch.

    decisions.py [worktree] [--base origin/main] [--log ~/.claude/auq-adjudicator/log.jsonl]

Reads the hook's log and prints the decisions made in this worktree since the branch left its
base, those against the asking agent's recommendation first. Writes nothing.
"""
import argparse
import datetime
import json
import re
import subprocess
from pathlib import Path


def git(where: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True).stdout.strip()


def bare(label: str) -> str:
    return re.sub(r"\s*\(recommended\)", "", label or "", flags=re.IGNORECASE).strip()


def home_of(cwd: str, trees: list[Path]) -> Path | None:
    """The innermost worktree that holds `cwd`: linked worktrees often sit inside the main checkout."""
    path = Path(cwd)
    inside = [t for t in trees if t == path or t in path.parents]
    return max(inside, key=lambda t: len(t.parts), default=None)


def decisions(log: Path, tree: Path, trees: list[Path], since: str) -> list[dict]:
    found = []
    for line in log.read_text(encoding="utf-8").splitlines() if log.exists() else []:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if entry.get("outcome") not in ("decided", "partly-decided") or entry.get("ts", "") < since:
            continue
        if home_of(entry.get("cwd") or "", trees) != tree:
            continue
        questions = entry.get("questions") or []
        for v in (entry.get("result") or {}).get("questions", []):
            i = v.get("index")
            if v.get("verdict") == "DECIDE" and i in range(len(questions)) and i not in (entry.get("left_to_user") or []):
                found.append({**v, "ts": entry["ts"], "asked": questions[i]})
    return sorted(found, key=lambda v: (v.get("agrees_with_recommendation") is not False, v["ts"]))


def show(v: dict) -> str:
    options = v["asked"].get("options") or []
    recommended = " + ".join(bare(o) for o in options if bare(o) != o.strip())
    stance = {True: "as recommended", False: f"against the recommendation ({recommended})"}.get(
        v.get("agrees_with_recommendation"), "no recommendation recorded")
    question = " ".join((v["asked"].get("question") or "").split())
    chosen = " + ".join(bare(o) for o in v.get("options") or [v.get("option", "")])
    return "\n".join([
        f"- {question[:300]}",
        f"  Chosen: {chosen}, {stance}. Runner-up: {bare(v.get('runner_up') or '') or 'not recorded'}.",
        f"  Would change it: {v.get('would_change') or 'not recorded'}",
        f"  Reason: {v.get('reasoning', '')}",
    ])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("worktree", nargs="?", default=".", type=Path)
    parser.add_argument("--base", default="origin/main")
    parser.add_argument("--log", default=Path.home() / ".claude/auq-adjudicator/log.jsonl", type=Path)
    args = parser.parse_args()

    tree = Path(git(args.worktree, "rev-parse", "--show-toplevel")).resolve()
    trees = [Path(line[9:]).resolve() for line in git(tree, "worktree", "list", "--porcelain").splitlines()
             if line.startswith("worktree ")]
    # Where the branch started: the parent of its first own commit. Once the base has been merged
    # in, the merge base is the base's tip, which is later than the branch's early decisions.
    own = git(tree, "rev-list", "--first-parent", "--reverse", f"{args.base}..HEAD").splitlines()
    start = f"{own[0]}^" if own else git(tree, "merge-base", "HEAD", args.base) or "HEAD"
    left_base = git(tree, "show", "-s", "--format=%ct", start)
    since = datetime.datetime.fromtimestamp(int(left_base or 0)).strftime("%Y-%m-%dT%H:%M:%S")

    found = decisions(args.log, tree, trees, since)
    if not found:
        print("No decisions were made for the user on this branch.")
        return
    print(f"{len(found)} decision{'s' * (len(found) != 1)} made for the user on this branch:\n")
    print("\n".join(show(v) for v in found))


if __name__ == "__main__":
    main()
