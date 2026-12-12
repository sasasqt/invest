"""Audit-only exact arithmetic model of a one-open long-only reserve problem.

No product imports, test runs or timing measurements. E=L=1, positive marks,
no retired names, no costs, selling cap symmetric; free buy has enough cap.
Inactive old names omitted. Fractions avoid the product float implementation.
"""
from fractions import Fraction as F
import json

TOL = F(1, 10**9)

def budget(residuals, weights, selected):
    reserve = sum(residuals[i] for i in selected)
    share = sum(weights[i] for i in selected)
    if 1 - share <= F(1, 10**12):
        return F(0)
    return min(F(1), max(F(0), (1 - reserve) / (1 - share)))

def construct(width):
    m = width - 2
    w = F(2, 5*m)
    weights = [F(0)] + [w]*m + [F(3, 5)]
    residuals = [F(1, 2)]
    upper, lower = F(1), F(1, 2)
    for j in range(1, m+1):
        # Choose exactly one next residual in the just-crossed threshold band.
        threshold = (upper + lower)/2
        p = w*threshold
        if p-w*lower <= TOL:
            residuals.extend([w/10]*(m+1-j))
            break
        residuals.append(p)
        upper, lower = lower, budget(residuals, weights, set(range(j+1)))
    residuals.append(F(0))
    assert len(residuals) == width
    # For the conditional names hold w and give cap w-p. They can sell down
    # to p, and sizing<=1 ensures no buy is requested. The old exit holds
    # .51 with cap .01; the new buy has cap .6; cash at open .09.
    assert all(0<=p<=w or j in (0,width-1) for j,p in enumerate(residuals))
    return weights, residuals

def closure(weights, residuals):
    size = F(1)
    selected = set()
    waves = []
    while True:
        new = {j for j,(w,p) in enumerate(zip(weights,residuals)) if p>w*size+TOL} - selected
        waves.append(len(new))
        if not new:
            break
        selected.update(new)
        next_size = budget(residuals, weights, selected)
        assert next_size <= size
        size = next_size
    # Independent budget oracle: sum of all max(remaining holding, target value)
    # is monotone in sizing. The free buy is sized on the resulting budget.
    def gross(x):
        return sum(max(p,w*x) for w,p in zip(weights,residuals))
    lo, hi = F(0),F(1)
    for _ in range(100):
        mid = (lo+hi)/2
        if gross(mid)<=1:
            lo=mid
        else:
            hi=mid
    assert abs(gross(size)-1)<=len(weights)*TOL
    assert abs(size-lo)<=len(weights)*TOL/F(3,5)
    return {
        "width": len(weights),
        "waves_new_names": waves,
        "planning_passes": len(waves),
        "structural_planner_calls": len(waves)*len(weights),
        "previous_one_pass_calls": len(weights),
        "sizing": float(size),
        "gross_at_sizing": float(gross(size)),
        "independent_bisection_sizing": float(lo),
        "upper_bound_passes": len(weights)+1,
    }

results=[]
for n in (4, 10, 20, 50, 100, 500):
    w,p=construct(n)
    cascade=closure(w,p)
    control=closure(w,[F(0)]*n)
    assert cascade["planning_passes"]>=3
    assert control["planning_passes"]==1
    results.append({"staircase":cascade,"unrestricted_control":control})
print(json.dumps({
    "scope":"Exact arithmetic model of source loop, no product runtime or timings",
    "source":"0753558f9d44fe24db73518d8e2138267da9ebce",
    "equity":1,"gross_leverage":1,"tolerance_relative_to_equity":1e-9,
    "cases":results,
},indent=2))
