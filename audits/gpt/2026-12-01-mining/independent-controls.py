from math import erfc, floor, fsum, sqrt
from statistics import NormalDist


def rank_ic(ranks):
    return sum((i - 3) * (j - 3) for i, j in enumerate(ranks, 1)) / 10


def calendar_hac(values, dates, mean, lags):
    residuals = {date: value - mean for date, value in zip(dates, values, strict=True)}
    n = len(residuals)
    lr_var = fsum(e * e for e in residuals.values()) / n
    for lag in range(1, lags + 1):
        weight = 1 - lag / (lags + 1)
        lr_var += 2 * weight * fsum(
            e * residuals.get(date + lag, 0) for date, e in residuals.items()
        ) / n
    se = sqrt(lr_var / n)
    return lr_var, se, mean / se


def eight_lane_sum(values):
    end = len(values) - len(values) % 8
    lanes = list(values[:8])
    for i in range(8, end, 8):
        for lane in range(8):
            lanes[lane] += values[i + lane]
    a, b, c, d, e, f, g, h = lanes
    total = ((a + b) + (c + d)) + ((e + f) + (g + h))
    for value in values[end:]:
        total += value
    return total


def holm(values):
    adjusted = [None] * len(values)
    running = 0
    for i, key in enumerate(sorted(range(len(values)), key=values.__getitem__)):
        running = max(running, min(1, (len(values) - i) * values[key]))
        adjusted[key] = running
    return adjusted


n = 60
lags = floor(4 * (n / 100) ** (2 / 9))
low = rank_ic([3, 4, 5, 1, 2])
high = rank_ic([1, 2, 4, 5, 3])
values = [low, high] * (n // 2)
mean = fsum(values) / n
for spacing in (1, 4, 8):
    lr_var, se, t = calendar_hac(values, range(0, spacing * n, spacing), mean, lags)
    cdf_p = 1 - NormalDist().cdf(t)
    p = 0.5 * erfc(t / sqrt(2))
    print(f'{spacing=}, {n=}, {lags=}, {low=}, {high=}, {lr_var=}, {se=}, {t=}, {cdf_p=}, {p=}')
    if spacing == 1:
        print(f'pair of one-sided and two-sided stable tails {(p, 2 * p)}')
        print(f'Holm with a retained untestable member {holm([p, 1])}')
        print(f'Holm for cancellation vs stable tails at library alpha=1e-25: '
              f'{holm([cdf_p, 1])[0] <= 1e-25} vs {holm([p, 1])[0] <= 1e-25}')
    else:
        print(f'Holm with a retained untestable member {holm([p, 1])}')

values = [high] * n
mean = eight_lane_sum(values) / n
lr_var, se, t = calendar_hac(values, range(n), mean, lags)
print(f'Constant rank-IC {high=}, {mean=}, residual={high - mean}, {lr_var=}, {se=}, {t=}')
print(f'Exact centering yields long-run variance 0; rank vector has five distinct names')
print(f'Keep/drop inconclusive Holm counterfactual {holm([0.03, 1.0])} vs {holm([0.03])}')
