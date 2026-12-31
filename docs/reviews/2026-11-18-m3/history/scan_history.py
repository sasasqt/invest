"""Looks through every file version and commit message up to `eb64ad8` for credentials,
private addresses and data files.

Usage: python scan_history.py <full clone of the repository>   (not a shallow one)

Written on 2026-12-31 for the ChatGPT review of #61 (INV-PR61-DOC-07): the review of
2026-11-18 took `d750df0` for the first commit because its clone was shallow, so nobody had
looked at the 19 commits before it. Patterns find known credential formats and quoted
assignments, not every secret. Exit code 1 when a pattern matches: read each match.
"""

from __future__ import annotations

import re
import subprocess
import sys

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
DATA_SUFFIXES = (".csv", ".parquet", ".sqlite", ".gz", ".tgz", ".zip", ".png", ".jsonl")


def read_blobs(repo: str, names: list[str]) -> dict[str, bytes]:
    """The content of every name that is a file version, read in one `git cat-file` run."""
    out = subprocess.run(
        ["git", "-C", repo, "cat-file", "--batch"],
        input="\n".join(names).encode(),
        capture_output=True,
        check=True,
    ).stdout
    found, at = {}, 0
    for name in names:
        end = out.index(b"\n", at)
        _, kind, size = out[at:end].split()
        at = end + 1 + int(size) + 1
        if kind == b"blob":
            found[name] = out[end + 1 : at - 1]
    return found


def main() -> int:
    def git(*args: str) -> bytes:
        return subprocess.run(
            ["git", "-C", sys.argv[1], *args], capture_output=True, check=True
        ).stdout

    if git("rev-parse", "--is-shallow-repository").strip() == b"true":
        print("this clone is shallow: run `git fetch --unshallow` first")
        return 2
    commits = git("rev-list", HEAD).decode().split()
    before = git("rev-list", f"{FIRST_REVIEWED}^").decode().split()
    print(f"{len(commits)} commits up to {HEAD}, {len(before)} of them before {FIRST_REVIEWED}")
    # Every blob reachable from HEAD, so a merge's own content counts too.
    listed = [
        line.partition(" ") for line in git("rev-list", "--objects", HEAD).decode().splitlines()
    ]
    paths = {name: path for name, _, path in listed if path}
    contents = read_blobs(sys.argv[1], list(paths))
    blobs = {name: paths[name] for name in contents}
    early = {
        line.split(" ")[0] for line in git("rev-list", "--objects", before[0]).decode().splitlines()
    }
    print(f"{len(blobs)} file versions, {len(early & set(blobs))} of them in the earlier commits")
    texts = [(path, contents[name]) for name, path in blobs.items()]
    texts += [(f"message of {c[:7]}", git("show", "-s", "--format=%B", c)) for c in commits]
    hits = 0
    for where, data in texts:
        for kind, pattern in PATTERNS.items():
            for match in re.finditer(pattern, data):
                hits += 1
                line_no = data.count(b"\n", 0, match.start()) + 1
                print(f"MATCH {kind}: {where} line {line_no}")
    print(f"{hits} matches")
    print("data-like files (suffix):")
    for name, path in sorted(blobs.items(), key=lambda item: item[1]):
        if path.endswith(DATA_SUFFIXES):
            print(f"  {'earlier' if name in early else 'reviewed'} commits: {path}")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
