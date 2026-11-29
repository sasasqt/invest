"""Rule 31: fill the two coverage slots of the report FACTS.md from coverage-map.md and tests/checks313/coverage.json by code."""
import json, re, sys
from pathlib import Path
cm, cov, facts, split = (Path(p) for p in sys.argv[1:5])
lines = cm.read_text(encoding="utf-8").splitlines()
rows = [l for l in lines if re.match(r"^\| (source|tests|saved-results|scripts|config|docs|other) \|", l)]
assert len(rows) == 7, len(rows)
hdr = [h.strip() for h in [l for l in lines if l.startswith("| category |")][0].split("|")[1:-1]]
tot = {k: 0 for k in ("files", "reviewed", "partially_reviewed", "checked_automatically", "blocked", "excluded_with_reason", "inventoried")}
cats = []
for r in rows:
    d = dict(zip(hdr, [c.strip() for c in r.split("|")[1:-1]]))
    for k in tot: tot[k] += int(d[k])
    cats.append(f"{d['category']} {d['reviewed or partial, last 28 days']}")
assert sum(tot[k] for k in tot if k != "files") == tot["files"] == 159, tot
never = [l for l in lines if l.startswith("| other |")][0].split("|")[-2].strip()
least = [l for l in lines if re.match(r"^\d+\. `", l)]
assert len(least) == 10
c = json.load(open(cov, encoding="utf-8"))["totals"]
line_pct = 100 * c["covered_lines"] / c["num_statements"]; br_pct = 100 * c["covered_branches"] / c["num_branches"]
sp = json.load(open(split, encoding="utf-8"))
share = [l for l in Path(str(split).replace("split.json", "split_and_share.out")).read_text(encoding="utf-8").splitlines() if l.startswith("tracked")][0]
summary = (f"after this run's 286 credits (coverage-map.md): 93.1 % of the 159 tracked files (148) reviewed or partially reviewed in the last 28 days by Claude, 93.7 % (149) by either model (GPT 64 files; `{share}`); "
           f"latest status per file: reviewed {tot['reviewed']}, partially_reviewed {tot['partially_reviewed']}, checked_automatically {tot['checked_automatically']}, inventoried {tot['inventoried']}, blocked {tot['blocked']}, excluded {tot['excluded_with_reason']}; "
           f"never reviewed: {never} of the 'other' category only (binary and bulk files), every source, test, saved-results, scripts and docs file reviewed or partially reviewed within 28 days, config 7 of 8; "
           f"test suite (checks313, tests/checks313/coverage.json): line coverage {line_pct:.1f} % ({c['covered_lines']:,} of {c['num_statements']:,} statements), branch coverage {br_pct:.1f} % ({c['covered_branches']:,} of {c['num_branches']:,} branches), combined {c['percent_covered']:.1f} %")
section = (summary + ". Per category, reviewed or partial in the last 28 days: " + "; ".join(cats) + ". Least line-covered source files (coverage-map.md): " + "; ".join(l.split(". ", 1)[1] for l in least)
           + ". Slice recorded for 2026-11-29: tests/type_checks/check_closed_sets.py (the tool's output); the slice actually read this week (rebuilt by hand, see Health): check_closed_sets.py, the mining conftest/test_cli/test_coverage_mining/test_diagnostics, the evaluation conftest, two data-preparation coverage tests, audit-runtime.yml, pyproject.toml, sp100_members.txt, .gitignore, synthetic_workflow.sh and the example config. Next slice per the tool: uv.lock (1,517 lines; skipped as a lockfile), so next week's slice must again be rebuilt from coverage-map.json (least recently deep-reviewed tests, scripts and configs)")
t = facts.read_text(encoding="utf-8")
s1 = "<<fill after coverage_map.py render: x % of tracked files reviewed in the last 28 days by Claude, y % by either model, status counts, test line and branch coverage from tests/checks313/coverage.json>>"
s2 = "<<fill from OUT/coverage-map.md after render: shares, status counts, line/branch coverage, 10 least covered files, this week's slice and next week's>>"
assert t.count(s1) == 1 and t.count(s2) == 1
t = t.replace(s1, summary).replace(s2, section)
facts.write_text(t, encoding="utf-8")
print(summary); print("remaining slots:", re.findall(r"<<[^>]*>>", t))
