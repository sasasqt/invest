"""Standalone SQL storage classes and mathematical decision oracle; no project import."""
import sqlite3, json, hashlib, math
from datetime import date
from fractions import Fraction
# SQLite is intentionally used without project code and with an in-memory synthetic table.
con=sqlite3.connect(":memory:")
con.execute("CREATE TABLE obs (id TEXT, i INTEGER, x REAL)")
con.executemany("INSERT INTO obs VALUES(?,?,?)", [
    ("native",1,2.5),("blob",sqlite3.Binary(b"1"),sqlite3.Binary(b"2.5")),
    ("invalid",sqlite3.Binary(b"\xff"),sqlite3.Binary(b"\xff")),
    ("numeric_text","1","2.5"),("nonfinite_blob",sqlite3.Binary(b"1"),sqlite3.Binary(b"inf")),
    ("fractional_integer",1.5,2.5)
])
cols=[{"name":"i","type":"int64","nullable":False},{"name":"x","type":"float64","nullable":False}]
# Test precisely the source's primitive conversions, not the full product parser.
# Expected representation check derives from DATA_CONTRACT's SQLite storage classes.
def logical_hash(row):
    h=hashlib.sha256(json.dumps(cols,sort_keys=True).encode())
    h.update(json.dumps(row,separators=(",",":")).encode()+b"\n")
    return h.hexdigest()
sql={}
for id,i,x,it,xt in con.execute("SELECT id,i,x,typeof(i),typeof(x) FROM obs ORDER BY rowid"):
    rep_ok=type(i) is int and isinstance(x,(int,float)) and it=="integer" and xt in ("integer","real")
    row={"classes":[it,xt],"types":[type(i).__name__,type(x).__name__],"expected_representation_ok":rep_ok}
    try:
        if isinstance(i,float):
            raise ValueError("REAL not allowed for int64")
        a,b=int(i),float(x)
        if not math.isfinite(b):
            raise ValueError("nonfinite")
        row.update(primitive_parse="accepted as finite logical values",values=[a,b],logical_hash=logical_hash([a,b]))
    except ValueError as exc:
        row.update(primitive_parse="refused",reason=str(exc))
    sql[id]=row
assert sql["native"]["expected_representation_ok"] and sql["numeric_text"]["expected_representation_ok"]
assert sql["blob"]["classes"]==["blob","blob"] and not sql["blob"]["expected_representation_ok"]
assert sql["native"]["logical_hash"]==sql["blob"]["logical_hash"]==sql["numeric_text"]["logical_hash"]
assert all(sql[k]["primitive_parse"]=="refused" for k in ["invalid","nonfinite_blob","fractional_integer"])
con.close()

# Independent expected contract for a full-fill, zero-fee, flat price example.
# For a warmed two-name long-only half-tail, any valid two distinct scores choose highest.
# Missing complete session => keep holdings; insufficient finite cross-section => empty target.
initial={"A":100,"B":0}
cases={"finite":{"A":1,"B":2},"all_null":{"A":None,"B":None},"absent":{},"partial_null":{"A":None,"B":2}}
out={}
for label,rows in cases.items():
    finite={k:v for k,v in rows.items() if v is not None}
    if not finite:
        decision="wait"; target=initial.copy(); next_decision="2024-01-08"
    elif len(finite)<2:
        decision="zero target"; target={"A":0,"B":0}; next_decision="2024-01-08"
    else:
        decision="choose best"; winner=max(finite,key=finite.get);target={k:(100 if k==winner else 0) for k in initial};next_decision="2024-01-08"
    fills={k:target[k]-initial[k] for k in initial if target[k]!=initial[k]}
    cash=1000-10*sum(target.values())
    out[label]={"finite_count":len(finite),"expected_typed_ingress":"refuse null row" if any(v is None for v in rows.values()) else "valid",
                "if_invalid_ingress_admitted":decision,"jan8_holdings":target,"jan8_fills":fills,"cash":cash,
                "equity":cash+10*sum(target.values()),"next_due_close":next_decision}
assert out["finite"]["jan8_holdings"]=={"A":0,"B":100}
assert out["all_null"]["jan8_holdings"]==out["absent"]["jan8_holdings"]==initial
assert out["partial_null"]["jan8_holdings"]=={"A":0,"B":0}
# Generation vs frozen interval: at the exact seasoning boundary in a truncated dataset
# last observed date == cutoff; an independently extended generator includes that date.
# This is a predicate contrast, not an observed real-data leak or same frozen scenario.
prefix={"listing_index":0,"seasoning":2,"short_last_index":2,"extended_last_index":3}
prefix["short_has_membership_on_index2"]=2<2
prefix["extended_has_membership_on_index2"]=2<3
prefix["fixed_interval_prefix_member_on_index2"]=True
print(json.dumps({"sqlite_version":sqlite3.sqlite_version,"sqlite":sql,"signal_arithmetic":out,"synthetic_regeneration_counterexample":prefix},indent=2,sort_keys=True))
