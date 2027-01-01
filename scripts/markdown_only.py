"""Tell a CI job whether the pull request changes only Markdown files.

Usage: python scripts/markdown_only.py   (.github/workflows/ci.yml, after the checkout)

Prints ``markdown_only=true`` or ``markdown_only=false`` and appends the same line to the
step output file named by ``GITHUB_OUTPUT``. The jobs of ci.yml then leave out their long
test suites on ``true``; every other step runs on every pull request, so each job reports
under its usual name and the required checks on ``main`` never wait for a skipped job.

``true`` needs proof: a pull request into ``main``, a checkout of its merge commit (two
parents, the first is the base; ``fetch-depth: 2``), at least one changed path, and ``.md``
at the end of every changed path, where a renamed file also counts under its old name. In
every other case the answer is ``false`` and all tests run. That includes a pull request into
another branch: GitHub can move it to ``main`` later without a new run, and its green checks
would then also stand for that branch's code. When git fails, the script fails, writes no
answer, and the job fails with it.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path


def _git(repo: Path, *args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=repo, stdout=subprocess.PIPE, check=True).stdout


def markdown_only(repo: Path, event: str, base: str) -> bool:
    """Whether the checkout is a pull request into ``main`` that changes only ``.md`` files."""
    if event != "pull_request" or base != "main":
        return False
    _, *parents = _git(repo, "rev-list", "--parents", "--max-count=1", "HEAD").split()
    if len(parents) != 2:
        return False  # not a merge commit with its parents: the changes are unknown
    # -z: without it git quotes a name with a non-ASCII character, and the quoted name ends
    # in `.md"`. Names are compared as bytes, so none has to be valid text. The submodule
    # option keeps an `ignore` setting in .gitmodules from hiding a changed submodule.
    options = ["-r", "--no-renames", "--ignore-submodules=none", "--name-only", "-z"]
    changed = _git(repo, "diff-tree", *options, "HEAD^1", "HEAD")
    names = changed.split(b"\0")[:-1]
    return bool(names) and all(name.endswith(b".md") for name in names)


def main() -> None:
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    only = markdown_only(Path.cwd(), event, os.environ.get("GITHUB_BASE_REF", ""))
    line = f"markdown_only={'true' if only else 'false'}"
    print(line)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8", newline="\n") as file:
            file.write(line + "\n")


if __name__ == "__main__":
    main()
