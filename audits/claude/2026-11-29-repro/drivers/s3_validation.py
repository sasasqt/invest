"""Build $W/validation.csv from the step-3 job folders, compare the repeat run with checks313 per test,
and compare local job outcomes with GitHub's run for the same SHA.
Usage: python -I s3_validation.py <W> <main sha> <github runs json> <github run id>"""
import csv, json, re, sys, xml.etree.ElementTree as ET
from pathlib import Path
W, SHA, GH_JSON, GH_RUN = Path(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
T = W / "tests"
ENV = {
    "checks313": "uv sync --frozen, Python 3.13 (ci.yml checks matrix 3.13)",
    "checks311": "uv sync --frozen, Python 3.11 (ci.yml checks matrix 3.11), separate UV_PROJECT_ENVIRONMENT",
    "wheels": "uv build --all-packages, wheels installed into a clean 3.11 venv, tests run from outside the source tree (ci.yml wheels)",
    "indep-data-preparation": "clean 3.11 venv, uv pip install ./data-pipeline/data-preparation pytest (ci.yml independent-install)",
    "indep-data-mining-framework": "clean 3.11 venv, uv pip install ./data-pipeline/data-preparation ./data-mining-framework pytest (ci.yml independent-install)",
    "indep-strategy-evaluation": "clean 3.11 venv, uv pip install ./data-pipeline/data-preparation ./strategy-evaluation pytest, mining-not-importable check (ci.yml independent-install)",
    "repeat": "uv sync --frozen, Python 3.13, PYTHONHASHSEED=12345 (live file step 3.5 repeat run)",
}
EXTRA = {"pyfile": "extra check of the live file (package __file__ inside the environment), not a ci.yml step",
         "pip-freeze": "extra record (installed versions), not a ci.yml step",
         "python-version": "extra record, not a ci.yml step",
         "coverage-json": "ci.yml step (coverage json)"}
def junit(path):
    r = ET.parse(path).getroot(); suites = r.findall("testsuite") if r.tag == "testsuites" else [r]
    tests = fails = errs = skipped = xf = 0; t = 0.0; outcomes = {}
    for s in suites:
        a = s.attrib; tests += int(a.get("tests", 0)); fails += int(a.get("failures", 0)); errs += int(a.get("errors", 0)); skipped += int(a.get("skipped", 0)); t += float(a.get("time", 0))
        for c in s.findall("testcase"):
            name = f"{c.get('classname')}::{c.get('name')}"
            if c.find("failure") is not None: o = "failed"
            elif c.find("error") is not None: o = "error"
            elif c.find("skipped") is not None:
                sk = c.find("skipped"); o = "xfailed" if sk.get("type") == "pytest.xfail" else "skipped"
                if o == "xfailed": xf += 1
            else: o = "passed"
            outcomes[name] = o
    return dict(collected=tests, passed=tests - fails - errs - skipped, failed=fails + errs, skipped=skipped - xf, xfailed=xf, time=t), outcomes
def warnings_in(log):
    txt = log.read_text(encoding="utf-8", errors="replace").replace("\r", "\n")
    m = None
    for line in txt.splitlines():
        if re.match(r"^=+ .*(passed|failed|error|skipped).* in [0-9.]+s", line): m = line
    if not m: return "", ""
    w = re.search(r"(\d+) warnings?", m)
    return (int(w.group(1)) if w else 0), m.strip("= ")
rows = []; per_test = {}
for job in ENV:
    J = T / job; steps = J / "steps.tsv"
    if not steps.exists():
        rows.append(dict(command="(job)", job=job, environment=ENV[job], revision=SHA, outcome="not run (no steps.tsv)", evidence=str(J))); continue
    status = (J / "status").read_text().strip() if (J / "status").exists() else "running"
    for i, line in enumerate(steps.read_text(encoding="utf-8").splitlines(), 1):
        name, rc, secs, cmd = line.split("\t", 3)
        log = J / f"step{i}_{name}.log"
        row = dict(command=cmd, job=job, environment=ENV[job] + ("; " + EXTRA[name] if name in EXTRA else ""), revision=SHA,
                   outcome="pass" if rc == "0" else "FAIL", collected="", passed="", failed="", skipped="", xfailed="", warnings="",
                   duration_s=secs, exit_code=rc, evidence=str(log))
        if name == "pytest" and (J / "junit.xml").exists():
            summ, outcomes = junit(J / "junit.xml"); per_test[job] = outcomes
            row.update({k: summ[k] for k in ("collected", "passed", "failed", "skipped", "xfailed")}); row["warnings"], row["summary"] = warnings_in(log)
            row["evidence"] = f"{J / 'junit.xml'}; {log}"
        rows.append(row)
    if status == "running": rows.append(dict(command="(job status)", job=job, environment=ENV[job], revision=SHA, outcome="not run (still running when validation.csv was built)", evidence=str(J)))
rows.append(dict(command="mutmut (mutation testing)", job="all", environment="-", revision=SHA, outcome="not run (off in live file v6: needs the user's yes to install mutmut)", evidence="INSTRUCTIONS.md step 3"))
fields = ["command", "job", "environment", "revision", "outcome", "collected", "passed", "failed", "skipped", "xfailed", "warnings", "duration_s", "exit_code", "evidence", "summary"]
with open(W / "validation.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore"); w.writeheader()
    for r in rows: w.writerow({k: r.get(k, "") for k in fields})
# repeat vs checks313
cmp = {"compared": False}
if "repeat" in per_test and "checks313" in per_test:
    a, b = per_test["checks313"], per_test["repeat"]
    diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
    cmp = dict(compared=True, checks313_tests=len(a), repeat_tests=len(b), only_in_checks313=sorted(set(a) - set(b)), only_in_repeat=sorted(set(b) - set(a)),
               outcome_differences=[dict(test=k, checks313=a.get(k), repeat=b.get(k)) for k in diff], same_outcomes=len(a) - len(diff) if not (set(a) ^ set(b)) else None)
json.dump(cmp, open(T / "repeat_vs_checks313.json", "w", encoding="utf-8"), indent=1)
# GitHub comparison
gh = json.load(open(GH_JSON, encoding="utf-8")); run = next((r for r in gh if str(r.get("id")) == GH_RUN), None)
local = {job: ((T / job / "status").read_text().strip() if (T / job / "status").exists() else "running") for job in ENV if job != "repeat"}
ci_only = {}
for job in local:  # ci.yml parity ignores the extra checks
    steps = (T / job / "steps.tsv").read_text(encoding="utf-8").splitlines() if (T / job / "steps.tsv").exists() else []
    bad = [l.split("\t")[0] for l in steps if l.split("\t")[1] != "0" and l.split("\t")[0] not in ("pyfile", "pip-freeze", "python-version")]
    ci_only[job] = "pass" if steps and not bad else ("FAIL: " + ",".join(bad) if bad else "running")
out = [f"# GitHub vs local for {SHA}", f"GitHub run {GH_RUN}: " + (json.dumps(run) if run else "NOT FOUND in github_ci_runs.json"), "", "| local job | ci.yml steps locally | extra checks | GitHub job |", "|---|---|---|---|"]
ghmap = {"checks313": "checks (3.13)", "checks311": "checks (3.11)", "wheels": "wheels", "indep-data-preparation": "independent-install (data-pipeline/data-preparation)", "indep-data-mining-framework": "independent-install (data-mining-framework)", "indep-strategy-evaluation": "independent-install (strategy-evaluation)"}
for job in local:
    out.append(f"| {job} | {ci_only[job]} | {local[job]} | {ghmap[job]}: {run['conclusion'] if run else '?'} |")
ghc = {"success": "pass", "failure": "FAIL"}.get(run["conclusion"], run["conclusion"]) if run else "?"
out.append(""); out.append("Environment drift (local ci.yml-step outcome != GitHub conclusion): " + (", ".join(j for j in local if ci_only[j] != ghc) or "none"))
(T / "github_vs_local.md").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\n".join(out)); print("repeat comparison:", {k: (v if not isinstance(v, list) else len(v)) for k, v in cmp.items()})
print("rows:", len(rows), "FAIL rows:", [(r["job"], r["command"][:40]) for r in rows if r["outcome"] == "FAIL"])
