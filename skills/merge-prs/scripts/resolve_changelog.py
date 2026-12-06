#!/usr/bin/env python3
"""Resolve a Keep-a-Changelog conflict between a PR's new entry and main's newer entries.

    resolve_changelog.py CHANGELOG.md NEW_VERSION [--pr-side ours|theirs]

The file must hold exactly one conflict hunk, as git leaves it when the PR's
branch and main both added an entry at the top. The PR's own entry (the one
entry its side has and main's side does not) moves to the top under
NEW_VERSION, keeping its date; every entry of main's side stays as main has
it. `--pr-side` says which side of the hunk is the PR: `ours` when you merge
main into the PR branch (the default), `theirs` when you rebase the PR onto
main.

Refuses, leaving the file untouched, when: there is no hunk or more than one;
the PR side adds no entry or more than one (it also edited an older entry);
the two sides differ above the first entry; or NEW_VERSION is not above every
version on main's side. Resolve those by hand.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

HEADER = re.compile(r"^## \[(?P<version>[^\]]+)\](?P<rest>.*)$")


def split_hunks(text: str) -> tuple[str, str]:
    """The whole file as each side has it: (ours, theirs), the text around the hunk included."""
    lines = text.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if line.startswith("<<<<<<< ") or line == "<<<<<<<\n"]
    if not starts:
        raise SystemExit("refused: no conflict hunk in the file")
    if len(starts) > 1:
        raise SystemExit(f"refused: {len(starts)} conflict hunks; this script resolves exactly one")
    start = starts[0]
    ours: list[str] = []
    theirs: list[str] = []
    section = "ours"
    end = None
    for i in range(start + 1, len(lines)):
        line = lines[i]
        if line.startswith("|||||||"):
            section = "base"
        elif line.rstrip("\n") == "=======":
            section = "theirs"
        elif line.startswith(">>>>>>>"):
            end = i
            break
        elif section == "ours":
            ours.append(line)
        elif section == "theirs":
            theirs.append(line)
    if end is None:
        raise SystemExit("refused: conflict hunk has no closing >>>>>>> line")
    before = "".join(lines[:start])
    after = "".join(lines[end + 1:])
    return before + "".join(ours) + after, before + "".join(theirs) + after


def parse(text: str) -> tuple[str, list[str]]:
    """(preamble, entries); each entry is its header line through its last non-blank line."""
    preamble: list[str] = []
    entries: list[list[str]] = []
    for line in text.splitlines(keepends=True):
        if HEADER.match(line.rstrip("\n")):
            entries.append([line])
        elif entries:
            entries[-1].append(line)
        else:
            preamble.append(line)
    return "".join(preamble), ["".join(e).rstrip("\n") for e in entries]


def version_key(version: str) -> tuple:
    parts = version.split(".")
    if not all(p.isdigit() for p in parts):
        raise SystemExit(f"refused: version {version!r} is not dotted numbers")
    return tuple(int(p) for p in parts)


def resolve(text: str, new_version: str, pr_side: str) -> str:
    ours, theirs = split_hunks(text)
    pr_text, main_text = (ours, theirs) if pr_side == "ours" else (theirs, ours)
    pr_preamble, pr_entries = parse(pr_text)
    main_preamble, main_entries = parse(main_text)
    if pr_preamble != main_preamble:
        raise SystemExit("refused: the two sides differ above the first entry; resolve by hand")
    own = [e for e in pr_entries if e not in main_entries]
    if len(own) != 1:
        raise SystemExit(f"refused: the PR side has {len(own)} entries main lacks (expected 1); "
                         "it may have edited an older entry, so resolve by hand")
    main_versions = [HEADER.match(e.splitlines()[0])["version"] for e in main_entries]
    new_key = version_key(new_version)
    top = max(main_versions, key=version_key, default=None)
    if top is not None and new_key <= version_key(top):
        raise SystemExit(f"refused: {new_version} is not above main's newest version {top}")
    first, _, body = own[0].partition("\n")
    renamed = f"## [{new_version}]{HEADER.match(first)['rest']}" + ("\n" + body if body else "")
    # Insert above main's first entry and leave main's text byte for byte as it is.
    return main_preamble + renamed + "\n\n" + main_text[len(main_preamble):]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("path", type=Path)
    parser.add_argument("new_version")
    parser.add_argument("--pr-side", choices=("ours", "theirs"), default="ours")
    args = parser.parse_args()
    text = args.path.read_text(encoding="utf-8")
    try:
        resolved = resolve(text, args.new_version, args.pr_side)
    except SystemExit as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    args.path.write_text(resolved, encoding="utf-8")
    print(f"{args.path}: PR entry is now {args.new_version}; main's entries kept as they are")


if __name__ == "__main__":
    main()
