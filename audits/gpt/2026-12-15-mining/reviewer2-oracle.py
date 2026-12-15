"""Independent synthetic reference checks. No invest imports, no real data.
The observed behavior under test is a model of a read static branch, not runtime product.
"""
from fractions import Fraction as F
from itertools import permutations
from hashlib import sha256
import json

# Contract: exact ties choose earlier trial. Candidate B is redundant with A;
# this manually supplied equivalence is not a correlation implementation.
rows = (("A", 2, 1), ("B", 2, 3), ("C", 1, 5))
for order in permutations(rows):
    # Compute expected precedences independently of a two-key sorting call.
    ranked = [r[0] for r in order if all(
        (r[1] > s[1] or r[1] == s[1] and r[2] <= s[2]) for s in order
    )]
    assert ranked == ["A"]
    expected = ["A", "C"]
    assert [r[0] for r in sorted(order, key=lambda r: (-r[1], r[2])) if r[0] != "B"] == expected
wrong_one_key = [r[0] for r in sorted(tuple(reversed(rows)), key=lambda r: -r[1])]
assert wrong_one_key[0] == "B"
print("TIE: all 6 permutations first=A, family=A,C; one-key reversed control first=B")

# Reachable lengths after each nonredundant append: 1,2,3. A cap at <=0 cannot
# be reached by equality after append, and a positive cap can.
for k in (0, -1, 1, 2):
    reachable = list(range(1, 4))
    returned = next((n for n in reachable if n == k), max(reachable))
    assert returned == {0: 3, -1: 3, 1: 1, 2: 2}[k]
    print(f"CAP: synthetic admissible=3 request={k} static-branch-count={returned}")
assert len(range(-1)) == len(range(0)) == 0 and len(range(1)) == 1
print("BUDGET: -1 and 0 both add zero draws (7 templates), positive 1 adds one")

# Version identity model: identical canonical specs except search_version.
spec = dict(dataset_sha256="synthetic", params=dict(top_k=2, seed=1), operator_version="1")
def eid(v):
    key = {**spec, "search_version": v}
    return sha256(json.dumps(key, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:12]
v2, v3 = eid("2"), eid("3")
assert v2 != v3 and eid("3") == v3
print("VERSION: different-only-version ids", v2, v3, "; same-version repeat matches")

# Explicit finite synthetic session sets; no dates from any market.
dev = set(range(0, 10))
conf = set(range(20, 30))
cases = [
    ("empty-new-version", v2, [], v3, conf, False),
    ("empty-same-id", v2, [], v2, conf, True),
    ("tested-new-version", v2, ["F"], v3, conf, True),
    ("legacy-new-version", v2, None, v3, conf, True),
    ("empty-dev-overlap", v2, [], v3, dev, True),
    ("tested-disjoint", v2, ["F"], v3, set(range(30, 40)), False),
]
for name, old, family, new, window, wanted in cases:
    used = dev if family == [] else dev | conf
    res = old == new or bool(used & window)
    assert res == wanted
    print(f"WINDOW {name}: {'exploratory' if res else 'confirmatory'}; reservation unused={not bool(used & conf)}")

# Holm from independently hand-calculated sorted tail multipliers:
# m=3; .02*3=.06, .03*2=.06, 1*1=1; m=2 (wrong dropped missing) .02*2=.04,.03*1=.03 running max=.04.
proper = (3 * F(2, 100), max(3 * F(2, 100), 2 * F(3, 100)), F(1))
wrong = (2 * F(2, 100), max(2 * F(2, 100), F(3, 100)))
assert proper == (F(6, 100), F(6, 100), F(1))
assert all(p > F(5, 100) for p in proper)
assert all(p <= F(5, 100) for p in wrong)
print("HOLM: full=[.06,.06,1] neither candidate passes alpha=.05; dropping missing wrong=[.04,.04] passes both")

# Identity invariant: hash and rows must belong to same input snapshot. Deliberately
# distinct immutable synthetic membership sets (both >=5 names).
U1 = tuple("ABCDE")
U2 = tuple("ABCDF")
H = {u: sha256("".join(u).encode()).hexdigest()[:12] for u in (U1,U2)}
for changed in (True, False):
    scored = U1
    recorded = H[U2] if changed else H[U1]
    check = H[scored] == recorded
    assert check == (not changed)
    accepted = [u for u in (U1,U2) if H[u] == recorded]
    assert accepted == ([U2] if changed else [U1])
    print(f"IDENTITY alias_switch={changed} scored={scored} accepted_evidence_scores={accepted} invariant={check}")

# Label preflight vs usable paired cross-sections: valid synthetic opens and labels
# for five names on 65 decisions. Factor log(intraday_return) is undefined if close=open.
# No product functions called; count from invariant.
for negative_control in (False, True):
    counts = []
    labels = []
    for i in range(65):
        row_open = [100 + i*(n+1) for n in range(5)]
        # arbitrary positive opens and positive varying intraday returns for control
        row_close = [o if not negative_control else o*(1+F(n+1,100)) for n,o in enumerate(row_open)]
        complete_labels = [(100 + (i+2)*(n+1)) / (100 + (i+1)*(n+1)) - 1 for n in range(5)]
        labels.append(len(complete_labels) >= 5)
        scores_exist = [c/o - 1 > 0 for c,o in zip(row_close,row_open)]
        counts.append(sum(scores_exist)>=5)
    assert sum(labels)==65
    assert sum(counts)==(65 if negative_control else 0)
    print(f"PAIR preflight_dates={sum(labels)} usable_pair_dates={sum(counts)} positive_control={negative_control}")

print("All independent synthetic model assertions passed, not a product runtime check.")
