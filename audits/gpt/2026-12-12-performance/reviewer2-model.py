"""Standalone analytic operation-count model only; no audited code imports or timings."""
from math import isfinite

def cascade(m):
    # E=L=1, tol=1e-9; seed exit stuck, m same-side names halted at fill,
    # one unconstrained live name. m+2 total orders.
    tol=1e-9
    weight=1/(m+1)
    held=[0.1]
    old,current=1.0,0.9
    for k in range(1,m+1):
        # Exactly halfway between prior and current activation thresholds.
        held.append(weight*((old+current)/2)+tol)
        old,current=current, (1-sum(held))/(1-sum([weight]*k))
        assert current < old and current > 0
    assert sum(held)<1
    weights=[0.0]+[weight]*m
    selected=set()
    sizing=1.0
    counts=[]
    while True:
        found={j for j,p in enumerate(held) if p > weights[j]*sizing+tol}
        counts.append(len(found-selected))
        if found<=selected: break
        selected|=found
        sizing=(1-sum(held[j] for j in selected))/(1-sum(weights[j] for j in selected))
        sizing=max(0,min(sizing,1))
    # all names full planned, including one live filler
    return m+2, len(counts), (m+2)*len(counts), sum(held), sizing, max(counts), len(selected)

for m in [1,4,8,16,32,64,128,256,512,1024,2048]:
    n,p,c,h,s,mx,selected=cascade(m)
    print(f'N={n:4d}, P={p:4d}, calls={c:8d}, H={h:.10f}, S={s:.10f}, max added per round={mx}, final stuck={selected}')
