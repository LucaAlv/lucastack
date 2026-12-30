#!/usr/bin/env python3
"""Find the branches, worktrees and scratch files of a project that hold no work any more.

    cleanup.py survey [--scratch DIR ...]
    cleanup.py remove [--worktree PATH ...] [--branch NAME ...] [--remote NAME ...]

Run it from any checkout of the project. `survey` runs `git fetch --prune` and otherwise only reads.
`remove` checks each name again, refuses what isn't stale, and writes how to restore it to cleanup-log.txt
in the repository's .git folder. NAME:COMMIT also removes a branch under "look" that you read up to that commit,
and PATH:CODE, as the survey prints it, a worktree whose ignored files you read and nobody changed since.
"""
from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

PR_FIELDS = "number,state,headRefName,headRefOid,baseRefName,title,isCrossRepository,headRepositoryOwner"
# Ignored files that tools write again by themselves. Anything else ignored may be someone's result.
REGENERABLE = {"__pycache__", "node_modules", ".venv", "venv", ".DS_Store", ".pytest_cache", ".mypy_cache",
               ".ruff_cache", ".next", ".turbo", ".gradle", "DerivedData"}
# The user's git may be set to hide untracked files, so ask for them.
STATUS = ("status", "--porcelain", "--ignored", "--untracked-files=normal", "-z")
# What git keeps for a worktree during a rebase or merge. An autostash in there is the only trace of uncommitted edits.
UNFINISHED = ("rebase-merge", "rebase-apply", "MERGE_HEAD")
SCRATCH = [".context", ".scratch", "scratch", "tmp"]  # listed entry by entry


def run(cwd: Path, *args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, input=stdin, capture_output=True, text=True, errors="replace")


def git(cwd: Path, *args: str) -> str:
    done = run(cwd, "git", *args)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.rstrip("\n")


def ok(cwd: Path, *args: str) -> bool:
    return run(cwd, "git", *args).returncode == 0


def count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def human(size: int) -> str:
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024 or unit == "GB":
            return f"{amount:.0f} {unit}" if unit in ("B", "KB") else f"{amount:.1f} {unit}"
        amount /= 1024
    return ""


def files_in(path: Path) -> list[Path]:
    """Every file under `path`, or `path` itself. Links are not followed, caches are skipped."""
    if path.is_symlink() or not path.is_dir():
        return [] if path.name in REGENERABLE else [path]
    found = []
    for folder, subfolders, names in os.walk(path):
        subfolders[:] = [s for s in subfolders if s not in REGENERABLE]
        found += [Path(folder, n) for n in names if n not in REGENERABLE]
    return found


def beside_worktrees(path: Path, worktrees: list[Path]) -> list[Path]:
    """`path`, or what is in it apart from worktrees: the survey judges those."""
    real = path.resolve()
    if real in worktrees:
        return []
    if any(w.is_relative_to(real) for w in worktrees) and path.is_dir():
        return [p for child in sorted(path.iterdir()) for p in beside_worktrees(child, worktrees)]
    return [path]


def describe(label: str, files: list[Path]) -> str:
    stats = [f.lstat() for f in files]
    newest = datetime.fromtimestamp(max(s.st_mtime for s in stats)).date()
    return f"{label}: {human(sum(s.st_size for s in stats))}, {count(len(files), 'file')}, newest {newest}"


def fingerprint(files: list[Path]) -> str:
    """Changes when a file comes, goes or is written. The change time gives that away, as no program can set it back."""
    seen = hashlib.sha256()
    for path in sorted(files):
        stat = path.lstat()
        seen.update(f"{path}\0{stat.st_size}\0{stat.st_ctime_ns}\0".encode(errors="surrogateescape"))
    return seen.hexdigest()[:12]


def same_file(a: Path, b: Path) -> bool:
    return a.is_file() and b.is_file() and filecmp.cmp(a, b, shallow=False)


