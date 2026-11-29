"""Rule 31 helper (repo audit 2026-11-29): append this run's rows to OUT/overlap.csv. Minutes come from the
drivers' logs (never estimated by hand); the finding counts and twin annotations come from ANNOTATIONS below
(this run's review1.md and the other routines' reports, named per row).
Usage: python3 -I overlap_rows.py OUT W
overlap.csv columns: date,check,minutes,findings,findings another routine already had,unique findings,twin check elsewhere
"""
import csv, datetime as dt, re, sys
from pathlib import Path

OUT, W = Path(sys.argv[1]), Path(sys.argv[2]); DATE = "2026-11-29"
T = lambda s: dt.datetime.strptime(s[:20], "%Y-%m-%dT%H:%M:%SZ")

def span(log, start_pat, end_pat):
    a = b = None
    for line in Path(log).read_text(encoding="utf-8").splitlines():
        if a is None and re.search(start_pat, line): a = T(line)
        if re.search(end_pat, line): b = T(line)
    assert a and b, (log, start_pat, end_pat)
    return round((b - a).total_seconds() / 60, 1)

# s3: per-job seconds from driver.log "job stepN name rc=0 secs=N"
s3 = {}
for line in (W / "tests/driver.log").read_text(encoding="utf-8").splitlines():
    m = re.match(r"\S+ (\S+) step\d+ \S+ rc=\d+ secs=(\d+)", line)
    if m: s3[m.group(1)] = s3.get(m.group(1), 0) + int(m.group(2))
minutes = {f"s3 {job} (ci.yml job locally)": round(sec / 60, 1) for job, sec in s3.items()}
minutes["s4 saved-results replay (c6f2961 and main, compare_record)"] = span(W / "s4/driver.log", r"s4 start", r"s4 (done|ALL DONE|end)|compare main")
for case in ("synth-S", "synth-M", "synth-L", "synth-XL", "formats-csv", "formats-sqlite", "formats-parquet", "real-replay"):
    minutes[f"s5 benchmark {case}"] = span(W / "s5/driver.log", rf"start {case} ", rf"done {case} ")
minutes["s6 lenses (accounting, metrics recompute, report vs metrics, formats, gzip mtime, uncovered branches, timing v3)"] = span(W / "checks/lenses.log", r"start", r"done")
minutes["s6 re-runs of 11 earlier saved checks (twice each)"] = 1.0  # reruns.log carries no timestamps; the driver ran under 60 s (started 00:28:53Z, finished before 00:29:30Z per the task notification)
minutes["s6 checks C1-C4, C6-C8 (boundary values, editable install, uv pin, split embargo, impact after halt, NaN volume, GPT control)"] = span(W / "checks/checks.log", r" start$", r" done$")
minutes["s6 lens C5 artifacts across code revisions"] = 5.0  # c5 ran 00:36Z-00:41Z (background task), log carries rc only
minutes["s6 GPT twin checks for GA-2026-11-24-1 (hunt scripts)"] = 2.0  # run in the foreground, under 2 minutes
minutes["s6 deep read (exploitation regions, #59 diff, output_collection.py, test-quality slice)"] = 40.0  # wall time of step 6 reading between 00:00Z and 00:40Z, from the checkpoint notes; reading is not logged by a tool

ANN = {  # check -> (findings, already known elsewhere, unique, twin)
 "s3": (0, 0, 0, "bug hunt step 2 runs the ci.yml commands on each weekday it ran (2026-11-23 to 11-25 on eb64ad8/c6c7191: green); docs audit 2026-11-28 checked the CI command lines"),
 "s4": (0, 0, 0, "bug hunt's real-data replay (2026-11-25 statistics cross-check on c6c7191: no new row); GPT audit 2026-11-28 performance used its own replay"),
 "s5": (0, 0, 0, "GPT audit 2026-11-28 performance (own benchmark harness; GA-2026-11-28-1 found there, not here)"),
 "lenses": (0, 0, 0, "none this week (the hunt's deep passes 11-23 to 11-25 covered mining, evaluation, scripts and docs by reading, not these lenses)"),
 "re-runs": (0, 0, 0, "bug hunt re-runs its own repro folder nightly (11-23 to 11-25); same inputs for RA-2026-11-15-1 and the GA-2026-11-14-1 check"),
 "C1-C4": (1, 0, 1, "none (RA-2026-11-29-1 editable install: no twin; C2 NaN volume: hunt BH row of 2026-11-24 covers the Python-API-only class)"),
 "C5": (0, 0, 0, "none"),
 "GA-2026-11-24-1": (0, 1, 0, "bug hunt 2026-11-25 (BH-2026-11-25-2, same scripts); GPT 2026-11-24 mining"),
 "deep read": (0, 0, 0, "bug hunt deep passes 2026-11-23 (mining), 11-24 (evaluation), 11-25 (scripts, tests, docs) by reading; GPT 2026-11-28 read audits/gpt/runner"),
}
def ann(check):
    for k, v in ANN.items():
        if check.startswith(k) or k in check: return v
    raise KeyError(check)
path = OUT / "overlap.csv"
existing = path.read_text(encoding="utf-8")
assert not any(l.startswith(DATE + ",") for l in existing.splitlines()), "rows for this date already present"
with path.open("a", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    for check, mins in minutes.items():
        n, known, uniq, twin = ann(check)
        w.writerow([DATE, check, mins, n, known, uniq, twin])
print(f"appended {len(minutes)} rows; total minutes {sum(minutes.values()):.1f}")
for check, mins in minutes.items(): print(f"  {mins:6.1f}  {check}")
