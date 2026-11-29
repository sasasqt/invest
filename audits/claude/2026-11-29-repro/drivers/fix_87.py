"""Rule 31 / rule 34 (author re-check): the ledger texts for RA-2026-11-29-1 and RA-2026-11-29-2 claimed '87 mining tests pass' without a
saved output (report helper's flag). The run re-ran the component tests in the --no-sources venv: checks/c7_fix_variant_no_sources_pytest.log
'373 passed, 2 skipped', rc 0; install verification in checks/c7_fix_variant_no_sources_verify.txt. Replace the claim everywhere, asserted.
Usage: python3 -I fix_87.py OUT W_S8 HELPERS_REPORT"""
import sys
from pathlib import Path
OUT, D, H = (Path(p) for p in sys.argv[1:4])
MEASURED = ("gives a regular install (work/2026-11-29/checks/c7_fix_variant_no_sources.log is the install output; c7_fix_variant_no_sources_verify.txt: direct_url.json dir_info {} and invest_data imported from the venv's site-packages) "
            "and the component's tests pass in that venv: 373 passed, 2 skipped, rc 0 (work/2026-11-29/checks/c7_fix_variant_no_sources_pytest.log; the same counts as the editable independent install)")
OLD_F = "gives a regular install and the 87 mining tests pass in that venv (work/2026-11-29/checks/c7_fix_variant_no_sources.log)"
OLD_R = "gives a regular invest_data install and the 87 mining tests pass in that venv (work/2026-11-29/checks/c7_fix_variant_no_sources.log)"
def rep(path, old, new):
    t = path.read_text(encoding="utf-8"); n = t.count(old); assert n == 1, (path.name, n, old[:60]); path.write_text(t.replace(old, new), encoding="utf-8")
rep(OUT / "findings.md", OLD_F, MEASURED)
rep(D / "updates_findings.json", OLD_F, MEASURED)
rep(OUT / "recommendations.md", OLD_R, MEASURED)
rep(D / "updates_recommendations.json", OLD_R, MEASURED)
f = H / "FACTS.md"; t = f.read_text(encoding="utf-8"); n = t.count("87 mining tests pass"); assert n >= 1, n
t = t.replace("87 mining tests pass", "component tests pass (373 passed, 2 skipped, rc 0; checks/c7_fix_variant_no_sources_pytest.log; install verified in checks/c7_fix_variant_no_sources_verify.txt)")
f.write_text(t, encoding="utf-8")
for p in (OUT / "findings.md", OUT / "recommendations.md", D / "updates_findings.json", D / "updates_recommendations.json", f):
    assert "87 mining" not in p.read_text(encoding="utf-8"), p.name
print("'87 mining tests' replaced by the measured 373 passed, 2 skipped in findings.md, recommendations.md, both update files and FACTS.md (", n, "FACTS occurrences)")
