"""Audit-only Git status and byte controls for a synthetic RECORD handoff."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


GIT = shutil.which("git")
assert GIT is not None
window = {"start": "2024-02-01", "end": "2024-02-28"}
row = {
    "ledger_version": 1,
    "kind": "inspection",
    "recorded_at": "2024-03-01T00:00:00+00:00",
    "dataset_id": "synthetic-fixed-window",
    "window": window,
    "note": "synthetic preinspection row"
}
append_bytes = (json.dumps(row, sort_keys=True) + "\n").encode()


def exercise(tmp):
    repo = tmp / "metadata-only"
    repo.mkdir()
    hooks = tmp / "hooks"
    hooks.mkdir()
    env = {
        "PATH": os.defpath,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_DATE": "2024-03-01T00:00:00+00:00",
        "GIT_COMMITTER_DATE": "2024-03-01T00:00:00+00:00",
    }

    def git(*args):
        return subprocess.run(
            [GIT, "-C", str(repo), "-c", f"core.hooksPath={hooks}", "-c", "core.autocrlf=false",
             "-c", "commit.gpgsign=false", "-c", "user.name=Audit Fixture",
             "-c", "user.email=audit@invalid.example", *args],
            env=env, capture_output=True, check=True, text=True, timeout=5
        ).stdout

    git("init", "--quiet", "--initial-branch=synthetic")
    (repo / ".gitignore").write_bytes(b"/ignored/\n")
    (repo / "code-identity.txt").write_bytes(b"synthetic stand-in, no product code\n")
    ledger = repo / "temporary-ledger.jsonl"
    original = b""
    ledger.write_bytes(original)
    git("add", "--", ".gitignore", "code-identity.txt", ledger.name)
    git("commit", "--quiet", "-m", "synthetic baseline")
    code_before = git("rev-parse", "HEAD:code-identity.txt").strip()

    def status():
        return git("status", "--porcelain", "--untracked-files=normal").splitlines()

    phases = {"before": status()}
    assert phases["before"] == []
    with ledger.open("ab") as stream:
        stream.write(append_bytes)
    phases["before_committing_ledger"] = status()
    assert phases["before_committing_ledger"] == [" M temporary-ledger.jsonl"]
    assert ledger.read_bytes() == original + append_bytes
    git("add", "--", ledger.name)
    git("commit", "--quiet", "-m", "synthetic ledger only")
    assert git("diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines() == [ledger.name]
    phases["after_committing_ledger"] = status()
    assert phases["after_committing_ledger"] == []
    assert git("rev-parse", "HEAD:code-identity.txt").strip() == code_before
    actual, = [json.loads(line) for line in ledger.read_bytes().splitlines()]
    assert actual == row
    committed_bytes = ledger.read_bytes()

    (repo / "ignored").mkdir()
    (repo / "ignored" / ledger.name).write_bytes(append_bytes)
    (tmp / "external-ledger.jsonl").write_bytes(append_bytes)
    phases["after_ignored_and_external_controls"] = status()
    assert phases["after_ignored_and_external_controls"] == []
    (repo / "untracked-note.txt").write_bytes(b"synthetic\n")
    phases["after_untracked_control"] = status()
    assert phases["after_untracked_control"] == ["?? untracked-note.txt"]
    assert ledger.read_bytes() == committed_bytes

    lf = tmp / "lf.jsonl"
    crlf = tmp / "crlf.jsonl"
    lf.write_bytes(append_bytes)
    crlf.write_bytes(append_bytes.replace(b"\n", b"\r\n"))
    assert lf.read_text() == crlf.read_text()
    assert lf.read_bytes() != crlf.read_bytes()
    return {
        "scope": "standalone Git-status and byte reference; no repo code, native Windows or artifact replay",
        "porcelain_controls": phases,
        "synthetic_row": actual,
        "row_sha256": hashlib.sha256(committed_bytes).hexdigest(),
        "same_text_after_newline_translation": True,
        "same_bytes": False,
    }


with tempfile.TemporaryDirectory(prefix="record-identity-control-") as directory:
    print(json.dumps(exercise(Path(directory)), indent=2))
