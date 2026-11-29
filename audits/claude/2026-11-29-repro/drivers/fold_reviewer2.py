"""Fold reviewer 2's outcome (helpers/reviewer2/REPORT.md, saved verbatim by the run) into the step-8 inputs, by code (rule 31):
updates_findings.json, updates_recommendations.json, mirror_facts.json, update_state_2026-11-29.py; writes r2_outcome.json.
Every replacement asserts that its 'before' text occurs exactly once, so a second run refuses. Usage: python3 -I fold_reviewer2.py W/s8 [FINAL_USAGE]"""
import json, sys
from pathlib import Path
D = Path(sys.argv[1]); FINAL_USAGE = sys.argv[2] if len(sys.argv) > 2 else "reviewer 2's final reading 2026-11-29T00:55:53Z seven_day 0.23, Fable gauge 0.38"
VARIANT = "2026-11-29-repro/op_zero_volume_impact_after_resume_no_jump.py"

def rep(text, old, new):
    assert text.count(old) == 1, (text.count(old), old[:80])
    return text.replace(old, new)

# 1. findings
fp = D / "updates_findings.json"; f = json.loads(fp.read_text(encoding="utf-8"))
f["rows"]["RA-2026-11-15-1"]["evidence_append"] = rep(f["rows"]["RA-2026-11-15-1"]["evidence_append"],
    "The impact charged after a zero-volume stretch is higher, not lower, than in a control market (2026-11-29-repro/op_zero_volume_impact_after_resume.py: ratio 1.15-7.80 in 32 cases), which closes the 2026-11-22 open place.",
    "The 2026-11-22 open place (impact understated after volume resumes) is checked: the run's 2026-11-29-repro/op_zero_volume_impact_after_resume.py gives ratios 1.15-7.80 (overstated), but reviewer 2 showed that design is confounded by the price jump at resumption, which inflates the volatility window; its no-jump variant "
    + VARIANT + " (re-run twice by the run, exit 1, identical) gives 0.32-0.72 for adv_window 1-5 (understated up to 3x) and within 10 % at the default (20, 20) windows. No doc line defines the estimates across sessions without trades, so that is a doc/model note (recommendation RA-2026-11-29-4), not a defect.")
nr = [r for r in f["new_rows"] if r["ID"] == "RA-2026-11-29-1"]; assert len(nr) == 1; nr = nr[0]
nr["Evidence"] = rep(nr["Evidence"], "R2_VERDICT_PLACEHOLDER",
    "keep, low, confidence medium (reproduced locally with uv 0.11.32 and confirmed that `--no-sources` gives a regular install; GitHub ran uv 0.13.9 per the job log, where the editable install is plausible from uv's documented workspace default but was not measured). Outcome: agreed, no verifier B")
