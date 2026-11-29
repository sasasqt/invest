"""Delta of two compare_record.py JSON outputs (same record, replays at two main revisions).
Usage: python -I s4_delta.py <old compare.json> <new compare.json> <old label> <new label> > delta.md"""
import json, sys
from collections import Counter
old, new, lo, ln = sys.argv[1:5]
def load(p):
    d = json.load(open(p, encoding="utf-8"))
    rows = {}
    for r in d["differences"]:
        rows[(r["path"], r.get("key", ""), r["kind"])] = r
    return d, rows
do, ro = load(old); dn, rn = load(new)
print(f"old {do['counts']} n={len(do['differences'])} extra={len(do['extra'])}; new {dn['counts']} n={len(dn['differences'])} extra={len(dn['extra'])}")
newk = sorted(set(rn) - set(ro)); gone = sorted(set(ro) - set(rn))
chg = sorted(k for k in set(ro) & set(rn) if ro[k].get("replay") != rn[k].get("replay") or ro[k].get("record") != rn[k].get("record") or ro[k].get("severity") != rn[k].get("severity"))
print(f"new rows: {len(newk)}; gone rows: {len(gone)}; same key, value changed: {len(chg)}")
print("by file (new):", Counter(k[0] for k in newk)); print("by file (gone):", Counter(k[0] for k in gone)); print("by file (changed):", Counter(k[0] for k in chg))
for k in newk: r = rn[k]; print("NEW", r["path"], "|", r.get("key",""), "|", r["kind"], "| rec=" + json.dumps(r.get("record")), "| main=" + json.dumps(r.get("replay")), "|", r["severity"])
for k in gone: r = ro[k]; print("GONE", r["path"], "|", r.get("key",""), "|", r["kind"], "| rec=" + json.dumps(r.get("record")), "| old main=" + json.dumps(r.get("replay")), "|", r["severity"])
for k in chg: a, b = ro[k], rn[k]; print("CHG", k[0], "|", k[1], "| rec=" + json.dumps(a.get("record")), f"| {lo}=" + json.dumps(a.get("replay")), f"| {ln}=" + json.dumps(b.get("replay")))
print("extra new:", sorted(set(dn["extra"]) - set(do["extra"])), "extra gone:", sorted(set(do["extra"]) - set(dn["extra"])))
