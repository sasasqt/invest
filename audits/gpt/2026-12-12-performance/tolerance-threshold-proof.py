"""Independent high precision threshold proof for a rejected-order state.

No repository code or data. Verifies an analytical family from reviewer 2
by ordered threshold intervals rather than running the product closure.
"""
from decimal import Decimal as D, localcontext
import json

def check(width):
    with localcontext() as ctx:
        ctx.prec = 70
        m = width - 2
        tau = D("1e-9")
        weight = D(1)/(m+1)
        before, after = D(1), D("0.9")
        h_total = D("0.1")
        thresholds = []
        sizes = [before, after]
        for k in range(1,m+1):
            threshold = (before+after)/2
            h_total += weight*threshold + tau
            before, after = after, (1-h_total)/(1-k*weight)
            thresholds.append(threshold)
            sizes.append(after)
            assert after < before
        # A halted name is found iff its threshold is above sizing. Each
        # threshold falls strictly between exactly two consecutive sizes.
        margins = []
        for k, threshold in enumerate(thresholds):
            hi, lo = sizes[k:k+2]
            assert hi > threshold > lo
            margins.append(weight*min(hi-threshold,threshold-lo))
        assert all(a>b for a,b in zip(thresholds,thresholds[1:]))
        assert D(0)<h_total<1
        # The residual holdings plus the single live target conserve gross.
        assert abs(h_total+after*weight-1)<D("1e-55")
        # Seed plus m layers require one last stable pass.
        return dict(width=width, growing_passes=m+1, full_passes=m+2,
                    inferred_per_name_planning_visits=width*(m+2),
                    minimum_threshold_margin=str(min(margins)),initial_cash=str(1-h_total),
                    final_sizing=str(after),final_gross=str(h_total+after*weight),
                    unlimited_liquidity_control_passes=1)

print(json.dumps({"scope":"High precision threshold intervals and reserve invariant; no product execution",
    "source":"0753558f9d44fe24db73518d8e2138267da9ebce",
    "cases":[check(n) for n in (10,66,258,1026,2050)]},indent=2))