assert nr["Also found by"] == "none"
nr["Also found by"] = "none (adjacent: REVIEW-65 in PR #61, the unlocked CI installs)"
fp.write_text(json.dumps(f, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

# 2. recommendations
rp = D / "updates_recommendations.json"; r = json.loads(rp.read_text(encoding="utf-8"))
r["rows"]["RA-2026-11-15-2"]["evidence_append"] = rep(r["rows"]["RA-2026-11-15-2"]["evidence_append"],
    "the impact after a zero-volume stretch is overstated, not understated (2026-11-29-repro/op_zero_volume_impact_after_resume.py), so no impact change is needed.",
    "the impact side is a separate doc/model question (RA-2026-11-29-4): after a zero-volume stretch the impact per unit notional is understated for short ADV windows (0.32-0.72 for adv_window 1-5) and within 10 % at the defaults (" + VARIANT + ", reviewer 2's variant of the run's check).")
r["rows"]["RA-2026-11-15-3"]["evidence_append"] += (" Reviewer 2 (Fable 5.1 xhigh) classified the 27 bare sites: 19 assert nothing about which error was raised (for example test_cli.py:134 and :200, test_quantiles.py:293 and test_yahoo.py:373 would also pass on an argparse usage error), 5 bind the exception and assert on it, 3 assert an effect.")
r3 = [x for x in r["new_rows"] if x["ID"] == "RA-2026-11-29-3"]; assert len(r3) == 1; r3 = r3[0]
r3["Title"] = ("Pin the uv version for CI: one `[tool.uv] required-version = \"0.13.6\"` line in pyproject.toml (every `astral-sh/setup-uv` step reads it, so ci.yml's three unpinned steps and audit-runtime.yml's three pinned ones resolve with the same uv), or `version: 0.13.6` in ci.yml's three setup-uv steps")
r3["Effort"] = "S (one line in pyproject.toml, or three in .github/workflows/ci.yml; 2026-11-29-repro/lens_ci_tool_versions_pinned.py as the check for the workflow variant)"
r3["Evidence"] += ("; GitHub's job log for run 45452913021 on c6c7191 prints 'Could not determine uv version from uv.toml or pyproject.toml. Falling back to latest.' and installed uv 0.13.9 (work/2026-11-29/tests/github_jobs.json; read by reviewer 2), so three uv versions are in play: 0.13.9 in ci.yml, 0.13.6 in audit-runtime.yml, 0.11.32 locally")
r3["Acceptance criteria"] = ("either `python3 -I 2026-11-29-repro/lens_ci_tool_versions_pinned.py .github/workflows/ci.yml .github/workflows/audit-runtime.yml` exits 0 (it exits 1 on c6c7191), or pyproject.toml carries `[tool.uv] required-version = \"0.13.6\"` and the setup-uv step log no longer prints 'Falling back to latest'; CI green on the change")
assert not any(x["ID"] == "RA-2026-11-29-4" for x in r["new_rows"])
r["new_rows"].append({
 "ID": "RA-2026-11-29-4",
 "Title": "Say how sessions without trades enter the cost model's trailing volatility and ADV estimates (one sentence at README.md:164 or config.py:99-102), or treat zero-volume sessions as missing in engine.py:255-258: a flat zero-volume session counts as a zero return and zero volume, so after a halt the square-root impact is understated for short adv_window values (0.32-0.72 for adv_window 1-5) and within 10 % at the default (20, 20) windows; coordinate with RA-2026-11-15-2 / REVIEW-27",
 "Priority": "P3",
 "Effort": "S for the doc sentence (M if the model changes: engine.py:255-258 plus tests); " + VARIANT + " as the check",
 "Evidence": VARIANT + " (reviewer 2's variant of the run's check, re-run twice by the run from the strategy-evaluation venv) exits 1 on c6c7191: 20 of 40 cases with L_halted / L_control < 0.9, all with adv_window 1-5 (0.322 at adv 1, vol 20, m 0); defaults (20, 20): 1.449, 1.084, 0.956, 0.966 (work/2026-11-29/checks/c1b_op_zero_volume_impact_after_resume_no_jump.run1/2.txt, identical). The run's original check (2026-11-29-repro/op_zero_volume_impact_after_resume.py, ratios 1.15-7.80) is confounded by the 31-session price jump at resumption, which inflates the volatility window. README.md:164 and config.py:99-102 describe trailing estimates but say nothing about sessions without trades; the real snapshot has 1 zero-volume bar (AMD 2015-01-02), so no default-workflow number changes",
 "Cheaper way": "do nothing: at the default windows the effect is within 10 % and the Yahoo record has one zero-volume bar; not enough because a user who sets adv_window 1-5 after a halt sees impact understated up to 3x with no doc line that says so",
 "Acceptance criteria": "a sentence in README.md's impact paragraph or config.py's CostModel doc that says how zero-volume sessions enter daily_vol and ADV$ (the check then stays informational); or, if the model changes, `python -I " + VARIANT + "` exits 0 from the strategy-evaluation venv (it exits 1 on c6c7191) and REVIEW-27's exit tests still pass",
 "Owner": "bug fix routine (docs; a model change only with the user's yes)",
 "Status": "open",
 "First seen": "2026-11-29",
 "Last seen": "2026-11-29",
 "Route": "waiting-gpt",
})
rp.write_text(json.dumps(r, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

# 3. mirror facts
mp = D / "mirror_facts.json"; m = json.loads(mp.read_text(encoding="utf-8"))
h = m["health"]
i = [k for k, x in enumerate(h) if x.startswith("Mutation testing stays off")]; assert len(i) == 1; i = i[0]
h[i] = rep(h[i], "No web page was read.", "The run read no web page; reviewer 2 disclosed one curl read of uv's documentation page and a 17 MB download of the uv 0.13.9 release tarball (executing it was denied by the harness; the run deleted the download), against the live file's no-web rule, so the editable-install finding rests on local reproduction only.")
j = [k for k, x in enumerate(h) if x.startswith("Four audit check scripts")]; assert len(j) == 1; j = j[0]
h[j] += " Reviewer 2 showed that the run's zero-volume impact check (C1) could not detect the effect it was written for (the resumption price jump confounded it); its no-jump variant replaced it (recommendation RA-2026-11-29-4)."
h.append("Reviewer 2 briefly created a git-ignored venv directory in the main worktree through a mis-resolved path (removed at once; `git status --porcelain --ignored` shows nothing), and the harness refused its REPORT.md write ('Subagents should return findings as text'), so the run saved the report text verbatim as 2026-11-29-repro/reviewer2_report.md.")
tn = m["todo_notes"]; k = [k for k, x in enumerate(tn) if "the two new P3 recommendations" in x]; assert len(k) == 1
tn[k[0]] = tn[k[0]].replace("the two new P3 recommendations", "the three new P3 recommendations (RA-2026-11-29-2, -3, -4)")
mp.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

# 4. state updater: C1 closed-place status
sp = D / "update_state_2026-11-29.py"; s = sp.read_text(encoding="utf-8")
s = rep(s, "checked 2026-11-29: 2026-11-29-repro/op_zero_volume_impact_after_resume.py exits 0 twice; the impact per unit notional after a 30-session zero-volume stretch is 1.15x to 7.80x the control's in all 32 cases (overstated, never understated); no finding",
    "checked 2026-11-29: the run's 2026-11-29-repro/op_zero_volume_impact_after_resume.py exits 0 twice (ratios 1.15-7.80) but is confounded by the resumption price jump (reviewer 2); reviewer 2's no-jump variant " + VARIANT + " (re-run twice by the run) exits 1: understated 0.32-0.72 for adv_window 1-5, within 10 % at the default (20, 20) windows; no doc line defines the estimates across sessions without trades -> recommendation RA-2026-11-29-4, no finding")
sp.write_text(s, encoding="utf-8")

# 5. reviewer 2 outcome
SRC = "reviewer 2 (Fable 5.1 xhigh), run repo-audit-2026-11-29"
(D / "r2_outcome.json").write_text(json.dumps({
 "summary": "Blind (PROMPT.md + CANDIDATES.md, no verdicts); re-ran every candidate check twice from its own scratch folder (byte-identical to the saved runs) and agreed with the run on every keep or drop: C1 not a defect, but the run's check does not discriminate (the resumption price jump inflates the volatility window); its no-jump variant gives ratios 0.32-0.72 for adv_window 1-5 and within 10 % at the defaults -> recommendation RA-2026-11-29-4; C2 sub-case of RA-2026-11-15-1 (mechanism: the decision session's ADV at engine.py:449, not the :309-310 fallback); C3, C5, C6 drop; C4 agree with GPT; C7 keep, low, confidence medium (GitHub uv 0.13.9 not run); C8 keep as a recommendation, prefers `[tool.uv] required-version`; T1 note on RA-2026-11-15-3 (19 of 27 bare sites assert nothing about the error). Incidents it disclosed: one curl read of uv's documentation and a 17 MB download of the uv 0.13.9 tarball (execution denied by the harness; the run deleted the folder), against the no-web rule; a briefly created git-ignored venv directory in the main worktree (removed; git status empty); its REPORT.md write refused by the harness, so the run saved the text verbatim. Usage read by reviewer 2: 22 %/36 % at 00:42Z, 23 %/38 % at 00:55Z.",
 "new_open_places": [
  {"source": SRC, "place": "strategy-evaluation/src/invest_evaluation/quantiles.py bucket portfolios on a zero-volume or flat stretch (same trailing estimates and cost model as the engine?)", "status": "unchecked"},
  {"source": SRC, "place": "engine.py: a trading halt as missing bars combined with a delisting settlement on the resumption session while an order is pending (:414-461 vs :533-558); the branch check covers settlement between decision and fill on present bars only", "status": "unchecked"},
  {"source": SRC, "place": "Windows: scripts/historical_workflow.sh is bash-only and CLI --out handling with drive letters was judged by reading (PR #66 Windows CI open)", "status": "unchecked"},
 ],
 "verifier_b": {"launched": False, "reason": "no disagreement with a concrete keep reason: both reviewers agree on every candidate's keep or drop; C1 differed only on whether the open place is closed, settled by re-running reviewer 2's variant check (" + VARIANT + ")", "run_id": "repo-audit-2026-11-29"},
 "final_usage": FINAL_USAGE,
 "report_commit_note": "reviewer 2's report saved by the run as 2026-11-29-repro/reviewer2_report.md (its own Write was refused by the harness)",
}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("folded: findings RA-2026-11-15-1 + RA-2026-11-29-1; recommendations RA-2026-11-15-2/-3, RA-2026-11-29-3 updated, RA-2026-11-29-4 added (new rows now", len(r["new_rows"]), "); mirror health", len(h), "lines; state C1 text; r2_outcome.json written")
