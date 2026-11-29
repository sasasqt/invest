"""Rule 31: count Route values per ledger from the updated ledgers. Usage: python3 -I routes_counts.py OUT W/s8/routes_counts.json"""
import json, re, sys
from collections import Counter
from pathlib import Path
OUT, out_p = Path(sys.argv[1]), Path(sys.argv[2])
SPLIT = re.compile(r"(?<!\\)\|")
res = {}
for name, key in (("findings.md", "findings"), ("recommendations.md", "recommendations")):
    hdr = None; c = Counter(); open_c = Counter()
    for l in (OUT / name).read_text(encoding="utf-8").splitlines():
        if l.startswith("| ID "): hdr = [x.strip() for x in SPLIT.split(l)[1:-1]]
        elif l.startswith("| RA-"):
            d = dict(zip(hdr, [x.strip() for x in SPLIT.split(l)[1:-1]]))
            c[d["Route"].split(":")[0]] += 1
            if d["Status"] in ("open", "plausible"): open_c[d["Route"].split(":")[0]] += 1
    res[key] = dict(c); res[key + "_open_rows"] = dict(open_c)
out_p.write_text(json.dumps(res, indent=1), encoding="utf-8")
print(json.dumps(res))
