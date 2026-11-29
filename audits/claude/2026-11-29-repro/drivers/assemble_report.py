"""Rule 31: build the final report OUT/2026-11-29.md from the Opus helper's DRAFT.md with the run's read-back corrections applied by
code (each 'before' text asserted to occur exactly once), the regenerated TESTMATRIX block spliced in, and format checks.
Usage: python3 -I assemble_report.py DRAFT.md W/s8/report_tables.md OUT/2026-11-29.md"""
import re, sys
from pathlib import Path
draft, tables, out = (Path(p) for p in sys.argv[1:4])
t = draft.read_text(encoding="utf-8")
GPT = "no GPT verdict in five reports since and including 2026-11-22 (cannot check on 11-22, 'remains queued' on 11-24, not mentioned on 11-23, 11-25 and 11-28; the 11-26 run left only a start marker)"
R = [
 ("RA-2026-11-08-2, RA-2026-11-08-3 and RA-2026-11-22-1 cannot check, RA-2026-11-15-1..7 no verdict; 0 disagreements open.",
  "RA-2026-11-08-2 and RA-2026-11-08-3 cannot check, RA-2026-11-22-1 " + GPT + " so its route is now needs-user, RA-2026-11-15-1..7 no verdict; 0 disagreements open."),
 ("RA-2026-11-22-1 cannot check (2026-11-22) and no verdict in the four later GPT reports, so its route becomes needs-user per the waiting limit (2 GPT reports without a verdict);",
  "RA-2026-11-22-1 " + GPT + ", so its route becomes needs-user per the waiting limit (2 GPT reports without a verdict);"),
 ("`[tool.uv.sources] invest-data = { workspace = true }` (line numbers from reviewer 2's report).",
  "`[tool.uv.sources] invest-data = { workspace = true }` (lines 16-17 in both files, verified by the run at c6c7191)."),
 ("- Fix evidence: `uv pip install --no-sources …` gives a regular install and the 87 mining tests pass in that venv (FACTS.md, citing checks/c7_fix_variant_no_sources.log; see Health on what that log shows). Recommendation RA-2026-11-29-2.",
  "- Fix evidence: `uv pip install --no-sources --python <venv> ./data-pipeline/data-preparation ./data-mining-framework pytest` gives a regular install (checks/c7_fix_variant_no_sources.log is the install output; checks/c7_fix_variant_no_sources_verify.txt: direct_url.json `\"dir_info\":{}` and `invest_data.__file__` inside the venv's site-packages) and the component's tests pass in that venv: 373 passed, 2 skipped, rc 0 (checks/c7_fix_variant_no_sources_pytest.log; the same counts as the editable independent install). Recommendation RA-2026-11-29-2."),
 ("Mutation testing off (mutmut install not approved; validation.csv outcome \"not run (off in live file v6: needs the user's yes to install mutmut)\", shown as \"FAIL: mutmut\" by the generated test matrix).",
  "Mutation testing off (mutmut install not approved; validation.csv outcome \"not run (off in live file v6: needs the user's yes to install mutmut)\"; the first version of the table generator printed that row as FAIL, corrected before publication)."),
 ("checks/checks.log records the pre-correction rc of C4 (rc=1 twice at 00:29:09Z) and of C5 (rc=1, then a later \"c5 rc=0\"); the corrected C4, C1 and C6 outputs (c4_*.run1/2.txt at 00:32:45Z, c1_*.run1/2.txt at 00:32Z, c6_*.run1.txt at 00:33Z) have no matching rc line in checks.log.",
  "checks/checks.log records the pre-correction rc of C4 (rc=1 twice at 00:29:09Z) and of C5 (rc=1 at 00:30:23Z, then \"c5 rc=0\" for the corrected lens, logged by hand); the saved C1, C4 and C6 outputs came from the corrected scripts but had no rc line of their own, so the run re-ran the three at 01:42Z with the same invocations (2026-11-29-repro/drivers/s6_checks_corrected_rerun.sh): rc 0, 0 and 0, outputs identical to the saved run files (checks.log, checks/*.corrected.run*.txt)."),
 ("- Evidence gap (report helper): checks/c7_fix_variant_no_sources.log holds only the `uv pip install --no-sources` output (19 packages installed); it shows neither the direct_url.json flag nor a pytest result, so the \"87 mining tests pass\" in the RA-2026-11-29-1 fix evidence has no saved output. Reviewer 2's own `--no-sources` install log likewise shows only the install lines; reviewer 2 states it did not run tests.",
  "- Evidence completed after the draft (the report helper's flag): checks/c7_fix_variant_no_sources.log holds only the `uv pip install --no-sources` output, and the \"87 mining tests pass\" figure in the first ledger text had no saved source. The run then ran the component's tests in that venv (checks/c7_fix_variant_no_sources_pytest.log: 373 passed, 2 skipped, rc 0) and saved the install verification (checks/c7_fix_variant_no_sources_verify.txt); the ledger rows RA-2026-11-29-1 and RA-2026-11-29-2 now cite these files and the measured count."),
 ("- Generated test matrix: the Local cells read \"2 skipped,  warnings\" with an empty warnings count (FACTS.md: 0 warnings for checks313 and checks311).",
  "- Generated test matrix: validation.csv's warnings column is empty for every pytest row, so the first generator version printed an empty count; the generator now reads the count from each job's pytest summary line (wheels 5 warnings, the data-preparation independent install 3, the other jobs none)."),
 ("OUT/decisions.md does not exist (no user answers recorded for the needs-user rows). handoffs.md carries no 2026-11-29 note (its last note is the 2026-11-22 one).",
  "OUT/decisions.md does not exist (no user answers recorded for the needs-user rows). handoffs.md: the run added its 2026-11-29 gate note after the draft flagged its absence."),
 ("- [needs you] RA-2026-11-22-1: GPT gave no verdict in 5 reports since 2026-11-22; take the test-gap recommendation as is, or drop it?",
  "- [needs you] RA-2026-11-22-1: " + GPT + "; take the test-gap recommendation as is, or drop it?"),
 ("- c4_ga_2026_11_28_1_nonfinite_json_control run1 rc=1 -> FAIL (pre-correction control; the corrected control's output reads \"GA-2026-11-28-1 mechanism reproduced; the product's own readers refuse the same input\", exit 0 twice per FACTS.md, no rc line in checks.log)\n- c4_ga_2026_11_28_1_nonfinite_json_control run2 rc=1 -> FAIL (pre-correction control, as above)",
  "- c4_ga_2026_11_28_1_nonfinite_json_control run1 rc=1 and run2 rc=1 -> pre-correction control (missing figure), superseded by the corrected re-runs below\n- c4_ga_2026_11_28_1_nonfinite_json_control corrected re-run1 rc=0, re-run2 rc=0 -> pass (\"GA-2026-11-28-1 mechanism reproduced; the product's own readers refuse the same input\"; identical to the saved run files)\n- c1_op_zero_volume_impact_after_resume corrected re-run1 rc=0, re-run2 rc=0 -> pass (identical to the saved run files)\n- c6_lens_component_boundary_values corrected re-run1 rc=0 -> pass (identical to the saved run file)"),
]
for old, new in R:
    n = t.count(old); assert n == 1, (n, old[:90]); t = t.replace(old, new)
