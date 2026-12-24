"""Audit-only POSIX filesystem reference, with synthetic archive content.

The worker has three explicit interruption barriers. No product modules,
market data, repository state, or credentials are used.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def child(root: Path, phase: str) -> None:
    staging = root / ".private-stage" / "record"
    staging.mkdir(parents=True)
    (staging / "README.md").write_text("synthetic archive\n", encoding="utf-8")
    final = root / "run"
    if phase in ("reserved", "promoted"):
        final.mkdir()
    if phase == "promoted":
        os.rename(staging, final)
    print("ready", flush=True)
    sys.stdin.buffer.read(1)


def observe(phase: str) -> dict:
    with tempfile.TemporaryDirectory(prefix="record-reference-") as directory:
        root = Path(directory)
        with subprocess.Popen(
            [sys.executable, "-I", "-S", str(Path(__file__).resolve()), directory, phase],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        ) as process:
            try:
                assert process.stdout.readline() == b"ready\n"
            finally:
                process.kill()
                exit_code = process.wait(timeout=5)
        final = root / "run"
        state = "absent"
        if final.exists():
            state = "complete" if (final / "README.md").is_file() else "empty"
        retry_would_refuse = final.exists()
        staged = (root / ".private-stage" / "record" / "README.md").is_file()
        return dict(phase=phase, final_state=state, existence_precheck_refuses=retry_would_refuse,
                    synthetic_readme_in_stage=staged, child_exit=exit_code)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        child(Path(sys.argv[1]), sys.argv[2])
    else:
        results = [observe(phase) for phase in ("before", "reserved", "reserved", "promoted")]
        assert [x["final_state"] for x in results] == ["absent", "empty", "empty", "complete"]
        assert [x["existence_precheck_refuses"] for x in results] == [False, True, True, True]
        assert [x["synthetic_readme_in_stage"] for x in results] == [True, True, True, False]
        assert all(x["child_exit"] == -9 for x in results)
        print(json.dumps(results, indent=2))
