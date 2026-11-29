"""Rule 31 helper for the 2026-11-29 report: (1) lines read per side of the explore/exploit split and the
4-run rates; (2) the 28-day reviewed-or-partial share by Claude and by either model.
Usage: python3 -I split_and_share_2026-11-29.py MAIN_WORKTREE STATE_JSON COVERAGE_MAP_JSON GPT_COVERAGE_CSV LS_FILES W CONF_EXPLOIT CONF_EXPLORE
Definitions (stated in the report):
  exploration = whole files read in full this run (credit list deep-read.reviewed minus ci.yml, which the exploitation
  side read) + the test-quality slice files read in full (test-quality.reviewed);
  exploitation = the code regions behind the open places, the GPT findings and #59 (REGIONS below, from s6/reading_notes.md)
  + the lines #59 added (git diff --numstat eb64ad8 c6c7191) + ci.yml in full + the quoted doc lines (counted as 1 each)."""
import csv, datetime as dt, json, subprocess, sys
from pathlib import Path
main, state_p, cmap_p, gcsv_p, ls_p, W, conf_exploit, conf_explore = sys.argv[1:9]
W = Path(W); DATE = "2026-11-29"; LAST = "eb64ad8"; HEAD = "c6c7191"
conf_exploit, conf_explore = int(conf_exploit), int(conf_explore)
def lines(p): return int(subprocess.run(["git", "-C", main, "show", f"{HEAD}:{p}"], capture_output=True, check=True).stdout.count(b"\n"))
def added(p):
    out = subprocess.run(["git", "-C", main, "diff", "--numstat", LAST, HEAD, "--", p], capture_output=True, text=True, check=True).stdout.split()
    return int(out[0]) if out and out[0].isdigit() else 0
REGIONS = {  # file: list of (first, last) line ranges read (s6/reading_notes.md)
 "strategy-evaluation/src/invest_evaluation/engine.py": [(236, 330), (385, 502), (590, 615)],
 "data-mining-framework/src/invest_mining/search.py": [(88, 125), (355, 375)],
 "data-pipeline/data-preparation/src/invest_data/bundle.py": [(75, 135), (700, 775)],
 "data-pipeline/data-preparation/src/invest_data/schemas.py": [(232, 252), (295, 350)],
 "data-mining-framework/src/invest_mining/ledger.py": [(115, 180)],
 "data-mining-framework/src/invest_mining/cli.py": [(700, 790)],
 "strategy-evaluation/src/invest_evaluation/cli.py": [(110, 150), (195, 216)],
 "strategy-evaluation/src/invest_evaluation/validation.py": [(26, 57)],
 "strategy-evaluation/src/invest_evaluation/config.py": [(203, 233)],
 "strategy-evaluation/src/invest_evaluation/reporting.py": [(208, 250)],
 "audits/gpt/runner/runner_workload.py": [(60, 140), (440, 450)],
 "docs/DATA_CONTRACT.md": [(7, 12), (40, 60), (83, 85)],
 "CI_CD_GUIDELINES.md": [(13, 13), (46, 46), (57, 57)],
 "README.md": [(164, 164), (180, 180)],
 "scripts/historical_workflow.sh": [(100, 125), (180, 230)],
}
region_lines = {p: sum(b - a + 1 for a, b in r) for p, r in REGIONS.items()}
changed = subprocess.run(["git", "-C", main, "diff", "--name-only", LAST, HEAD], capture_output=True, text=True, check=True).stdout.split()
diff_added = {p: added(p) for p in changed}
credit = W / "s8/credit"
rd = lambda f: [l.strip() for l in (credit / f).read_text(encoding="utf-8").splitlines() if l.strip()]
explore_files = [p for p in rd("deep-read.reviewed.txt") if p != ".github/workflows/ci.yml"] + [p for p in rd("test-quality.reviewed.txt")]
explore = {p: lines(p) for p in dict.fromkeys(explore_files)}
exploit = dict(region_lines); exploit[".github/workflows/ci.yml"] = lines(".github/workflows/ci.yml")
for p, n in diff_added.items():
    exploit[p + " (#59 added lines)"] = n
