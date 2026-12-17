"""Standalone synthetic metadata and byte checks with no product imports."""

import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
from datetime import date
from pathlib import Path


root = Path(__file__).resolve().parent
with tempfile.TemporaryDirectory(dir=root) as work_dir:
    work = Path(work_dir)
    repo = work / "checkout"
    repo.mkdir()
    ledger = repo / "inspection.synthetic.jsonl"
    ledger.write_bytes(b"")
    source = repo / "evaluator.synthetic"
    source.write_bytes(b"placeholder, never executed\n")
    (repo / ".gitignore").write_bytes(b"/artifacts/\n")
    git_executable = shutil.which("git")
    assert git_executable is not None
    env = {
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(work / "empty-global-git"),
        "GIT_TERMINAL_PROMPT": "0",
        "LANG": "C",
    }

    def git(*args, check=True):
        command = [git_executable, "-C", str(repo), "-c", "user.name=Synthetic Review", "-c", "user.email=synthetic@invalid.test", *args]
        return subprocess.run(command, env=env, text=True, capture_output=True, check=check)

    def status():
        return git("status", "--porcelain", "--untracked-files=normal").stdout.strip()

    def revision():
        return git("rev-parse", "HEAD").stdout.strip()

    git("init", "-q", "--template=")
    git("add", ".")
    git("commit", "-qm", "synthetic baseline")
    before = revision()
    assert status() == ""
    for path, code in ((repo / "artifacts", 0), (repo / "fresh", 1), (work / "fresh", 128)):
        assert git("check-ignore", "-q", "--", str(path) + "/", check=False).returncode == code
    print("Git ignore exit codes: ignored=0, inside unignored=1, outside=128")

    requested = ("2034-01-01", "2034-01-10")
    accepted = sorted(date.fromisoformat(value) for value in ("2034-01-03", "2034-01-06"))
    window = {"start": accepted[0].isoformat(), "end": accepted[-1].isoformat()}
    entry = {"kind": "inspection", "window": window}
    assert tuple(window.values()) != requested
    for start, end in [("2034-01-03", "2034-01-06"), ("2034-01-04", "2034-01-05")]:
        assert window["start"] <= start <= end <= window["end"]
    append_line = json.dumps(entry, sort_keys=True).encode() + b"\n"
    with ledger.open("ab") as stream:
        stream.write(append_line)
        stream.flush()
        os.fsync(stream.fileno())
    assert status() == "M inspection.synthetic.jsonl"
    assert revision() == before
    assert not (repo / "artifacts").exists()
    assert git("ls-files", "--error-unmatch", "--", source.name).stdout.strip() == source.name
    git("add", ledger.name)
    assert status() == "M  inspection.synthetic.jsonl"
    git("commit", "-qm", "synthetic inspection")
    assert revision() != before and not status()
    assert ledger.read_bytes() == append_line
    assert git("show", "HEAD:" + ledger.name).stdout.encode() == append_line
    assert len(ledger.read_bytes().splitlines()) == 1
    print("One synthetic tracked append: clean -> unstaged dirty -> staged dirty -> clean after commit")
    print("Post-append HEAD contains the same single line:", hashlib.sha256(append_line).hexdigest())
    print("Exact and contained windows match the cleaned observations, which span less than the request")

line = io.BytesIO()
stream = io.TextIOWrapper(line, encoding="ascii", newline="\r\n")
print("2034-01-03", "2034-01-06", file=stream, flush=True)
assert line.getvalue() == b"2034-01-03 2034-01-06\r\n"
captured = subprocess.run(
    ["bash", "-c", 'range="$(printf \'2034-01-03 2034-01-06\\r\\n\')"; read -r start end <<< "$range"; printf "%s" "$end"'],
    capture_output=True,
    check=True,
).stdout
assert captured == b"2034-01-06\r"
try:
    date.fromisoformat(captured.decode())
except ValueError:
    pass
else:
    raise AssertionError("A CR-suffixed date should be refused")
assert int("12\r") == 12
assert json.loads(append_line.rstrip(b"\n") + b"\r\n") == entry
print("Synthetic CRLF: local Bash keeps the CR, date parse rejects, integer and JSON parse accept")