def hidden_edits(path: Path) -> list[str]:
    """Edited files that `git status` leaves out, as they are marked skip-worktree or assume-unchanged."""
    marked = {}
    for line in git(path, "ls-files", "-s", "-v", "-z").split("\0"):
        info, _, name = line.partition("\t")
        if name and (info[0] == "S" or info[0].islower()) and os.path.lexists(path / name):
            marked[name] = info.split()[2]
    plain = [n for n in marked if (path / n).is_file() and not (path / n).is_symlink()]
    hashes = run(path, "git", "hash-object", "--stdin-paths", stdin="".join(f"{n}\n" for n in plain)).stdout.split()
    unchanged = {n for n, found in zip(plain, hashes) if found == marked[n]}
    return [n for n in marked if n not in unchanged]


def loose_files(root: Path, path: Path) -> tuple[list[str], list[str], list[Path]]:
    """Uncommitted files, and ignored ones, described and one by one: `git worktree remove` deletes those without a word."""
    changed, ignored, every = [f"hidden from git status: {name}" for name in hidden_edits(path)], [], []
    entries = iter(git(path, *STATUS).split("\0"))
    for entry in entries:
        if not entry:
            continue
        state, name = entry[:2], entry[3:]
        if "R" in state or "C" in state:
            next(entries)  # the old name
        if state != "!!":
            changed.append(f"{state} {name}")
        elif not REGENERABLE & set(Path(name).parts):
            own = [f for f in files_in(path / name) if not same_file(f, root / f.relative_to(path))]
            if own:
                ignored.append(describe(name, own))
                every += own
    return changed, ignored, every


@dataclass
class Item:
    """`stale`: proven to hold no work. `look`: may hold work. `keep`: in use."""
    kind: str  # branch, remote, worktree
    name: str
    tip: str
    verdict: str
    why: str
    details: list[str] = field(default_factory=list)
    branch: str = ""  # what a worktree has checked out
    ignored: str = ""  # fingerprint of a worktree's ignored files, if only they keep it from being stale


@dataclass
class Result:
    name: str
    done: bool
    note: str


@dataclass
class Entry:
    name: str
    size: int
    summary: str
    mentioned_in: list[str]


@dataclass
class Survey:
    root: Path
    remote: str
    base: str
    items: list[Item]
    warnings: list[str]
    users_unknown: str  # why nobody can tell which worktrees a program is running in, if so


