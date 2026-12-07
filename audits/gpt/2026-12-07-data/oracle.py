"""Synthetic arithmetic oracle only. Imports no invest package."""
import json
from decimal import Decimal
from itertools import permutations

# (period end ordinal, available-date ordinal, value), one synthetic instrument/field.
baseline = ((0, 1, Decimal("2.50")),)
legitimate = baseline + ((0, 3, Decimal("4.25")),)
malformed = baseline + ((0, 3, None),)
future = ((2, 5, Decimal("99.00")),)
late_old_period = ((0, 6, Decimal("8.50")),)
newer_period = ((2, 5, Decimal("4.75")),)
dates = (1, 2, 3, 4)

def panel(entries, sessions):
    result = []
    for day in sessions:
        known = [row for row in entries if row[1] <= day]
        result.append(max(known, key=lambda row: row[:2])[2] if known else None)
    return result

def contract_accepts(entries):
    return all(isinstance(value, Decimal) and value.is_finite() for _, _, value in entries)

assert contract_accepts(legitimate) and not contract_accepts(malformed)
assert panel(legitimate, dates) == [Decimal("2.50")] * 2 + [Decimal("4.25")] * 2
assert panel(malformed, dates) == [Decimal("2.50")] * 2 + [None] * 2
assert panel(baseline, dates) == [Decimal("2.50")] * 4
assert panel(legitimate + future, dates) == panel(legitimate, dates)
control = legitimate + late_old_period + newer_period
for rows in permutations(control):
    assert panel(rows, (4, 5, 6, 7)) == [Decimal("4.25")] + [Decimal("4.75")] * 3

print(json.dumps({
    "scope": "synthetic arithmetic only; no repository code or storage adapters executed",
    "declaring_value_nullable_does_not_change_revision_contract": not contract_accepts(malformed),
    "legitimate_rows": panel(legitimate, dates),
    "if_the_bad_revision_is_accepted": panel(malformed, dates),
    "when_a_revision_is_absent": panel(baseline, dates),
    "future_row_prefix": "unchanged",
    "late_older_revision_and_row_order": "newer period remains selected in all 24 permutations",
}, default=str, indent=2))
