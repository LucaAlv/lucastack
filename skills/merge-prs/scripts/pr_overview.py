#!/usr/bin/env python3
"""Show what you need to plan merging a set of PRs: state, CI, base, claimed version, shared files.

    pr_overview.py [PR ...] [--repo OWNER/NAME] [--base main]

Without PR numbers it covers every open PR against the base branch. Run it
from a checkout of the repo; it fetches origin first. Read-only: it calls
`gh pr view/list`, `git fetch` and `git show`, nothing that writes.
"""
from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys

FIELDS = "number,title,state,isDraft,headRefName,headRefOid,baseRefName,mergeable,mergeStateStatus,reviewDecision,statusCheckRollup,files"


def run(*cmd: str, check: bool = True) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if check and result.returncode != 0:
        sys.exit(f"{' '.join(cmd)} failed:\n{result.stderr.strip()}")
    return result.stdout


def gh_json(*args: str, repo: str | None) -> object:
    cmd = ["gh", *args] + (["--repo", repo] if repo else [])
    return json.loads(run(*cmd))


def ci_summary(rollup: list[dict]) -> str:
    if not rollup:
        return "no checks"
    states = [(c.get("conclusion") or c.get("state") or c.get("status") or "?").upper() for c in rollup]
    bad = [s for s in states if s not in ("SUCCESS", "NEUTRAL", "SKIPPED")]
    if not bad:
        return f"green ({len(states)})"
    pending = [s for s in bad if s in ("", "PENDING", "QUEUED", "IN_PROGRESS", "EXPECTED", "?")]
    if len(pending) == len(bad):
        return f"running ({len(pending)}/{len(states)})"
    return "FAILING: " + ", ".join(sorted(set(bad) - set(pending)))


def conflicting_files(a: str, b: str, cwd=None) -> list[str] | None:
    """Files that conflict when `a` and `b` are merged, from `git merge-tree` (git 2.38+).
    Writes only unreferenced objects: no checkout, index or ref changes. None when git can't tell."""
    for ref in (a, b):
        # merge-tree reports an unknown ref with exit 1, the same code as "conflicts"; check first.
        if subprocess.run(["git", "rev-parse", "-q", "--verify", f"{ref}^{{commit}}"],
                          cwd=cwd, capture_output=True).returncode != 0:
            return None
    result = subprocess.run(["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", a, b],
                            cwd=cwd, capture_output=True, text=True)
    if result.returncode not in (0, 1):
        return None
    names = result.stdout.splitlines()[1:]  # first line is the merged tree's id
    return sorted(set(n for n in names if n))


def version_at(ref: str) -> str:
    out = subprocess.run(["git", "show", f"{ref}:VERSION"], capture_output=True, text=True)
    return out.stdout.strip() if out.returncode == 0 else "-"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("prs", nargs="*", type=int)
    parser.add_argument("--repo")
    parser.add_argument("--base", default=None, help="base branch (default: the repo's default branch)")
    args = parser.parse_args()

    run("git", "fetch", "-q", "origin")
    base = args.base or run("gh", "repo", "view", *(["--json", "defaultBranchRef", "-q", ".defaultBranchRef.name"]),
                            *([args.repo] if args.repo else [])).strip()
    numbers = args.prs or [p["number"] for p in gh_json("pr", "list", "--state", "open", "--base", base,
                                                          "--limit", "50", "--json", "number", repo=args.repo)]
    if not numbers:
        print(f"No open PRs against {base}.")
        return
    prs = [gh_json("pr", "view", str(n), "--json", FIELDS, repo=args.repo) for n in numbers]

    print(f"Base: origin/{base} at {run('git', 'rev-parse', '--short', f'origin/{base}').strip()}, "
          f"VERSION {version_at(f'origin/{base}')}\n")
    for pr in prs:
        head = f"origin/{pr['headRefName']}"
        has_head = subprocess.run(["git", "rev-parse", "-q", "--verify", head], capture_output=True).returncode == 0
        if has_head:
            on_tip = subprocess.run(["git", "merge-base", "--is-ancestor", f"origin/{base}", head]).returncode == 0
            merges = run("git", "rev-list", "--merges", "--count", f"origin/{base}..{head}").strip()
            behind = run("git", "rev-list", "--count", f"{head}..origin/{base}").strip()
            where = "on base tip" if on_tip else f"{behind} behind base"
            where += f", {merges} merge commit(s)" if merges != "0" else ", linear"
        else:
            where = "branch not on origin"
        flags = [s for s in (pr["state"] if pr["state"] != "OPEN" else "",
                             "DRAFT" if pr["isDraft"] else "",
                             f"base={pr['baseRefName']}" if pr["baseRefName"] != base else "") if s]
        print(f"#{pr['number']} {pr['title']}")
        print(f"    branch {pr['headRefName']} @ {pr['headRefOid'][:7]} ({where})")
        print(f"    CI {ci_summary(pr['statusCheckRollup'] or [])}; mergeable {pr['mergeable']}, "
              f"{pr['mergeStateStatus']}; review {pr['reviewDecision'] or 'none'}; "
              f"VERSION {version_at(head) if has_head else '-'}"
              + (f"; {' '.join(flags)}" if flags else ""))

    files = {pr["number"]: {f["path"] for f in pr["files"] or []} for pr in prs}
    print("\nShared files:")
    any_shared = False
    for a, b in itertools.combinations(numbers, 2):
        shared = sorted(files[a] & files[b])
        if shared:
            any_shared = True
            print(f"  #{a} & #{b} ({len(shared)}): {', '.join(shared)}")
    if not any_shared:
        print("  none")

    # Pairwise text conflicts, no checkout. Merging PR k onto a base that already holds earlier PRs
    # conflicts roughly where PR k conflicts with the base or with any of those PRs.
    heads = {pr["number"]: f"origin/{pr['headRefName']}" for pr in prs}
    pairs = [(f"base & #{n}", f"origin/{base}", heads[n]) for n in numbers]
    pairs += [(f"#{a} & #{b}", heads[a], heads[b]) for a, b in itertools.combinations(numbers, 2)]
    print("\nConflicts if merged (git merge-tree):")
    for label, a, b in pairs:
        files_ = conflicting_files(a, b)
        if files_ is None:
            print(f"  {label}: unknown (branch missing, or git older than 2.38)")
        elif files_:
            print(f"  {label}: {', '.join(files_)}")
    print("  (pairs not listed merge cleanly)")

    print("\nRecent base commits (merge method):")
    for line in run("git", "log", "-5", "--format=%h %p|%s", f"origin/{base}").splitlines():
        sha_parents, subject = line.split("|", 1)
        kind = "merge commit" if len(sha_parents.split()) > 2 else "single parent"
        print(f"  {sha_parents.split()[0]} [{kind}] {subject}")


if __name__ == "__main__":
    main()
