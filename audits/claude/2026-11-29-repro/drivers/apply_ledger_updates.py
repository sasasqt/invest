"""Rule 31 helper (repo audit 2026-11-29): apply this run's updates to a ledger table (findings.md or
recommendations.md) from a JSON file, so that no cell is edited by hand.

Usage: python3 -I apply_ledger_updates.py <ledger.md> <updates.json>

updates.json:
{
 "header_prefix": "| ID | Kind |",          # identifies the table header line
 "row_prefix": "| RA-",                      # identifies data rows
 "columns": 13,                              # expected cell count per row (asserted)
 "date": "2026-11-29",
 "rows": {                                   # per existing ID (missing IDs are left untouched)
   "RA-2026-11-15-1": {"evidence_append": "...", "last_seen": true, "status": "closed", "closed_by": "...",
                        "route": "needs-user", "set": {"<column name>": "<new text>"}}
 },
 "new_rows": [ {"<column name>": "<text>", ...}, ... ]   # appended after the last data row, in order
}
Cells are written with a leading and trailing space; any `|` inside a cell is written as `\\|`.
"""
import json
import re
import sys
from pathlib import Path

ledger, upd_p = Path(sys.argv[1]), Path(sys.argv[2])
u = json.loads(upd_p.read_text(encoding="utf-8"))
SPLIT = re.compile(r"(?<!\\)\|")
text = ledger.read_text(encoding="utf-8")
lines = text.split("\n")
esc = lambda s: s.replace("\\|", "|").replace("|", "\\|")
cells_of = lambda line: SPLIT.split(line)[1:-1]
join = lambda cells: "|" + "|".join(cells) + "|"

hdr = None
for line in lines:
    if line.startswith(u["header_prefix"]):
        hdr = [c.strip() for c in cells_of(line)]
        break
assert hdr and len(hdr) == u["columns"], (hdr, u["columns"])
col = {name: i for i, name in enumerate(hdr)}
seen, out, last_row = set(), [], -1
for line in lines:
    if line.startswith(u["row_prefix"]):
        c = cells_of(line)
        assert len(c) == u["columns"], (c[0], len(c))
        rid = c[0].strip()
        r = u["rows"].get(rid)
        if r:
            seen.add(rid)
            if r.get("evidence_append"):
                c[col["Evidence"]] = " " + c[col["Evidence"]].strip() + " " + esc(r["evidence_append"]) + " "
            if r.get("last_seen"):
                c[col["Last seen"]] = f" {u['date']} "
            if r.get("status"):
                c[col["Status"]] = " " + esc(r["status"]) + " "
            if r.get("closed_by"):
                c[col["Closed by"]] = " " + esc(r["closed_by"]) + " "
            if r.get("route"):
                c[col["Route"]] = " " + r["route"] + " "
            for k, v in r.get("set", {}).items():
                c[col[k]] = " " + esc(v) + " "
        out.append(join(c))
        last_row = len(out) - 1
        continue
    out.append(line)
missing = set(u["rows"]) - seen
assert not missing, f"IDs not found in {ledger.name}: {sorted(missing)}"
existing_ids = {cells_of(l)[0].strip() for l in out if l.startswith(u["row_prefix"])}
for new in u.get("new_rows", []):
    assert set(new) == set(hdr), (set(hdr) ^ set(new))
    assert new["ID"] not in existing_ids, new["ID"]
    last_row += 1
    out.insert(last_row, join([" " + esc(new[h]) + " " for h in hdr]))
ledger.write_text("\n".join(out), encoding="utf-8")
rows = [l for l in out if l.startswith(u["row_prefix"])]
bad = [cells_of(l)[0] for l in rows if len(cells_of(l)) != u["columns"]]
assert not bad, bad
print(f"{ledger.name}: {len(rows)} rows, {len(seen)} updated, {len(u.get('new_rows', []))} added; every row has {u['columns']} cells")
