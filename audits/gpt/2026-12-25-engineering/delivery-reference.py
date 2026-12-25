"""Audit-only parsing of pinned lock, sanitized CI excerpts, and test syntax.

Does not import or execute the repository, workflow, tests, or any extracted code.
Run with: python3 -I -S delivery_reference.py source .  (from the audit folder).
"""
import ast
import json
from pathlib import Path
import re
import sys
import tomllib

source, logs = map(Path, sys.argv[1:])
lock = tomllib.loads((source / "uv.lock").read_text(encoding="utf-8"))
packages = {name: sorted({p["version"] for p in lock["package"] if p["name"] == name})
            for name in ("matplotlib", "numpy", "packaging", "pandas", "pyarrow", "pytest")}
jobs = {
    "checks-3.11": 152304529298,
    "checks-3.13": 152304529268,
    "wheels": 152304529229,
    "independent-data": 152304529221,
    "independent-mining": 152304528911,
    "independent-evaluation": 152304529249,
}
observations = {}
for job, job_id in jobs.items():
    text = (logs / f"versions-{job_id}.txt").read_text(encoding="utf-8")
    versions = dict(re.findall(r" \+ ([a-z0-9-]+)==([0-9A-Za-z.]+)", text))
    assert set(versions) >= set(packages) - ({"matplotlib"} if job == "independent-data" else set())
    differences = {name: {"installed": version, "locked": packages[name]}
                   for name, version in sorted(versions.items())
                   if name in packages and version not in packages[name]}
    if job.startswith("checks"):
        assert not differences
    else:
        assert set(differences) == {"packaging", "pandas", "pyarrow", "pytest"}
    observations[job] = {"job_id": job_id, "versions": versions, "lock_membership_differences": differences}
assert observations["checks-3.11"]["versions"]["numpy"] == "2.4.6"
assert observations["checks-3.13"]["versions"]["numpy"] == "2.5.3"

root = ast.parse((source / "tests/test_pipeline.py").read_text(encoding="utf-8"))
test = next(n for n in root.body if isinstance(n, ast.FunctionDef)
            and n.name == "test_historical_workflow_record_run_records_an_uninspected_window_first")
branch = next(n for n in test.body if isinstance(n, ast.If))
assert ast.unparse(branch.test) == "revision and dirty is False"
assert isinstance(branch.orelse[0], ast.If)
on_refusal = branch.orelse[0]
assert ast.unparse(on_refusal.test) == "done.returncode != 0" and not on_refusal.orelse
assert ast.unparse(branch.body[0].test) == "done.returncode == 0"
assert ast.unparse(on_refusal.body[-1].test) == "refusal in done.stderr"
after = [ast.unparse(n.test) for n in test.body if isinstance(n, ast.Assert) and n.lineno > branch.lineno]
assert "(tmp_path / 'record').is_dir() == (done.returncode == 0)" in after
assert "ledger.read_text() == recorded" in after

# Hypothetical complete, ledger-preserving reruns. This is a worksheet for the
# branch assertions. It says nothing about actual child provenance or execution.
cases = [
    dict(case="clean checkout; success", contract="accept", fixture="accept"),
    dict(case="clean checkout; refusal", contract="reject", fixture="reject"),
    dict(case="unknown checkout; specific refusal", contract="accept", fixture="accept"),
    dict(case="unknown checkout remains unknown in child; unexpected successful archive",
         contract="reject", fixture="accept"),
    dict(case="dirty checkout remains dirty in child; unexpected successful archive",
         contract="reject", fixture="accept"),
]
print(json.dumps(dict(dependency_lanes=observations, acceptance_branch=[branch.lineno, on_refusal.lineno],
                      record_presence_assertion_is_exit_correlated=True, worksheet=cases), indent=2))
