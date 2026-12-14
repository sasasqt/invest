"""Stand-alone synthetic controls; no project imports."""
import hashlib
import json
import sqlite3
import math
from decimal import Decimal

def canonical_hash(schema, values):
    h = hashlib.sha256()
    h.update(json.dumps(schema, sort_keys=True).encode())
    h.update(json.dumps(values, default=str, separators=(",", ":")).encode())
    h.update(b"\n")
    return h.hexdigest()

con = sqlite3.connect(":memory:")
con.execute('CREATE TABLE observations (n INTEGER, x REAL, b INTEGER, d TEXT)')
con.executemany('INSERT INTO observations VALUES (?, ?, ?, ?)', [
    (1, 1.25, 1, "0.10"),
    (b"1", b"1.25", "true", "0.10"),
    (None, None, None, None),
    (1, float("nan"), 1, "NaN"),
    (2, float("inf"), 0, "Infinity"),
])
schema = [{"name":"n","type":"int64","nullable":True},
          {"name":"x","type":"float64","nullable":True},
          {"name":"b","type":"boolean","nullable":True},
          {"name":"d","type":"decimal","nullable":True,"precision":5,"scale":2}]
print("SQLite", sqlite3.sqlite_version)
rows = list(con.execute('SELECT *,typeof(n),typeof(x),typeof(b),typeof(d) FROM observations ORDER BY rowid'))
for r in rows: print(r)
for r in rows[:2]:
    n,x,b,d,*_ = r
    assert b in (1,"true") and not isinstance(b,float)
    canon = [int(n), float(x), "true", str(Decimal(str(d)).quantize(Decimal("0.01")))]
    assert math.isfinite(canon[1])
    print("shared parser then canonicalization:", canon, canonical_hash(schema, canon))
assert rows[1][4:7] == ("blob","blob","text")
assert rows[3][1] is None   # SQLite itself translates bound NaN into SQL NULL
assert not math.isfinite(rows[4][1])
con.close()

def member_without_removal(n, decision=20):
    last = n - 1
    return 20 < n and 20 < last and decision >= 20  # single always-traded instrument, no RNG branch
print("prefix 21 sessions, full 22 sessions, query session 20:", member_without_removal(21),member_without_removal(22))
# Frozen synthetic scenario: same full interval record queried on prefix is unchanged.
print("same frozen full membership queried at session 20:", member_without_removal(22),member_without_removal(22))
