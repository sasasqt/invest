"""Independent synthetic state/arithmetic oracle, not execution of invest code.
All sessions and factor names are invented. No data files, imports of product or ledgers.
The manually prescribed expected choices derive from frozen top-k and date-window invariants.
"""
from hashlib import sha256
from itertools import permutations
import json
from fractions import Fraction

# Explicit hypothetical evaluated candidates: tie at 3/2; later higher score,
# one redundant pair with magnitude 1; two low-score alternatives.
candidates = [
    (9, 'later_high', Fraction(3,2)),
    (2, 'earlier_high', Fraction(3,2)),
    (5, 'third', Fraction(1,1)),
    (8, 'fourth', Fraction(1,2)),
]
redundant = {frozenset(('earlier_high','later_high'))}
def reference_order(rows):
    # independent ordering by t, then proposal time; every trial unique
    return sorted(rows, key=lambda r: (-r[2], r[0]))
def select_for_trace(rows, limit):
    result = []
    for _, name, _ in reference_order(rows):
        if all(frozenset((name, x)) not in redundant for x in result):
            result.append(name)
        # Mirrors the count guard only; an oracle for branch semantics, not product.
        if len(result) == limit:
            break
    return result
expected = ['earlier_high','third']
all_permutations = [select_for_trace(p,2) for p in permutations(candidates)]
assert all(x == expected for x in all_permutations)
assert select_for_trace(candidates,1)==['earlier_high']
assert select_for_trace(candidates,0)==['earlier_high','third','fourth']
assert select_for_trace(candidates,-1)==['earlier_high','third','fourth']
# Identity version namespace check: synthetic canonical JSON bytes.
def identity(ver):
    body = {'dataset_sha256':'synthetic-A','operator_version':'synthetic-op',
            'search_version':ver, 'params':{'top_k':2,'seed':0},
            'development':{'start':'2024-01-02','end':'2024-02-02'},
            'confirmation':{'start':'2024-03-01','end':'2024-03-29'}}
    return 'e_'+sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest()[:12]
v2,v3=identity('2'),identity('3')
assert v2!=v3 and v3==identity('3')
# Finite synthetic day indices; prior experiment has dev [0,20], confirmation [21,80].
# Set intersection independent of Window implementation. Empty family policy leaves
# conf untouched, nonempty/legacy consumes it even when raw outcome inconclusive.
dev=set(range(0,21)); conf=set(range(21,81)); disjoint=set(range(81,141))
def classification(new_window,new_id,old_id,family):
    if new_id==old_id:return 'exploratory (repeat)'
    seen=dev | (conf if family is None or len(family)>0 else set())
    return 'exploratory (overlap)' if new_window & seen else 'confirmatory'
cases={
    'same_id_empty':classification(conf,v2,v2,[]),
    'new_version_empty':classification(conf,v3,v2,[]),
    'new_version_tested':classification(conf,v3,v2,['earlier_high']),
    'new_version_legacy_missing_family':classification(conf,v3,v2,None),
    'new_version_disjoint':classification(disjoint,v3,v2,['earlier_high']),
    'new_version_prior_dev':classification(dev,v3,v2,[]),
}
assert cases == {'same_id_empty':'exploratory (repeat)','new_version_empty':'confirmatory',
                'new_version_tested':'exploratory (overlap)','new_version_legacy_missing_family':'exploratory (overlap)',
                'new_version_disjoint':'confirmatory','new_version_prior_dev':'exploratory (overlap)'}
# Holm family denominator: raw p=.02, failed candidate's conservative p=1.
# Family-wide rejection at 0.05 should retain inconclusive member rather than shrink.
raw=[Fraction(2,100),Fraction(1),Fraction(3,100)]
order=sorted(range(3),key=raw.__getitem__)
adj=[Fraction(0)]*3
running=Fraction(0)
for k,i in enumerate(order):
    running=max(running,min(Fraction(1),(len(raw)-k)*raw[i]))
    adj[i]=running
assert adj==[Fraction(6,100),Fraction(1),Fraction(6,100)]
assert min(adj)>Fraction(5,100)
print(json.dumps({'scope':'standalone synthetic oracle; no repository execution',
    'permutations_checked':len(all_permutations),'expected_top2':expected,
    'positive_top1_control':select_for_trace(candidates,1),'zero_cap_static_trace':select_for_trace(candidates,0),
    'negative_cap_static_trace':select_for_trace(candidates,-1),'version_ids':[v2,v3],
    'ledger_cases':cases,'holm_with_inconclusive_member':[str(x) for x in adj],
    'counterfactual_drop_inconclusive_adjusted_first':'0.04 (wrong family accounting)'},indent=2))
