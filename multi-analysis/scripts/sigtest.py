"""Compact significance tests for figure annotation.

Only what a figure needs: a two-group test (Welch t with a Mann-Whitney fallback
when a group departs from normality), D'Agostino-Pearson normality, Holm
correction, and a p-value -> star converter. The formulas are the same ones the
statistics skill cross-validated against scipy; they use the local ``engine``.
"""

import math

from engine import chi2_cdf, normal_cdf, t_cdf


def mean(v):
    return sum(v) / len(v) if v else None


def variance(v):
    n = len(v)
    if n < 2:
        return None
    m = sum(v) / n
    return sum((x - m) ** 2 for x in v) / (n - 1)


def _moment(v, order):
    m = sum(v) / len(v)
    return sum((x - m) ** order for x in v) / len(v)


def skewness(v):
    m2 = _moment(v, 2)
    return None if m2 <= 0 else _moment(v, 3) / m2 ** 1.5


def dagostino_pearson(v):
    """D'Agostino-Pearson K^2; returns None below n=8 or for constant data."""
    n = len(v)
    if n < 8:
        return None
    m2 = _moment(v, 2)
    if m2 <= 0:
        return None
    b2 = skewness(v)
    y = b2 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = (3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3)
             / ((n - 2.0) * (n + 5) * (n + 7) * (n + 9)))
    w2 = -1 + math.sqrt(2 * (beta2 - 1))
    delta = 1 / math.sqrt(0.5 * math.log(w2))
    alpha = math.sqrt(2.0 / (w2 - 1))
    y = 1.0 if y == 0 else y
    z1 = delta * math.log(y / alpha + math.sqrt((y / alpha) ** 2 + 1))
    # kurtosis z (Anscombe-Glynn)
    b2k = _moment(v, 4) / m2 ** 2
    e = 3.0 * (n - 1) / (n + 1)
    varb2 = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (b2k - e) / math.sqrt(varb2)
    sqrtbeta1 = (6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9))
                 * math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3))))
    a = 6.0 + 8.0 / sqrtbeta1 * (2.0 / sqrtbeta1 + math.sqrt(1 + 4.0 / sqrtbeta1 ** 2))
    denom = 1 + x * math.sqrt(2 / (a - 4.0))
    sign = -1.0 if denom < 0 else 1.0
    term2 = sign * (abs((1 - 2.0 / a) / abs(denom))) ** (1.0 / 3.0)
    z2 = (1 - 2 / (9.0 * a) - term2) / math.sqrt(2 / (9.0 * a))
    statistic = z1 * z1 + z2 * z2
    return {"statistic": statistic, "pvalue": 1.0 - chi2_cdf(statistic, 2.0)}


def welch_t(a, b):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    se = math.sqrt(va / na + vb / nb)
    df = (va / na + vb / nb) ** 2 / ((va / na) ** 2 / (na - 1)
                                    + (vb / nb) ** 2 / (nb - 1))
    t = (ma - mb) / se
    return 2.0 * (1.0 - t_cdf(abs(t), df))


def _average_ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    ranks = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def mann_whitney(a, b):
    na, nb = len(a), len(b)
    if not na or not nb:
        return None
    combined = list(a) + list(b)
    ranks = _average_ranks(combined)
    r1 = sum(ranks[:na])
    u1 = r1 - na * (na + 1) / 2.0
    n = na + nb
    mu = na * nb / 2.0
    sigma = math.sqrt(na * nb * (n + 1) / 12.0)
    if sigma <= 0:
        return None
    numerator = u1 - mu
    sign = 1.0 if numerator >= 0 else -1.0
    z = (numerator - 0.5 * sign) / sigma
    return 2.0 * (1.0 - normal_cdf(abs(z)))


def two_group_test(a, b, alpha=0.05):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    normal = True
    if na >= 8 and nb >= 8:
        ra = dagostino_pearson(a)
        rb = dagostino_pearson(b)
        normal = (ra and rb and ra["pvalue"] >= alpha and rb["pvalue"] >= alpha)
    if normal:
        return {"method": "welch-t", "pvalue": welch_t(a, b)}
    return {"method": "mann-whitney-u", "pvalue": mann_whitney(a, b)}


def holm(pvalues):
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        prev = max(prev, pvalues[idx] * (m - rank))
        adjusted[idx] = min(1.0, prev)
    return adjusted


def stars(p):
    if p is None:
        return ""
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"
