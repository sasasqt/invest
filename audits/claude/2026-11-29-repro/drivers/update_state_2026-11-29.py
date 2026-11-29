"""Write OUT/state.json for repo-audit-2026-11-29 (last output of step 8).
Usage: python3 -I update_state_2026-11-29.py STATE_JSON SPLIT_JSON R2_OUTCOME_JSON ROUTES_COUNTS_JSON
SPLIT_JSON = W/s8/split.json (split_and_share_2026-11-29.py); R2_OUTCOME_JSON = W/s8/r2_outcome.json (written by the run
from reviewer 2's REPORT.md: {"summary": str, "new_open_places": [{"source","place","status"}], "verifier_b": {...},
"report_commit_note": str}); ROUTES_COUNTS_JSON = W/s8/routes_counts.json (from the updated ledgers)."""
import json, sys
p, split_p, r2_p, routes_p = sys.argv[1:5]
s = json.load(open(p, encoding="utf-8")); split = json.load(open(split_p, encoding="utf-8"))
r2 = json.load(open(r2_p, encoding="utf-8")); routes = json.load(open(routes_p, encoding="utf-8"))
RID, D, SHA = "repo-audit-2026-11-29", "2026-11-29", "c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6"
assert s["last_run"] == "2026-11-22", s["last_run"]
s["last_sha"], s["last_run"], s["last_run_id"] = SHA, D, RID
s["runs"].append({"run_id": RID, "date": D, "main_sha": SHA, "model": "Fable 5.1 xhigh for the whole run (gauge 0.33-0.40); reviewer 2 Fable 5.1 xhigh; report draft Opus 5.5 high", "report": "audits/claude/2026-11-29.md"})
sp = s["split"]
sp["history"].append({"run_id": RID, "exploitation_pct": 60, "exploration_pct": 40,
    "exploitation": {"lines_read": split["exploitation_lines"], "confirmed": split["confirmed"]["exploitation"], "rate_per_1000": split["rate_per_1000"]["exploitation"]},
    "exploration": {"lines_read": split["exploration_lines"], "confirmed": split["confirmed"]["exploration"], "rate_per_1000": split["rate_per_1000"]["exploration"]},
    "note": f"line counts from work/2026-11-29/s8/split_and_share_2026-11-29.py (exploitation = code regions behind the open places, the GPT findings and #59 plus ci.yml and #59's added lines; exploration = the random draw output_collection.py and the test-quality slice, whole files); realized {100*split['exploitation_lines']/(split['exploitation_lines']+split['exploration_lines']):.1f}/{100*split['exploration_lines']/(split['exploitation_lines']+split['exploration_lines']):.1f} by lines; {split['why']}; 4-run rates exploitation {split['four_run_rate_per_1000']['exploitation']} vs exploration {split['four_run_rate_per_1000']['exploration']} per 1,000"})
sp["next_exploitation_pct"], sp["next_exploration_pct"] = split["next_split"]["exploitation_pct"], split["next_split"]["exploration_pct"]
kept, closed = [], []
for op in s["open_places"]:
    pl = op["place"]
    if "impact understated after volume resumes" in pl:
        closed.append({**op, "status": "checked 2026-11-29: the run's 2026-11-29-repro/op_zero_volume_impact_after_resume.py exits 0 twice (ratios 1.15-7.80) but is confounded by the resumption price jump (reviewer 2); reviewer 2's no-jump variant 2026-11-29-repro/op_zero_volume_impact_after_resume_no_jump.py (re-run twice by the run) exits 1: understated 0.32-0.72 for adv_window 1-5, within 10 % at the default (20, 20) windows; no doc line defines the estimates across sessions without trades -> recommendation RA-2026-11-29-4, no finding"})
    elif "volume is NaN" in pl:
        closed.append({**op, "status": "checked 2026-11-29: 2026-11-29-repro/op_nan_volume_fill_session.py exits 1 twice through the Python API (a fill on a NaN-volume session under delay 1); the bundle route refuses NaN volumes; same root cause as RA-2026-11-15-1, note added to RA-2026-11-15-1 and RA-2026-11-15-2 (no new row)"})
    elif "chronological_split with confirm_start and an embargo" in pl:
        closed.append({**op, "status": "checked 2026-11-29: 2026-11-29-repro/op_chronological_split_embargo.py exits 0 twice (600 seeded cases, properties P1-P5 and boundary refusals hold)"})
    elif "PR #64" in pl:
        kept.append({**op, "status": "unchecked (kept 2026-11-29: PR #64 head bac43f1 still open; depends on the RA-2026-11-15-1 fix)"})
    else:
        kept.append({**op, "status": "unchecked (kept 2026-11-29: RA-2026-11-01-2 fix in open PR #73 head 4af78e1, unmerged; check still fails on c6c7191)"})