class Project:
    def __init__(self, cwd: Path):
        self.warnings: list[str] = []
        self.users_unknown = ""
        self.root = Path(git(cwd, "worktree", "list", "--porcelain").split("\n", 1)[0].removeprefix("worktree "))
        self.remote = self.find_remote()
        if self.remote:
            fetched = run(self.root, "git", "fetch", "--quiet", "--prune", self.remote)
            if fetched.returncode:
                self.warnings.append(f"git fetch failed, so {self.remote} may have moved on: {fetched.stderr.strip()}")
        url = re.search(r"([^/:]+)/[^/]+/?$", run(self.root, "git", "config", f"remote.{self.remote}.url").stdout.strip())
        self.owner = url.group(1).lower() if url else None
        self.base_name = self.find_base()
        remote_base = f"refs/remotes/{self.remote}/{self.base_name}"
        self.base = remote_base if ok(self.root, "rev-parse", "-q", "--verify", remote_base) else f"refs/heads/{self.base_name}"
        # Commits on the local base are safe too: that branch is never deleted.
        self.bases = [r for r in {self.base, f"refs/heads/{self.base_name}"} if ok(self.root, "rev-parse", "-q", "--verify", r)]
        self.prs = self.pull_requests() if self.remote else []
        self.merged_heads = self.present_merged_heads()

    def find_remote(self) -> str:
        """The remote that holds the project: origin, or else the only one. Empty in a project without remotes.

        Guessing between several would judge every branch against the wrong base without a sign of it.
        """
        names = git(self.root, "remote").split()
        for name in ("origin", run(self.root, "git", "config", "checkout.defaultRemote").stdout.strip()):
            if name in names:
                return name
        if len(names) > 1:
            raise RuntimeError(f"can't tell which remote holds the project ({', '.join(names)}): "
                               "set it with `git config checkout.defaultRemote <name>`")
        return names[0] if names else ""

    def find_base(self) -> str:
        head = run(self.root, "git", "symbolic-ref", "-q", f"refs/remotes/{self.remote}/HEAD").stdout.strip()
        if head:
            return head.removeprefix(f"refs/remotes/{self.remote}/")
        for name in ("main", "master"):
            for ref in (f"refs/remotes/{self.remote}/{name}", f"refs/heads/{name}"):
                if ok(self.root, "rev-parse", "-q", "--verify", ref):
                    return name
        raise RuntimeError(f"can't tell the base branch: set it with `git remote set-head {self.remote} <branch>`")

    def pull_requests(self) -> list[dict]:
        try:
            listed = run(self.root, "gh", "pr", "list", "--state", "all", "--limit", "1000", "--json", PR_FIELDS)
            failure = listed.stderr.strip() if listed.returncode else ""
        except FileNotFoundError:
            failure = "gh is not installed"
        if failure:
            self.warnings.append(f"gh could not list pull requests, so squash merges may show as unmerged: {failure}")
            return []
        return json.loads(listed.stdout)

    def present_merged_heads(self) -> dict[str, int]:
        """Head commit -> number, for PRs merged into the base.

        A squash merge leaves no trace of the branch in the base. The PR's head is the only proof of which
        commits landed. GitHub keeps it as refs/pull/N/head when the branch is gone, so fetch it if needed.
        """
        heads = {p["headRefOid"]: p["number"] for p in self.prs
                 if p["state"] == "MERGED" and p["baseRefName"] == self.base_name}
        names = set(git(self.root, "for-each-ref", "refs/heads", "--format=%(refname:lstrip=2)").split("\n"))
        wanted = [p for p in self.prs if p["headRefOid"] in heads and p["headRefName"] in names
                  and not ok(self.root, "cat-file", "-e", p["headRefOid"])]
        for pr in wanted:
            run(self.root, "git", "fetch", "--quiet", self.remote, f"refs/pull/{pr['number']}/head")
        return {oid: number for oid, number in heads.items() if ok(self.root, "cat-file", "-e", oid)}

    def commits(self, tip: str, *without: str) -> list[str]:
        out = git(self.root, "log", "--format=%h %cs %s", tip, "--not", *without)
        return out.split("\n") if out else []

    def adds_nothing(self, tip: str) -> bool:
        """Merging it would leave the base's files as they are."""
        merged = run(self.root, "git", "merge-tree", "--write-tree", self.base, tip)
        return merged.returncode == 0 and merged.stdout.strip() == git(self.root, "rev-parse", f"{self.base}^{{tree}}")

    def prs_from(self, name: str) -> list[dict]:
        """In a clone of a fork, gh lists the upstream's PRs. Those from this fork are the ones its owner opened."""
        return [p for p in self.prs if p["headRefName"] == name and (
            not p["isCrossRepository"] or (p.get("headRepositoryOwner") or {}).get("login", "").lower() == self.owner)]

    def judge(self, tip: str, name: str | None) -> tuple[str, str, list[str]]:
        """Whether the commits up to `tip` are still needed, for a branch called `name` or a detached HEAD."""
        if not tip.strip("0"):
            return "look", "it has no commits yet", []
        own = self.prs_from(name) if name else []
        for pr in own:
            if pr["state"] == "OPEN":
                return "keep", f"#{pr['number']} is open", []
        for pr in self.prs:  # GitHub closes a pull request when its base branch is deleted
            if name and pr["state"] == "OPEN" and pr["baseRefName"] == name:
                return "keep", f"#{pr['number']} is open and based on it", []
        if not self.commits(tip, *self.bases):
            return "stale", f"every commit is in {self.base_name}", []
        left = self.commits(tip, *self.bases, *self.merged_heads)
        if not left:
            numbers = [p["number"] for p in own if p["headRefOid"] in self.merged_heads] or (
                [self.merged_heads[tip]] if tip in self.merged_heads else [])
            return "stale", f"merged in #{numbers[0]}" if numbers else "all commits are in merged PRs", []
        if self.adds_nothing(tip):
            landed = [p for p in own if p["state"] == "MERGED"]
            return "stale", f"its changes are already in {self.base_name}" + (f", landed by #{landed[0]['number']}" if landed else ""), []
        size = f"{count(len(left), 'commit')} not in {self.base_name}"
        for pr in own:
            if pr["state"] == "MERGED":
                return "look", f"#{pr['number']} is merged, but {size}", left
        for pr in own:
            return "look", f"#{pr['number']} was closed without merging, {size}", left
        return "look", f"{size}, no PR", left

    def worktrees(self, cwd: Path) -> list[Item]:
        """Every worktree but the main checkout."""
        users = self.folder_users()
        items = []
        for block in git(self.root, "worktree", "list", "--porcelain").split("\n\n")[1:]:
            entry = dict(line.partition(" ")[::2] for line in block.strip().split("\n"))
            path = Path(entry["worktree"])
            branch = entry.get("branch", "").removeprefix("refs/heads/")
            item = self.worktree(path, entry["HEAD"], branch, "locked" in entry, cwd, users)
            item.branch = branch
            items.append(item)
        return items

    def worktree(self, path: Path, tip: str, branch: str, locked: bool, cwd: Path, users: dict[Path, set[str]]) -> Item:
        name = self.label(path)
        if locked:
            return Item("worktree", name, tip, "keep", "locked")
        if not path.exists():
            if not branch:
                verdict, why, details = self.judge(tip, None)
                if verdict != "stale":
                    return Item("worktree", name, tip, verdict, f"its folder is gone, {why}", details)
            return Item("worktree", name, tip, "stale", "its folder is gone")
        if cwd.resolve().is_relative_to(path.resolve()):
            return Item("worktree", name, tip, "keep", "you are in it")
        if branch == self.base_name:
            return Item("worktree", name, tip, "keep", "it has the base branch")
        programs = {p for folder, names in users.items() if folder.is_relative_to(path.resolve()) for p in names}
        if programs:
            return Item("worktree", name, tip, "keep", f"in use by {', '.join(sorted(programs))}")
        verdict, why, details = self.judge(tip, branch or None)
        why = f"{branch or 'detached HEAD'}: {why}"
        if verdict == "keep":
            return Item("worktree", name, tip, verdict, why, details)
        top = run(path, "git", "rev-parse", "--show-toplevel")
        if top.returncode or not path.samefile(top.stdout.rstrip("\n")):  # git would answer for a repository around it
            files = files_in(path)
            return Item("worktree", name, tip, "look", f"{why}; it lost its .git file, so git can't tell which files are its own",
                        details + ([describe(name, files)] if files else []))
        if any((path / git(path, "rev-parse", "--git-path", f)).exists() for f in UNFINISHED):
            return Item("worktree", name, tip, "keep", f"{why}; it has an unfinished rebase or merge", details)
        changed, ignored, own = loose_files(self.root, path)
        if changed:
            why += f"; {count(len(changed), 'uncommitted file')}"
        if ignored:
            why += "; ignored files that exist only here"
        return Item("worktree", name, tip, "look" if changed or ignored else verdict, why, details + changed + ignored,
                    ignored=fingerprint(own) if verdict == "stale" and own and not changed else "")

    def folder_users(self) -> dict[Path, set[str]]:
        """Folder -> programs running in it."""
        try:
            listed = run(self.root, "lsof", "-a", "-d", "cwd", "-u", str(os.getuid()), "-Fcn")
        except FileNotFoundError:
            self.users_unknown = "lsof is not installed, so worktrees in use by a running program can't be told apart"
            self.warnings.append(self.users_unknown)
            return {}
        users: dict[Path, set[str]] = {}
        program = ""
        for line in listed.stdout.split("\n"):
            if line.startswith("c"):
                program = line[1:]
            elif line.startswith("n"):
                # without a UTF-8 locale, lsof writes the bytes of an ü as \xc3\xbc
                folder = re.sub(r"(?:\\x[0-9a-f]{2})+", lambda m: bytes.fromhex(m.group().replace("\\x", "")).decode(errors="replace"), line[1:])
                users.setdefault(Path(folder), set()).add(program)
        if not users:  # it lists at least this script
            self.users_unknown = f"lsof failed, so worktrees in use by a running program can't be told apart: {listed.stderr.strip()}"
            self.warnings.append(self.users_unknown)
        return users

    def leftover_folders(self, worktrees: list[Item]) -> list[Item]:
        """Folders beside the app's worktrees that git has no registration for."""
        known = [(self.root / i.name).resolve() for i in worktrees]
        home = self.root / ".claude" / "worktrees"
        items = []
        for folder in sorted(home.iterdir()) if home.is_dir() else []:
            for path in beside_worktrees(folder, known) if folder.is_dir() else []:
                files = files_in(path)
                details = [describe(self.label(path), files)] if files else []
                items.append(Item("folder", self.label(path), "", "look", "not a worktree git knows" + ("" if files else ", empty"), details))
        return items

    def label(self, path: Path) -> str:
        return str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path)

    def branches(self, worktrees: list[Item]) -> list[Item]:
        current = run(self.root, "git", "symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
        holders = {w.branch: w for w in worktrees if w.branch}
        items = []
        for line in git(self.root, "for-each-ref", "refs/heads",
                        "--format=%(objectname) %(refname:lstrip=2) %(symref:lstrip=2)").split("\n"):
            tip, name, alias_of = line.split(" ")
            if name == self.base_name:
                unpushed = self.commits(tip, self.base)
                why = "the base branch" + (f", {count(len(unpushed), 'commit')} not pushed" if unpushed else "")
                items.append(Item("branch", name, tip, "keep", why, unpushed))
            elif name == current:
                items.append(Item("branch", name, tip, "keep", "checked out in the main checkout"))
            elif alias_of:  # git would delete the branch it stands for
                items.append(Item("branch", name, tip, "keep", f"an alias of {alias_of}"))
            else:
                verdict, why, details = self.judge(tip, name)
                holder = holders.get(name)
                if verdict == "stale" and holder and holder.verdict != "stale":
                    verdict, why = "keep", f"{why}, but checked out in {holder.name}"
                items.append(Item("branch", name, tip, verdict, why, details))
        return items

    def remote_branches(self, local: list[Item]) -> list[Item]:
        if not self.remote:
            return []
        staying = {i.name for i in local if i.verdict != "stale"}
        items = []
        tracked = f"refs/remotes/{self.remote}/"
        for line in git(self.root, "for-each-ref", tracked, "--format=%(objectname) %(refname)").split("\n"):
            tip, _, ref = line.partition(" ")
            name = ref.removeprefix(tracked)
            if not name or name in ("HEAD", self.base_name):
                continue
            verdict, why, details = self.judge(tip, name)
            if verdict == "stale" and name in staying:
                verdict, why = "keep", f"{why}, but its local branch stays"
            elif verdict == "stale":  # deploy and release branches hold no commits of their own either
                into = [p["number"] for p in self.prs if p["baseRefName"] == name]
                if into:
                    verdict, why = "look", f"{why}, but #{into[0]} went into it, so it may be long-lived"
                elif not any(p["state"] == "MERGED" for p in self.prs_from(name)):
                    verdict, why = "look", f"{why}, but no PR came from it, so it may be long-lived"
            items.append(Item("remote", name, tip, verdict, why, details))
        return items


def survey(cwd: Path) -> Survey:
    project = Project(cwd)
    worktrees = project.worktrees(cwd)
    branches = project.branches(worktrees)
    items = worktrees + project.leftover_folders(worktrees) + branches + project.remote_branches(branches)
    return Survey(project.root, project.remote, project.base_name, items, project.warnings, project.users_unknown)


def remove(cwd: Path, worktrees: list[str] = (), branches: list[str] = (), remotes: list[str] = ()) -> list[Result]:
    """Delete the named things, each only if it is stale at this moment.

    `name:commit` says someone read that branch up to that commit and it is superseded. Such a branch goes too,
    unless it has moved on. `path:fingerprint` says the same of a worktree's ignored files. Worktrees go first, because git won't delete a branch that one of them has checked out.
    """
    results = []
    warned = set()
    for kind, names in (("worktree", worktrees), ("branch", branches), ("remote", remotes)):
        if not names:
            continue
        now = survey(cwd)
        for warning in now.warnings:
            if warning not in warned:
                print(f"WARNING: {warning}", file=sys.stderr)
        warned.update(now.warnings)
        found = {i.name: i for i in now.items if i.kind == kind}
        for name in names:
            read = ""
            if name not in found and ":" in name:
                name, _, read = name.rpartition(":")
            item = found.get(name)
            if item is None:
                results.append(Result(name, False, f"no such {kind}"))
            elif item.verdict == "stale" or (item.verdict == "look" and len(read) >= 7 and (
                    item.ignored if kind == "worktree" else item.tip).startswith(read)):
                if kind == "worktree" and now.users_unknown and (now.root / name).exists():
                    results.append(Result(name, False, now.users_unknown))
                else:
                    results.append(delete(now.root, now.remote, item))
            else:
                results.append(Result(name, False, f"{item.verdict}: {item.why}"))
    return results


def delete(root: Path, remote: str, item: Item) -> Result:
    if item.kind == "worktree":
        # git refuses if there are new untracked files, unless the user's git is set to hide them
        command = ["git", "-c", "status.showUntrackedFiles=normal", "worktree", "remove", str(root / item.name)]
        restore = shlex.join(["git", "worktree", "add", item.name, item.branch or item.tip])
    elif item.kind == "branch":
        # `git branch -D` would delete whatever the branch points at by now. This deletes only the commit that was
        # judged, but doesn't care who uses the branch. A fetch into it does, also during a rebase or bisect.
        ref = f"refs/heads/{item.name}"
        in_use = run(root, "git", "fetch", "--dry-run", "--quiet", ".", f"{ref}:{ref}")
        if in_use.returncode:
            return Result(item.name, False, in_use.stderr.strip())
        command = ["git", "update-ref", "-d", ref, item.tip]
        restore = shlex.join(["git", "branch", item.name, item.tip])
    else:  # the lease makes the remote refuse if someone pushed since the fetch
        command = ["git", "push", "--quiet", f"--force-with-lease={item.name}:{item.tip}", remote, f":refs/heads/{item.name}"]
        restore = shlex.join(["git", "push", remote, f"{item.tip}:refs/heads/{item.name}"])
    log = root / git(root, "rev-parse", "--git-common-dir") / "cleanup-log.txt"
    with open(log, "a", encoding="utf-8") as lines:  # before deleting, so a crash can't lose the commit
        lines.write(f"{date.today()} {item.kind} {item.name} ({item.why}). Restore: {restore}\n")
    if item.kind == "worktree" and (root / item.name).exists():  # as late as possible: git itself won't mind these
        changed, _, own = loose_files(root, root / item.name)
        if changed or git(root / item.name, "rev-parse", "HEAD") != item.tip or (fingerprint(own) if own else "") != item.ignored:
            return Result(item.name, False, "it changed since it was checked")
    done = run(root, *command)
    if item.kind == "branch" and done.returncode == 0:
        run(root, "git", "config", "--remove-section", f"branch.{item.name}")  # its upstream, if it had one
    return Result(item.name, done.returncode == 0, f"restore: {restore}" if done.returncode == 0 else done.stderr.strip())


def scratch(cwd: Path, folders: list[str]) -> list[Entry]:
    """What lies in the main checkout outside git, largest first. Scratch folders are listed one level deep."""
    root, *worktrees = [Path(line.removeprefix("worktree ")) for line in git(cwd, "worktree", "list", "--porcelain").split("\n")
                        if line.startswith("worktree ")]
    worktrees = [w.resolve() for w in worktrees]
    if git(root, "rev-parse", "--is-inside-work-tree") == "false":  # a bare repository has no main checkout
        return []
    paths = []
    for line in git(root, *STATUS).split("\0"):
        name = line[3:].rstrip("/")
        if line[:2] not in ("!!", "??") or REGENERABLE & set(Path(name).parts):
            continue
        if name in SCRATCH + [f.rstrip("/") for f in folders] and (root / name).is_dir():
            paths += sorted((root / name).iterdir())
        elif name == ".claude":
            paths += [p for p in sorted((root / name).iterdir()) if p.name != "worktrees"]
        elif not name.startswith(".claude/worktrees"):
            paths.append(root / name)
    entries = []
    for path in [p for found in paths for p in beside_worktrees(found, worktrees)]:
        files = files_in(path)
        if files:
            name = str(path.relative_to(root))
            entries.append(Entry(name, sum(f.lstat().st_size for f in files), describe(name, files), mentions(root, name)))
    return sorted(entries, key=lambda e: -e.size)


def mentions(root: Path, name: str) -> list[str]:
    """Tracked files that name this path, and not just a longer one that starts the same."""
    pattern = re.sub(r"([^\w/-])", r"\\\1", name) + r"([^[:alnum:]_.-]|\.?$|\.[^[:alnum:]])"
    return run(root, "git", "grep", "-lE", "-e", pattern).stdout.split("\n")[:-1]


def show(found: Survey, entries: list[Entry]) -> None:
    print(f"{found.root}, base branch {found.base}")
    for warning in found.warnings:
        print(f"WARNING: {warning}")
    for verdict, meaning in (("stale", "proven to hold no work"), ("look", "may hold work, read before deciding"),
                             ("keep", "in use, or tied to something that stays")):
        items = [i for i in found.items if i.verdict == verdict]
        print(f"\n{verdict.upper()} ({meaning}): {len(items)}")
        for item in items:
            print(f"  {item.kind} {item.name} [{item.tip[:9]}] {item.why}" if item.tip else f"  {item.kind} {item.name} {item.why}")
            for detail in item.details[:15]:
                print(f"      {detail}")
            if len(item.details) > 15:
                print(f"      ... and {len(item.details) - 15} more")
            if item.ignored:
                print(f"      once you have read these files, remove it as {item.name}:{item.ignored}")
    # what `git stash list` runs, which itself refuses to work in a bare repository
    stashes = run(found.root, "git", "log", "-g", "--first-parent", "--format=%gd: %gs", "refs/stash", "--").stdout.strip()
    if stashes:
        print(f"\nSTASHES\n{stashes}")
    print("\nOUTSIDE GIT, in the main checkout, largest first")
    for entry in entries:
        named = f"  <- named in {', '.join(entry.mentioned_in[:3])}" if entry.mentioned_in else ""
        print(f"  {entry.summary}{named}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    look = commands.add_parser("survey")
    look.add_argument("--scratch", nargs="+", default=[], metavar="DIR", help="more folders to list entry by entry")
    drop = commands.add_parser("remove")
    for kind in ("worktree", "branch", "remote"):
        drop.add_argument(f"--{kind}", nargs="+", default=[], metavar="NAME", help="as the survey prints it")
    args = parser.parse_args()
    cwd = Path.cwd()
    try:
        if args.command == "survey":
            show(survey(cwd), scratch(cwd, args.scratch))
            return 0
        results = remove(cwd, args.worktree, args.branch, args.remote)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2
    for result in results:
        print(f"{'removed' if result.done else 'REFUSED'} {result.name}: {result.note}")
    return 0 if all(r.done for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