ex_lines = sum(explore.values()); ep_lines = sum(exploit.values())
print(f"exploration lines {ex_lines}: " + ", ".join(f"{p} {n}" for p, n in explore.items()))
print(f"exploitation lines {ep_lines}: regions " + ", ".join(f"{p.split('/')[-1]} {n}" for p, n in region_lines.items()) + f"; ci.yml {exploit['.github/workflows/ci.yml']}; #59 added {sum(diff_added.values())} over {len(diff_added)} files")
tot = ex_lines + ep_lines
print(f"realized split by lines: exploitation {100*ep_lines/tot:.1f} %, exploration {100*ex_lines/tot:.1f} % (planned 60/40)")
st = json.load(open(state_p, encoding="utf-8"))
hist = st["split"]["history"][-3:] + [{"run_id": f"repo-audit-{DATE}", "exploitation": {"lines_read": ep_lines, "confirmed": conf_exploit}, "exploration": {"lines_read": ex_lines, "confirmed": conf_explore}}]
rates = {}
for side in ("exploitation", "exploration"):
    L = sum(h[side]["lines_read"] for h in hist); C = sum(h[side]["confirmed"] for h in hist); rates[side] = 1000 * C / L
    print(f"4-run {side}: {C} confirmed / {L} lines = {rates[side]:.2f} per 1,000")
er = 1000 * conf_exploit / ep_lines; xr = 1000 * conf_explore / ex_lines
cur_e, cur_x = st["split"]["next_exploitation_pct"], st["split"]["next_exploration_pct"]
if er > xr: nxt = (min(cur_e + 10, 80), max(cur_x - 10, 20)); why = "exploitation found more per 1,000 lines this run -> +10 toward exploitation"
elif xr > er: nxt = (max(cur_e - 10, 20), min(cur_x + 10, 80)); why = "exploration found more per 1,000 lines this run -> +10 toward exploration"
else: nxt = (cur_e, cur_x); why = "equal rates this run -> split unchanged"
print(f"this run: exploitation {er:.2f}, exploration {xr:.2f} per 1,000 -> {why}: next {nxt[0]}/{nxt[1]} (from {cur_e}/{cur_x})")
json.dump({"exploitation_lines": ep_lines, "exploration_lines": ex_lines, "confirmed": {"exploitation": conf_exploit, "exploration": conf_explore},
           "rate_per_1000": {"exploitation": round(er, 3), "exploration": round(xr, 3)}, "four_run_rate_per_1000": {k: round(v, 3) for k, v in rates.items()},
           "next_split": {"exploitation_pct": nxt[0], "exploration_pct": nxt[1]}, "why": why, "explore_files": explore, "exploit_lines": exploit},
          open(W / "s8/split.json", "w", encoding="utf-8"), indent=1)
# share
tracked = [l.strip() for l in open(ls_p) if l.strip()]
run = dt.date.fromisoformat(DATE); cut = run - dt.timedelta(days=28)
REV = {"reviewed", "partially_reviewed"}
cmap = json.load(open(cmap_p, encoding="utf-8"))
claude = {p for p in tracked if any(h["status"] in REV and dt.date.fromisoformat(h["date"]) >= cut for h in cmap["files"].get(p, {}).get("history", []))}
g = {r["path"]: r for r in csv.DictReader(open(gcsv_p, encoding="utf-8"))}
gpt = {p for p in tracked if g.get(p, {}).get("status") in REV | {"verified"} and g[p].get("last_review_date") and dt.date.fromisoformat(g[p]["last_review_date"][:10]) >= cut}
newest = max((r.get("last_review_date") or "") for r in g.values()) if g else ""
print(f"tracked {len(tracked)}; claude 28-day {len(claude)} ({100*len(claude)/len(tracked):.1f} %); gpt 28-day {len(gpt)}; either {len(claude|gpt)} ({100*len(claude|gpt)/len(tracked):.1f} %); gpt file newest review date {newest}")
print("not reviewed by either in 28 days:", sorted(set(tracked) - claude - gpt))
