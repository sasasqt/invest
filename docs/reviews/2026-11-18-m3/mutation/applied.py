"""Puts a mutant's edits into a copy of the checkout and takes them out again, for
`run_mutants*.py`. Written on 2027-01-02 for the ChatGPT review of #61 (INV-PR61-005)."""

from __future__ import annotations

import fcntl
import os
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def applied(repo: Path, edits: Iterable[tuple[str, str, str]]) -> Iterator[None]:
    """Each edit is (file, original text, replacement).

    Every edit is checked before a file is written, and every file is put back, also when a
    later write fails. Two runs on one copy take turns, so neither tests the other's mutant.
    """
    folder = os.open(repo, os.O_RDONLY)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX)
        before: dict[Path, bytes] = {}
        after: dict[Path, bytes] = {}
        for name, old, new in edits:
            path = repo / name
            before.setdefault(path, path.read_bytes())
            text = after.get(path, before[path])
            if (count := text.count(old.encode())) != 1:
                raise ValueError(f"{name} holds the original text {count} times, not once")
            after[path] = text.replace(old.encode(), new.encode())
        try:
            for path, text in after.items():
                path.write_bytes(text)
            yield
        finally:
            for path, text in before.items():
                if path.read_bytes() != text:
                    path.write_bytes(text)
    finally:
        os.close(folder)
