"""Standalone numerical controls. Uses no repository code, packages, or data."""

from fractions import Fraction
from math import erfc, sqrt
from statistics import NormalDist


def boxcar_standard_error(points: list[Fraction], width: int) -> float:
    """Use overlapping sums of a zero-padded, exactly centered sequence."""
    count = len(points)
    center = sum(points) / count
    zeros = [Fraction()] * (width - 1)
    padded = zeros + [point - center for point in points] + zeros
    window_energy = sum(
        sum(padded[start : start + width]) ** 2
        for start in range(len(padded) - width + 1)
    )
    return sqrt(window_energy / (width * count**2))


def control(name: str, values: list[Fraction]) -> None:
    mean = sum(values) / len(values)
    print(name)
    print(f"mean = {float(mean):.17g}")
    for width in (1, 4):
        se = boxcar_standard_error(values, width)
        z = float(mean) / se
        print(f"width {width}: se = {se:.17g}, z = {z:.17g}")
        print(f"  two-sided erfc tail = {erfc(abs(z) / sqrt(2)):.17g}")
        print(f"  stdlib CDF at |z|  = {NormalDist().cdf(abs(z)):.17g}")


control("30 sessions, moderate clustered control", [Fraction(-1, 2000)] * 15 + [Fraction(3, 2000)] * 15)
control("30 sessions, large clustered statistic", [Fraction(1, 500)] * 15 + [Fraction(1, 250)] * 15)
print(f"CDF on NaN = {NormalDist().cdf(float('nan'))}")
