"""Looks through every file version and commit message up to `eb64ad8` for credentials and
private addresses, and lists every path in that history whose name is not code, documentation
or configuration, so that a reader can judge which of them hold data.

Usage: python scan_history.py <full clone of the repository> [<last commit> <first reviewed>]
(not a shallow clone; the two commits default to those of the review)

Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-07): the review of
2026-11-18 took `d750df0` for the first commit because its clone was shallow, so nobody had
looked at the 19 commits before it. Changed on 2027-01-01 (INV-PR61-DOC-09): it reads the tree
of every commit, so content that two paths share is listed under both, and the listing leaves
out only the suffixes in `NOT_LISTED` instead of showing only some data suffixes.

What it cannot show: patterns find known credential formats and quoted assignments, not every
secret; data inside a file whose suffix is in `NOT_LISTED`; commits not reachable from
<last commit>. Exit code 1 when a pattern matches: read each match.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import defaultdict
from pathlib import PurePosixPath

HEAD, FIRST_REVIEWED = "eb64ad8", "d750df0"
PATTERNS = {
    "private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY",
    "AWS key": rb"\bAKIA[0-9A-Z]{16}\b",
    "GitHub token": rb"\bgh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}",
    "API key (sk-)": rb"\bsk-[A-Za-z0-9_-]{20,}",
    "Slack token": rb"\bxox[abprs]-[A-Za-z0-9-]{10,}",
    "Google key": rb"\bAIza[0-9A-Za-z_-]{35}",
    "JWT": rb"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.",
    "quoted secret": rb"(?i)\b(?:api[_-]?key|secret|token|passw(?:or)?d)\b\s*[:=]\s*"
    rb"['\"][^'\"\s]{8,}",
    "address with a login": rb"https?://[^/\s:@'\"]+:[^/\s@'\"]+@",
    "private address": rb"(?i)https?://(?:localhost|127\.|10\.\d|192\.168\."
    rb"|[a-z0-9.-]+\.(?:internal|corp|local)\b)",
}
NOT_LISTED = (".py", ".sh", ".md", ".yml", ".yaml", ".toml")


def read_blobs(repo: str, names: list[str]) -> dict[str, bytes]:
    """The content of every file version in `names`, read in one `git cat-file` run."""
    out = subprocess.run(
        ["git", "-C", repo, "cat-file", "--batch"],
        input="\n".join(names).encode(),
        capture_output=True,
        check=True,
    ).stdout
    found, at = {}, 0
    for name in names:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        found[name] = out[end + 1 : end + 1 + size]
        at = end + 1 + size + 1
    return found


def main() -> int:
    repo = sys.argv[1]
    head, first_reviewed = sys.argv[2:4] if len(sys.argv) > 2 else (HEAD, FIRST_REVIEWED)

    def git(*args: str) -> bytes:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        print("this clone is shallow: run `git fetch --unshallow` first")
        return 2
    commits = git("rev-list", head).decode().split()
    early = set(git("rev-list", f"{first_reviewed}^").decode().split())
    print(f"{len(commits)} commits up to {head}, {len(early)} of them before {first_reviewed}")
    # Every path of every commit's tree: blob name -> paths, and which paths are in early commits.
    paths: defaultdict[str, set[str]] = defaultdict(set)
    early_blobs: set[str] = set()
    early_paths: set[str] = set()
    for commit in commits:
        for entry in git("ls-tree", "-r", "-z", commit).decode().split("\0")[:-1]:
            listed, path = entry.split("\t", 1)
            _, kind, blob = listed.split()
            if kind != "blob":
                continue
            paths[blob].add(path)
            if commit in early:
                early_blobs.add(blob)
                early_paths.add(path)
    print(f"{len(paths)} file versions, {len(early_blobs)} of them in the earlier commits")
    shared = sum(len(names) > 1 for names in paths.values())
    print(f"{shared} file versions are stored under more than one path")
    contents = read_blobs(repo, list(paths))
    texts = [(" = ".join(sorted(paths[blob])), data) for blob, data in contents.items()]
    texts += [(f"message of {c[:7]}", git("show", "-s", "--format=%B", c)) for c in commits]
    hits = 0
    for where, data in texts:
        for kind, pattern in PATTERNS.items():
            for match in re.finditer(pattern, data):
                hits += 1
                line_no = data.count(b"\n", 0, match.start()) + 1
                print(f"MATCH {kind}: {where} line {line_no}")
    print(f"{hits} matches")
    every = {path for names in paths.values() for path in names}
    print(f"paths whose suffix is none of {' '.join(NOT_LISTED)}:")
    for path in sorted(every):
        if PurePosixPath(path).suffix not in NOT_LISTED:
            print(f"  {'earlier' if path in early_paths else 'reviewed'} commits: {path}")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
