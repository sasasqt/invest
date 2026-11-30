from fractions import Fraction
sessions=("01-02","01-03","01-04")
prices={"01-02":100,"01-03":110,"01-04":121}
def adjacent(seq, closes):
    return {b:None if a not in closes or b not in closes else str(Fraction(closes[b],closes[a])-1) for a,b in zip(seq,seq[1:])}
print("observed_market_axis", adjacent((sessions[0],sessions[2]),prices))
print("full_axis", adjacent(sessions,prices))
print("benchmark_only_gap", adjacent(sessions,{sessions[0]:100,sessions[2]:121}))
print("membership_end_exclusive_on_01_04", "01-02" <= "01-04" < "01-04")
print("membership_end_inclusive_on_01_04", "01-02" <= "01-04" <= "01-04")
print("canonical_close_value_on_01_03", 5)
print("after_close_policy_first_eligible_close", "01-04")
