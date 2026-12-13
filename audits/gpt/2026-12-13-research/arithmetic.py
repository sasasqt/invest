"""Audit-only exact arithmetic, no repository code. Synthetic controls; not a runtime test."""
from fractions import Fraction as F
import json

def fmt(v):
    if isinstance(v,F): return str(v)
    if isinstance(v,list): return [fmt(x) for x in v]
    if isinstance(v,dict): return {k:fmt(x) for k,x in v.items()}
    return v

# Derive old partial-fill observations from declared prior case.
# All buys and sells in this case are clipped at the following *dollar* limits
# (decision close times volume times .0001). For sales to zero the reserve
# subtracts the remaining holding. Check the incoming buy remains clipped.
cash=F(10000); holdings=[F(0),F(0)]
old=[]
for date,px,limits,weights in [
    ("2024-01-05",[12,18],[90,210],[F(1,2),F(1,2)]),
    ("2024-01-08",[12,18],[120,180],[F(1),F(0)]),
    ("2024-01-09",[10,20],[120,180],[F(0),F(1)])]:
    mv=[h*p for h,p in zip(holdings,px)]
    e=cash+sum(mv)
    reserve=sum(max(h-cap,F(0)) for h,cap,w in zip(mv,limits,weights) if not w)
    def moves(s):
        return [max(-F(cap),min(F(cap),w*s-h)) for cap,w,h in zip(limits,weights,mv)]
    full=moves(e); net=moves(e-reserve)
    assert full==net
    cash-=sum(net)
    holdings=[(h+x)/p for h,x,p in zip(mv,net,px)]
    old.append(dict(date=date,pre_cost_equity=e,reserve=reserve,full_equity_delta=full,reserve_adjusted_delta=net,cash=cash,end_values=[h*p for h,p in zip(holdings,px)]))

# New fee-bearing control: exact initial fill and capped sale.
def fee_case(sale,desired_b,fee_base="turnover"):
    old_a,old_b=F(600),F(400)
    buy=F(desired_b)-old_b
    after=[old_a-sale,old_b+buy]
    notional=abs(sale)+abs(buy)
    fee=(notional if fee_base=="turnover" else sum(after))/1000
    cash=sale-buy-fee
    return dict(dollars=after,trade_deltas=[-sale,buy],notional=notional,fee=fee,cash=cash,equity=cash+sum(after),gross_pre_fee=sum(after)/1000,gross_post_fee=sum(after)/(cash+sum(after)))
fee={
    "initial":dict(capital=1001,positions=[600,400],commission=1,cash=0,equity=1000),
    "new_capped":fee_case(F(100),500),
    "wrong_full_equity":fee_case(F(100),1000),
    "uncapped_control":fee_case(F(600),1000),
    "wrong_holdings_fee":fee_case(F(100),500,"holdings")
}
assert fee["new_capped"]["equity"]==F(4999,5)
assert fee["wrong_full_equity"]["gross_pre_fee"]==F(3,2)
assert fee["new_capped"]["fee"]!=fee["wrong_holdings_fee"]["fee"]

# Independent diagonal convex objective. Interior KKT: d_i*w_i equal;
# constrain A to 1/2 and solve B+C=1/2 on the remaining coordinates.
d=[F(1),F(4),F(9)]; true=[F(9),F(1),F(1)]; cap=F(1,2)
inv=[1/x for x in d]; raw=[x/sum(inv) for x in inv]
w=[cap]+[(1-cap)*x/sum(inv[1:]) for x in inv[1:]]
clipped=[min(x,cap) for x in raw]; renorm=[x/sum(clipped) for x in clipped]; ew=[F(1,3)]*3
def risk(weights,diag): return sum(x*x*v for x,v in zip(weights,diag))
assert sum(w)==1 and max(w)==cap and d[1]*w[1]==d[2]*w[2]>d[0]*w[0]
assert max(renorm)>cap
assert risk(w,d)<risk(ew,d) and risk(w,true)>risk(ew,true)
opt={"unconstrained":raw,"capped":w,"clip_and_renormalize":renorm,"equal":ew,
     "sample_variance":{k:risk(v,d) for k,v in [("capped",w),("equal",ew),("unconstrained",raw)]},
     "shifted_variance":{k:risk(v,true) for k,v in [("capped",w),("equal",ew)]},
     "two_eligible_A_C":[cap,cap],"single_eligible_feasible":False,
     "equal_covariance_null":ew,"drop_B_preserve_external_weights":[w[0],w[2]],
     "drop_B_renormalize":[w[0]/(w[0]+w[2]),w[2]/(w[0]+w[2])]}
print(json.dumps(fmt({"old_partial_fill":old,"fees":fee,"optimization":opt}),indent=2))