# splice the regenerated TESTMATRIX block
tb = tables.read_text(encoding="utf-8")
m = re.search(r"<!-- TESTMATRIX -->\n(.*?)<!-- /TESTMATRIX -->", tb, re.S); assert m
block = m.group(1).rstrip("\n")
m2 = re.search(r"(## Test matrix\n)(\| Job \|.*?)(\n\n)", t, re.S); assert m2
t = t[:m2.start(2)] + block + t[m2.end(2):]
# checks
for bad in ("<<", "FAIL: mutmut", ",  warnings", "four later", "no verdict in 5 reports"):
    assert bad not in t, bad
assert t.count("87 mining") == 1, t.count("87 mining")  # only the Health line that records the corrected claim
assert t.count("## Lessons") == 1 and t.rstrip().endswith("instead of asking the helper to write a file.")
SPLIT = re.compile(r"(?<!\\)\|")
width = None
for l in t.splitlines():
    if l.startswith("|"):
        c = len(SPLIT.split(l.strip())[1:-1])
        if re.match(r"^\|[-| ]+\|$", l.strip()): continue
        if width is None or l.startswith("| ID") or l.startswith("| Job") or l.startswith("| case") or l.startswith("| GPT item") or l.startswith("| Area") or l.startswith("| Check") or l.startswith("| Handoff"): width = c
        assert c == width, (c, width, l[:80])
    else: width = None
out.write_text(t, encoding="utf-8")
print("report written:", out, len(t.splitlines()), "lines;", len(R), "corrections applied; test matrix block", block.count("\n") + 1, "lines")
