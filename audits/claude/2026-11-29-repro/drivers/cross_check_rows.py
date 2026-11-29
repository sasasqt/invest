"""Rule 31 helper (repo audit 2026-11-29): append this run's GPT cross-check rows to OUT/cross-check.md,
keeping the table contiguous (rows go before the trailing prose line that is not part of the table).
Usage: python3 -I cross_check_rows.py OUT/cross-check.md"""
import re
import sys
from pathlib import Path

p = Path(sys.argv[1])
DATE, SHA = "2026-11-29", "c6c7191c2c0ed2a79bdfdaa02b9cec9c968b18f6"
esc = lambda s: s.replace("|", "\\|")
ROWS = [
 ("GA-2026-11-28-1", "agree (low; GPT's own area, no RA row)",
  "Own control: stdlib json.loads accepts NaN/Infinity, json.dumps(allow_nan=False) refuses; the product's bundle.read_manifest refuses a NaN manifest ('NaN is not JSON: manifest numbers must be finite'); runner_workload.semantic_manifest on two folders whose JSON/JSONL hold NaN and Infinity returns equal manifests (the comparator does tell NaN from 1.0, so the gap is 'nonfinite accepted', not 'differences hidden'). Exits 0 twice.",
  "`2026-11-29-repro/ga_2026_11_28_1_nonfinite_json_control.py <worktree> <tmp>`"),
 ("GA-2026-11-24-1", "agree (= hunt BH-2026-11-25-2; the hunt owns the row)",
  "The hunt's confirm_drops_undefined_dates_silently.py exits 1 on synth-M (29 of 300 confirmation dates had no IC and were dropped; the table reports only n_dates 271, status ok); ga_hac_gap_size.py with 400 reps: size 0.1025-0.1175 at nominal 0.05 for all four gap patterns (se_ratio 0.78-0.80), so gaps change little against the general undersizing.",
  "`HUNT/2026-11-25-repro/confirm_drops_undefined_dates_silently.py <synth-M>`, `ga_hac_gap_size.py <worktree> 400` (outputs work/2026-11-29/checks/ga_2026_11_24_1_*.run1.txt)"),
 ("GA-2026-11-14-1", "agree (stdlib scope; still present)",
  "`2026-11-15-repro/ga_2026_11_14_1_zero_byte_gzip.py` exits 1 twice on c6c7191; audits/gpt/runner unchanged since 2edd7ae.",
  "`2026-11-15-repro/ga_2026_11_14_1_zero_byte_gzip.py <tmp>`"),
 ("GA-2026-10-31-1", "agree, still open (= RA-2026-11-01-2); fix proposed in PR #73 (head 4af78e1, unmerged)",
  "`2026-11-01-repro/ra_unary_mask_truncates_ts_history.py` exits 1 twice on c6c7191; expressions.py changed by #59 (types only).",
  "`2026-11-01-repro/ra_unary_mask_truncates_ts_history.py`"),
 ("GA-2026-11-10-1", "agree, still open for search and confirm (= TODO REVIEW-45, hunt BF-2026-11-09-1)",
  "Read at c6c7191: invest_evaluation/cli.py:224-225 and :335-336 read --universe and --delistings separately in the run and quantiles paths (work/2026-11-29/checks/static_gpt_crosscheck.txt); no code change since eb64ad8 in these lines.",
  "reading at c6c7191"),
 ("GA-2026-11-19-1", "agree; documentation item, duplicate of docs audit DA-2026-11-21-1 (no RA row)",
  "README.md:180 and ROADMAP.md:25 still say REVIEW-16 and REVIEW-17 affect current results while TODO.md:46-47 mark both done ([x]); unchanged at c6c7191.",
  "reading at c6c7191 (work/2026-11-29/checks/static_gpt_crosscheck.txt)"),
 ("OPEN-RUNNER-GRAPH-FAILSTOP-001", "agree at GPT's revision; fixed on main (unchanged)",
  "runner_workload.py:445 on c6c7191 still returns 1 when the installed-graph check fails (`if checks[0][\"exit\"]: return 1`).",
  "reading at c6c7191"),
]
lines = p.read_text(encoding="utf-8").split("\n")
# insert before the trailing prose line(s): find the last table row
last_row = max(i for i, l in enumerate(lines) if l.startswith("| "))
new = ["| " + " | ".join([gid, esc(verdict), esc(reason), esc(path), DATE, SHA]) + " |" for gid, verdict, reason, path in ROWS]
out = lines[: last_row + 1] + new + lines[last_row + 1:]
p.write_text("\n".join(out), encoding="utf-8")
rows = [l for l in out if l.startswith("| GA-") or l.startswith("| OPEN-")]
print(f"cross-check.md: {len(new)} rows appended, {len(rows)} GPT rows in total; this run's rows: {sum(1 for l in rows if l.endswith(f'| {DATE} | {SHA} |'))}")
