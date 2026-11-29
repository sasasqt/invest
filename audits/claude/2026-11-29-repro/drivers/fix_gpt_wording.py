"""Rule 31: make every statement of RA-2026-11-22-1's GPT status say the same, verified thing (by code, asserted once each).
Verified on the GPT branch d2adb39: 2026-11-22 report/cross-check 'Cannot check today's RA-2026-11-22-1'; 2026-11-24 report 'RA-2026-11-22-1
parser coverage remains queued'; 2026-11-23, 11-25 and 11-28 reports do not mention it; the 11-26 run left only started.json.
Usage: python3 -I fix_gpt_wording.py S_HELPERS_REPORT W_S8 OUT"""
import json, sys
from pathlib import Path
H, D, OUT = (Path(p) for p in sys.argv[1:4])
NEW = ("no GPT verdict in five reports since and including 2026-11-22 (cannot check on 11-22, 'remains queued' on 11-24, not mentioned on 11-23, 11-25 and 11-28; the 11-26 run left only a start marker)")

def rep(path, old, new, count=1):
    t = path.read_text(encoding="utf-8"); assert t.count(old) == count, (path.name, t.count(old), old[:70]); path.write_text(t.replace(old, new), encoding="utf-8")

# FACTS.md
f = H / "FACTS.md"
rep(f, 'RA-2026-11-22-1: GPT "cannot check" on 2026-11-22 and no verdict in the four later GPT reports -> route becomes needs-user per the waiting limit (2 GPT reports without a verdict).',
    "RA-2026-11-22-1: " + NEW + " -> route becomes needs-user per the waiting limit (2 GPT reports without a verdict).")
rep(f, '"GPT gave no verdict in 5 reports since 2026-11-22; take the test-gap recommendation as is, or drop it?"',
    '"' + NEW + '; take the test-gap recommendation as is, or drop it?"')
# mirror facts
mp = D / "mirror_facts.json"; m = json.loads(mp.read_text(encoding="utf-8"))
k = [i for i, x in enumerate(m["todo_notes"]) if x.startswith("RA-2026-11-22-1 (P2)")]; assert len(k) == 1
old = "(GPT gave no verdict in five reports since 2026-11-22)"; assert m["todo_notes"][k[0]].count(old) == 1
m["todo_notes"][k[0]] = m["todo_notes"][k[0]].replace(old, "(" + NEW + ")")
mp.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
# state updater
rep(D / "update_state_2026-11-29.py", "RA-2026-11-22-1 cannot check (2026-11-22) and no verdict in the four later reports -> needs-user", "RA-2026-11-22-1 " + NEW + " -> needs-user")
# cross-check.md closing line
rep(OUT / "cross-check.md", "RA-2026-11-22-1 cannot check (2026-11-22) and no verdict in the four later reports, so its route moved to needs-user on 2026-11-29", "RA-2026-11-22-1 " + NEW + ", so its route moved to needs-user on 2026-11-29")
# recommendations ledger row and the saved update file
OLD_LEDGER = "GPT: 'cannot check' on 2026-11-22 and no verdict in the four later GPT reports (11-23 to 11-28), so the waiting limit of step 7b applies: route waiting-gpt -> needs-user."
NEW_LEDGER = "GPT: " + NEW + ", so the waiting limit of step 7b applies: route waiting-gpt -> needs-user."
rep(OUT / "recommendations.md", OLD_LEDGER, NEW_LEDGER)
up = D / "updates_recommendations.json"; u = json.loads(up.read_text(encoding="utf-8"))
assert u["rows"]["RA-2026-11-22-1"]["evidence_append"].count(OLD_LEDGER) == 1
u["rows"]["RA-2026-11-22-1"]["evidence_append"] = u["rows"]["RA-2026-11-22-1"]["evidence_append"].replace(OLD_LEDGER, NEW_LEDGER)
up.write_text(json.dumps(u, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
print("GPT wording unified in FACTS.md (2), mirror_facts.json, update_state script, cross-check.md, recommendations.md, updates_recommendations.json")
