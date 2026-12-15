"""Small descriptive-statistics helpers for figure error bars and boxes.

Only mean / SD / SEM / CI / median / quartiles are needed to draw a correct
figure; the full inference engine lives in the statistics skill, not here.
CI uses a Student-t quantile from ``engine`` (a normal approximation would be
wrong for the small Iris/Wine groups).
"""

import math

from engine import t_ppf


def mean(values):
    return sum(values) / len(values) if values else None


def variance(values):
    n = len(values)
    if n < 2:
        return None
    m = sum(values) / n
    return sum((x - m) ** 2 for x in values) / (n - 1)


def sd(values):
    v = variance(values)
    return math.sqrt(v) if v is not None else None


def sem(values):
    s = sd(values)
    n = len(values)
    return s / math.sqrt(n) if s is not None and n else None


def ci(values, level=0.95):
    """Student-t confidence interval half-width for the mean."""
    n = len(values)
    s = sd(values)
    if s is None or n < 2:
        return None
    t = t_ppf(0.5 + level / 2.0, n - 1)
    return t * s / math.sqrt(n)


def median(values):
    n = len(values)
    if not n:
        return None
    s = sorted(values)
    mid = n // 2
    return s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2.0


def quartiles(values):
    """Return (q1, q2, q3) with linear interpolation (numpy 'linear' method)."""
    n = len(values)
    if not n:
        return (None, None, None)

    def q(p):
        s = sorted(values)
        pos = (n - 1) * p
        lo = int(math.floor(pos))
        hi = int(math.ceil(pos))
        if lo == hi:
            return s[lo]
        return s[lo] * (1 - (pos - lo)) + s[hi] * (pos - lo)
    return (q(0.25), q(0.5), q(0.75))


def iqr(values):
    q1, _q2, q3 = quartiles(values)
    return (q3 - q1) if q1 is not None else None


def error_bar(values, kind="sd", level=0.95):
    """Half-width of the requested error bar. kind in {sd, sem, ci}."""
    if kind == "sd":
        return sd(values)
    if kind == "sem":
        return sem(values)
    if kind == "ci":
        return ci(values, level)
    raise ValueError("kind must be sd, sem or ci")


def fmt(v, digits=4):
    if v is None:
        return "n/a"
    try:
        return ("%%.%dg" % digits) % v
    except (TypeError, ValueError):
        return str(v)
