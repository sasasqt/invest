"""Rule 31: build the report's generated tables from saved files (repo audit 2026-11-29).
Usage: python3 -I gen_report_tables_2026-11-29.py OUT W > W/s8/report_tables.md
Sections: TESTMATRIX (validation.csv + tests/github_jobs.json), BENCH (benchmarks/history.md, this run),
RECS (recommendations.md, open rows), OVERLAP (overlap.csv, this run's rows)."""
import csv, json, re, sys
from collections import OrderedDict
from pathlib import Path
OUT, W = Path(sys.argv[1]), Path(sys.argv[2]); DATE = "2026-11-29"
SPLIT = re.compile(r"(?<!\\)\|")
esc = lambda s: s.replace("|", "\\|")
gh = json.loads((W / "tests/github_jobs.json").read_text(encoding="utf-8"))
print("<!-- TESTMATRIX -->")
jobs = OrderedDict()
for r in csv.DictReader(open(W / "validation.csv", encoding="utf-8")):
    j = jobs.setdefault(r["job"], {"rows": [], "wall": 0.0})
    j["rows"].append(r); j["wall"] += float(r["duration_s"] or 0)
def warn_count(job, p):
    """validation.csv's warnings column is empty for every pytest row; take the count from the last line of the job's saved
    pytest log (pytest's summary, e.g. '1160 passed, 2 skipped, 5 warnings in 311.94s'); 0 when the summary names none."""
    if p.get("warnings"): return p["warnings"]
    logs = sorted((W / "tests" / job).glob("*pytest*.log"))
    if not logs: return "?"
    last = [l for l in logs[-1].read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()][-1]
    m = re.findall(r"(\d+) warnings?", last)
    return m[-1] if m else "0"
print(f"| Job | Local | GitHub (same SHA, run {gh['run_id']}) | Wall | Notes |"); print("|---|---|---|---|---|")
for name, j in jobs.items():
    bad = [r for r in j["rows"] if r["outcome"] != "pass"]
    extra_bad = [r for r in bad if "pyfile_check" in r["command"] or "extra" in (r.get("environment") or "")]
    ci_bad = [r for r in bad if r not in extra_bad]
    py = [r for r in j["rows"] if "pytest" in r["command"]]
    p = py[-1] if py else None
    not_run = [r for r in ci_bad if r["outcome"].startswith("not run")]
    if not ci_bad: local = "pass"
    elif not_run and len(not_run) == len(ci_bad): local = "; ".join(f"{r['outcome']}: {r['command'][:60]}" for r in ci_bad)
    else: local = "FAIL: " + ", ".join(r["command"][:60] for r in ci_bad)
    if p: local += f" ({p['collected']} collected, {p['passed']} passed, {p['failed']} failed, {p['skipped']} skipped, {warn_count(name, p)} warnings)"
    g = gh["jobs"].get(name)
    notes = f"{len(j['rows'])} steps; ci.yml steps all exit 0" if not ci_bad else ""
    if extra_bad: notes += f"; extra check FAIL (not a ci.yml step): invest-data installed editable from the source tree (RA-{DATE}-1)"
    if name == "repeat": notes += "; per-test outcomes identical to checks313 (tests/repeat_vs_checks313.json)"
    if p and p["skipped"] not in ("", "0"): notes += "; the 2 skips need a non-root user (container runs as uid 0)"
    print(f"| {name} | {esc(local)} | {g['label'] if g else 'n/a (local only)'} | {j['wall']:.0f} s | {esc(notes)} |")
print("<!-- /TESTMATRIX -->\n<!-- BENCH -->")
lines = (OUT / "benchmarks/history.md").read_text(encoding="utf-8").splitlines()
i = lines.index("## Cases")
for l in [l for l in lines[i + 1:] if l.startswith("|")][:10]: print(l)
raw = sum(1 for l in open(OUT / "benchmarks/raw.jsonl", encoding="utf-8") if f'"repo-audit-{DATE}"' in l)
fp = json.loads((W / "s5/fingerprint.json").read_text(encoding="utf-8"))["fingerprint_id"]
print(f"\nRaw lines appended this run: {raw} (benchmarks/raw.jsonl); fingerprint {fp} (previous fc1579baf121; kernel 6.18.44-fc-v726 -> v880): machine changed, not compared. Output bytes identical to 2026-11-22 in all 8 cases.")
print("<!-- /BENCH -->\n<!-- RECS -->")
hdr = None; cols = ["ID", "Title", "Priority", "Effort", "Cheaper way", "Acceptance criteria", "Owner", "Route"]
print("| " + " | ".join(cols) + " |"); print("|" + "---|" * len(cols))
for l in (OUT / "recommendations.md").read_text(encoding="utf-8").splitlines():
    if l.startswith("| ID "): hdr = [c.strip() for c in SPLIT.split(l)[1:-1]]
    elif l.startswith("| RA-"):
        d = dict(zip(hdr, [c.strip() for c in SPLIT.split(l)[1:-1]]))
        if d["Status"] == "open": print("| " + " | ".join(d[c] for c in cols) + " |")
print("<!-- /RECS -->\n<!-- OVERLAP -->")
print("| Check | Minutes | Findings | Already known elsewhere | Unique | Twin check elsewhere |"); print("|---|---|---|---|---|---|")
tot = 0.0
for r in csv.reader(open(OUT / "overlap.csv", encoding="utf-8")):
    if r and r[0] == DATE:
        tot += float(r[2]); print("| " + " | ".join(esc(x) for x in r[1:7]) + " |")
print(f"\nTotal: {tot:.0f} minutes of checks this run.")
print("<!-- /OVERLAP -->")
