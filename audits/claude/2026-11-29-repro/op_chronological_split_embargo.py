"""Open place (reviewer 2, run 2026-11-22): "search.py chronological_split with confirm_start
and an embargo at the development/confirmation boundary".

Property check with generated inputs (fixed seed), against the function's own contract
(search.py docstring: "Dev decision i uses sessions up to i+1+h; require i+1+h < k-embargo.
Confirmation starts at session k: the first date on or after confirm_start when given ...
Development observations include the prices used by labels, even on purged decisions"):
  P1 every development decision's last observed session i+1+h is before k - embargo;
  P2 development_observations holds exactly the sessions any development label can use
     (indices 0 .. last_dev + 1 + h) and none at or after k - embargo;
  P3 development, purged and confirmation partition the calendar in order;
  P4 with confirm_start, confirmation starts at the first session >= confirm_start;
  P5 no confirmation session is a development observation.
Also the boundary cases: embargo so large that no development decision remains (cut 0),
and confirm_start on the first or past the last session (must be refused).

usage: python -I op_chronological_split_embargo.py   (no arguments; writes nothing)
exit 0 = every property holds on every generated case, 1 = a violation (printed)."""

import random
import sys

import pandas as pd
from invest_mining.search import chronological_split

rng = random.Random(20261129)
violations = []
cases = 0
for _ in range(600):
    n = rng.randint(2, 400)
    dates = pd.bdate_range("2015-01-01", periods=n)
    horizon = rng.randint(1, 12)
    embargo = rng.choice([0, 0, 1, 2, 5, rng.randint(0, 30)])
    use_start = rng.random() < 0.5
    if use_start:
        k_target = rng.randint(1, n - 1)
        confirm_start = str(dates[k_target].date())
        if rng.random() < 0.3:  # a calendar day between two sessions (a weekend)
            confirm_start = str((dates[k_target] - pd.Timedelta(days=1)).date())
        kwargs = dict(dev_fraction=0.7, horizon=horizon, embargo=embargo, confirm_start=confirm_start)
    else:
        kwargs = dict(dev_fraction=rng.uniform(0.05, 0.95), horizon=horizon, embargo=embargo)
    try:
        s = chronological_split(dates, **kwargs)
    except ValueError as exc:
        if use_start:
            k = int(dates.searchsorted(pd.Timestamp(confirm_start)))
            if 0 < k < n:
                violations.append((kwargs, n, f"refused although confirm_start selects session {k} of {n}: {exc}"))
        continue
    cases += 1
    dev, purged, conf, obs = s.dev_dates, s.purged_dates, s.confirm_dates, s.dev_observation_dates
    k = n - len(conf)
    if use_start:
        want_k = int(dates.searchsorted(pd.Timestamp(confirm_start)))
        if k != want_k:  # P4
            violations.append((kwargs, n, f"P4 confirmation starts at session {k}, expected {want_k}"))
    if len(dev):
        last_dev = int(dates.get_loc(dev[-1]))
        if not last_dev + 1 + horizon < k - embargo:  # P1
            violations.append((kwargs, n, f"P1 last dev decision {last_dev} observes {last_dev + 1 + horizon} >= k - embargo = {k - embargo}"))
        want_obs = dates[: last_dev + 1 + horizon + 1]
        if not obs.equals(want_obs):  # P2
            violations.append((kwargs, n, f"P2 observations end at {len(obs)}, expected {len(want_obs)}"))
        if len(obs) and int(dates.get_loc(obs[-1])) >= k - embargo:
            violations.append((kwargs, n, f"P2 an observation at {dates.get_loc(obs[-1])} reaches the embargo (k - embargo = {k - embargo})"))
    elif len(obs):
        violations.append((kwargs, n, f"P2 no development decision but {len(obs)} observations"))
    if not dev.append(purged).append(conf).equals(dates):  # P3
        violations.append((kwargs, n, "P3 dev + purged + confirmation is not the calendar in order"))
    if len(obs.intersection(conf)):  # P5
        violations.append((kwargs, n, f"P5 {len(obs.intersection(conf))} confirmation sessions are development observations"))

# boundary cases that must be refused
for kwargs in (dict(dev_fraction=0.7, horizon=5, confirm_start="2015-01-01"),  # first session: no development
               dict(dev_fraction=0.7, horizon=5, confirm_start="2030-01-01"),  # past the last session
               dict(dev_fraction=0.0, horizon=5), dict(dev_fraction=1.0, horizon=5),
               dict(dev_fraction=0.7, horizon=0), dict(dev_fraction=0.7, horizon=5, embargo=-1)):
    try:
        chronological_split(pd.bdate_range("2015-01-01", periods=100), **kwargs)
        violations.append((kwargs, 100, "accepted, expected ValueError"))
    except ValueError:
        pass
# embargo larger than the development span: cut 0, no development, no observations
s = chronological_split(pd.bdate_range("2015-01-01", periods=50), dev_fraction=0.5, horizon=5, embargo=40)
if len(s.dev_dates) or len(s.dev_observation_dates) or len(s.purged_dates) != 25 or len(s.confirm_dates) != 25:
    violations.append(("embargo 40 of 25 dev sessions", 50, f"dev {len(s.dev_dates)} obs {len(s.dev_observation_dates)} purged {len(s.purged_dates)} conf {len(s.confirm_dates)}"))

print(f"generated cases accepted: {cases}; violations: {len(violations)}")
for v in violations[:20]:
    print("VIOLATION", v)
sys.exit(1 if violations else 0)
