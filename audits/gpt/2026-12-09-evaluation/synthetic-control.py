from math import sqrt
from statistics import mean, stdev

P = 0.10
K = 0.50
ADV_W = VOL_W = 4
N_FIXED = 5
N_REQUESTED = 20


def calc(event, jump, decision):
    resume = 118.8 if jump else 99
    closes = [100, 100, 110, 110, 99, 99, resume]
    dollars = [100] * len(closes)
    if event == 'missing':
        closes[5] = dollars[5] = None
    elif event == 'zero':
        dollars[5] = 0
    returns = [None] + [None if a is None or b is None else b/a - 1
                        for a, b in zip(closes, closes[1:])]
    present = lambda xs, window: [x for x in xs[decision-window+1:decision+1] if x is not None]
    adv_sample, vol_sample = present(dollars, ADV_W), present(returns, VOL_W)
    eligible = closes[decision] is not None and len(adv_sample) == ADV_W and len(vol_sample) == VOL_W
    a, s = mean(adv_sample), stdev(vol_sample)
    filled = min(N_REQUESTED, P*a)
    impact = lambda n: n*K*s*sqrt(n/a)
    return eligible, a, s, N_FIXED/a, impact(N_FIXED), filled, filled/a, impact(filled)


for decision in (5, 6):
    for event, jump in (('normal', False), ('zero', False), ('missing', False),
                        ('normal', True), ('zero', True), ('missing', True)):
        print(decision, event, jump, '%s %.9f %.9f %.9f %.9f %.9f %.9f %.9f' % calc(event, jump, decision))