assert len(kept) == 3 and len(closed) == 3, (len(kept), len(closed))
new = [
 {"source": "run (Fable 5.1 xhigh), repo-audit-2026-11-29", "place": "strategy-evaluation/src/invest_evaluation/engine.py under execution.delay >= 1 with a market whose bar row is missing (no row, not zero or NaN volume) on the fill session: the exit fallback :309-312 vs the fill loop", "status": "unchecked"},
 {"source": "run (Fable 5.1 xhigh), repo-audit-2026-11-29", "place": "invest-eval quantiles on the real snapshot with --delistings naming an instrument delisted inside a zero-volume stretch", "status": "unchecked"},
 {"source": "run (Fable 5.1 xhigh), repo-audit-2026-11-29", "place": "Windows: a bundle whose manifest.json was written with CRLF, read by read_text(encoding='utf-8') (newline normalisation; judged by reading, no Windows host)", "status": "unchecked"},
] + r2["new_open_places"]
s["open_places"] = kept + new
s["open_places_closed"] += closed
s["pending_second_review"] = []
s["gpt_cross_check"] = {"gpt_branch_sha": "d2adb39", "gpt_report_date": "2026-11-22 to 2026-11-28",
    "checked": ["GA-2026-11-28-1", "GA-2026-11-24-1", "GA-2026-11-14-1", "GA-2026-10-31-1", "GA-2026-11-10-1", "GA-2026-11-19-1", "OPEN-RUNNER-GRAPH-FAILSTOP-001"],
    "gpt_verdicts_on_claude": "RA-2026-11-08-1 agree (2026-11-23, bounded scope); RA-2026-11-08-2 and -3 cannot check (2026-11-23); RA-2026-11-22-1 no GPT verdict in five reports since and including 2026-11-22 (cannot check on 11-22, 'remains queued' on 11-24, not mentioned on 11-23, 11-25 and 11-28; the 11-26 run left only a start marker) -> needs-user; RA-2026-11-01-2 agreement retained (2026-11-24); RA-2026-11-15-1..7 no verdict; 0 disagree"}
s["benchmark_fingerprint"] = "53ec6ac9cb4d"
s["benchmark_fingerprint_history"].append({"run_id": RID, "fingerprint": "53ec6ac9cb4d", "note": "machine changed from fc1579baf121 (kernel 6.18.44-fc-v726 -> v880; uv.lock unchanged); not compared (third week); no A/B control because main moved by one typing-only commit (#59); output bytes identical to 2026-11-22 in all 8 cases; scaling b 0.690"})
s["hunt_rows_added"] = []
s["hunt_rows_added_history"][RID] = []
s["hunt_repro_copies"][RID] = []
s["verifier_b"] = r2["verifier_b"]
s["report_written_by"] = "one Opus 5.5 high helper (draft), read back and corrected by the run (Fable 5.1 xhigh)"
s["mirror"] = {"generated": D, "from_run": RID, "files": ["README.md", "findings.md", "recommendations.md", "coverage.md", "gpt.md", "handoffs.md"],
    "copy_on_main": "docs/audits/claude/ on main c6c7191 equals the 2026-11-08 mirror (f73a1d1); open PR #57 carries the 2026-11-15 mirror; stale since 2026-11-08 (Decisions needed)"}
s["handoff_gate"] = {"first_run": "2026-11-22", "handoffs_made": 0, "routes": routes, "note_2026_11_29": "no row met every gate condition (the new finding RA-2026-11-29-1 has no GPT verdict yet); RA-2026-11-22-1 moved waiting-gpt -> needs-user by the waiting limit"}
s["reviewer2"] = {RID: r2["summary"]}
s["usage"][RID] = "seven_day 0.19 at 23:38Z (gauge not visible), 0.21 / Fable gauge 0.33 at 00:00Z, 0.22 / 0.35 at 00:24Z (after step 5); " + r2.get("final_usage", "final reading: see the report header") + "; all reset 2026-12-05T00:00Z; no gauge-log row appended (not in the write list)"
open(p, "w", encoding="utf-8").write(json.dumps(s, indent=1, ensure_ascii=False) + "\n")
print("state written:", s["last_run_id"], "open_places", len(s["open_places"]), "closed total", len(s["open_places_closed"]), "next split", sp["next_exploitation_pct"], sp["next_exploration_pct"])
