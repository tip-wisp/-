"""Descriptive statistics, hypothesis tests, effect sizes and corrections.

Pure standard library. The only numerical dependency is ``engine`` (also
standard library). Every quantity produced here is cross-checked against scipy
in ``tests/run_checks.py``: distribution quantiles and exact test statistics to
1e-8, asymptotic p-values to a documented looser tolerance.

Conventions throughout:

  - ``sample`` is a sequence of floats; NaN/None are stripped by the caller
    (the pipeline counts and discloses them before calling in here).
  - Tests return a dict with at least ``method``, ``statistic``, ``pvalue``;
    effect sizes are returned separately so a result never loses the raw test.
  - p-values are two-sided unless the function name says otherwise.
"""

import math
import random

from engine import (chi2_cdf, chi2_ppf, f_cdf, f_ppf, normal_cdf, normal_ppf,
                    t_cdf, t_ppf)


# --------------------------------------------------------------------------
# 1. Moments and descriptive statistics
# --------------------------------------------------------------------------
def _moment(values, order):
    n = len(values)
    m = sum(values) / n
    return sum((x - m) ** order for x in values) / n


def mean(values):
    return sum(values) / len(values) if len(values) else None


def variance(values, ddof=1):
    n = len(values)
    if n <= ddof:
        return None
    m = sum(values) / n
    return sum((x - m) ** 2 for x in values) / (n - ddof)


def std(values, ddof=1):
    v = variance(values, ddof)
    return math.sqrt(v) if v is not None else None


def sem(values):
    s = std(values)
    n = len(values)
    return (s / math.sqrt(n)) if s is not None and n else None


def skewness(values):
    """Biased Fisher-Pearson skewness g1 = m3 / m2^(3/2)."""
    n = len(values)
    if n < 3:
        return None
    m2 = _moment(values, 2)
    if m2 <= 0.0:
        return None
    return _moment(values, 3) / m2 ** 1.5


def kurtosis(values):
    """Fisher (excess) kurtosis g2 = m4 / m2^2 - 3."""
    n = len(values)
    if n < 4:
        return None
    m2 = _moment(values, 2)
    if m2 <= 0.0:
        return None
    return _moment(values, 4) / m2 ** 2 - 3.0


def median(values):
    n = len(values)
    if not n:
        return None
    s = sorted(values)
    mid = n // 2
    if n % 2:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2.0


def quantile(values, p):
    """Linear-interpolation quantile (numpy 'linear' method)."""
    n = len(values)
    if n == 0:
        return None
    s = sorted(values)
    pos = (n - 1) * p
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    frac = pos - lo
    return s[lo] * (1 - frac) + s[hi] * frac


def iqr(values):
    if len(values) == 0:
        return None
    return quantile(values, 0.75) - quantile(values, 0.25)


def ci_mean(values, alpha=0.05):
    """t-based confidence interval for the mean (assumes approximate normality)."""
    n = len(values)
    if n < 2:
        return (None, None)
    s = std(values)
    if s is None or s == 0:
        m = mean(values)
        return (m, m)
    crit = t_ppf(1 - alpha / 2.0, n - 1)
    m = mean(values)
    se = s / math.sqrt(n)
    return (m - crit * se, m + crit * se)


def describe(values, alpha=0.05):
    q1 = quantile(values, 0.25)
    q3 = quantile(values, 0.75)
    ci = ci_mean(values, alpha)
    return {
        "n": len(values),
        "mean": mean(values),
        "sd": std(values),
        "sem": sem(values),
        "median": median(values),
        "q1": q1,
        "q3": q3,
        "iqr": (q3 - q1) if (q1 is not None and q3 is not None) else None,
        "min": min(values) if len(values) else None,
        "max": max(values) if len(values) else None,
        "skewness": skewness(values),
        "kurtosis": kurtosis(values),
        "ci_mean_95": [ci[0], ci[1]],
        "ci_mean_level": 1 - alpha,
    }


# --------------------------------------------------------------------------
# 2. Normality: D'Agostino-Pearson omnibus test
# --------------------------------------------------------------------------
def _skewtest_z(values):
    n = len(values)
    b2 = skewness(values)  # biased g1
    y = b2 * math.sqrt((n + 1) * (n + 3) / (6.0 * (n - 2)))
    beta2 = (3.0 * (n * n + 27 * n - 70) * (n + 1) * (n + 3)
             / ((n - 2.0) * (n + 5) * (n + 7) * (n + 9)))
    w2 = -1 + math.sqrt(2 * (beta2 - 1))
    delta = 1 / math.sqrt(0.5 * math.log(w2))
    alpha = math.sqrt(2.0 / (w2 - 1))
    y = 1.0 if y == 0 else y
    return delta * math.log(y / alpha + math.sqrt((y / alpha) ** 2 + 1))


def _kurtosistest_z(values):
    n = len(values)
    m2 = _moment(values, 2)
    b2 = _moment(values, 4) / m2 ** 2  # Pearson (non-excess) kurtosis
    e = 3.0 * (n - 1) / (n + 1)
    varb2 = 24.0 * n * (n - 2) * (n - 3) / ((n + 1) ** 2 * (n + 3) * (n + 5))
    x = (b2 - e) / math.sqrt(varb2)
    sqrtbeta1 = (6.0 * (n * n - 5 * n + 2) / ((n + 7) * (n + 9))
                 * math.sqrt(6.0 * (n + 3) * (n + 5) / (n * (n - 2) * (n - 3))))
    a = 6.0 + 8.0 / sqrtbeta1 * (2.0 / sqrtbeta1 + math.sqrt(1 + 4.0 / sqrtbeta1 ** 2))
    term1 = 1 - 2 / (9.0 * a)
    denom = 1 + x * math.sqrt(2 / (a - 4.0))
    sign = -1.0 if denom < 0 else 1.0
    if denom == 0.0:
        return None
    term2 = sign * (abs((1 - 2.0 / a) / abs(denom))) ** (1.0 / 3.0)
    return (term1 - term2) / math.sqrt(2 / (9.0 * a))


def dagostino_pearson(values):
    """D'Agostino-Pearson K^2 omnibus normality test.

    Requires n >= 8 (the standard bound for the underlying transforms). Returns
    ``None`` when the sample is too small or degenerate so the caller can route
    to a non-parametric test instead of manufacturing a p-value.
    """
    n = len(values)
    if n < 8:
        return None
    m2 = _moment(values, 2)
    if m2 <= 0.0:
        return None
    z1 = _skewtest_z(values)
    z2 = _kurtosistest_z(values)
    if z2 is None:
        return None
    statistic = z1 * z1 + z2 * z2
    pvalue = 1.0 - chi2_cdf(statistic, 2.0)
    return {"method": "dagostino-pearson",
            "statistic": statistic, "pvalue": pvalue,
            "df": 2.0, "z_skewness": z1, "z_kurtosis": z2}


# --------------------------------------------------------------------------
# 3. Homogeneity of variance: Levene / Brown-Forsythe
# --------------------------------------------------------------------------
def _z_scores(values, center):
    c = median(values) if center == "median" else mean(values)
    return [abs(x - c) for x in values]


def levene(groups, center="median"):
    """Levene test (center='mean') or Brown-Forsythe (center='median').

    ``groups`` is an iterable of value lists. Returns W, p, df1, df2.
    """
    groups = [list(g) for g in groups if list(g)]
    k = len(groups)
    if k < 2:
        return None
    n_total = sum(len(g) for g in groups)
    z_groups = [_z_scores(g, center) for g in groups]
    zbar_i = [mean(z) for z in z_groups]
    grand = sum(z for zg in z_groups for z in zg) / n_total
    ss_between = sum(len(z) * (zi - grand) ** 2 for zi, z in zip(zbar_i, z_groups))
    ss_within = sum(
        (z - zi) ** 2 for zi, zg in zip(zbar_i, z_groups) for z in zg)
    df1 = k - 1
    df2 = n_total - k
    if ss_within <= 0.0 or df2 <= 0:
        return None
    w = (ss_between / df1) / (ss_within / df2)
    p = 1.0 - f_cdf(w, df1, df2)
    return {"method": "levene" if center == "mean" else "brown-forsythe",
            "center": center, "statistic": w, "pvalue": p,
            "df1": df1, "df2": df2}


# --------------------------------------------------------------------------
# 4. Outlier flags (values are kept, never deleted silently)
# --------------------------------------------------------------------------
def tukey_fences(values):
    if len(values) < 4:
        return (None, None)
    q1 = quantile(values, 0.25)
    q3 = quantile(values, 0.75)
    spread = q3 - q1
    return (q1 - 1.5 * spread, q3 + 1.5 * spread)


def mad(values):
    med = median(values)
    if med is None:
        return None
    return median([abs(x - med) for x in values])


def outlier_flags(values):
    """Return a list of {value, method, reason}; the value is kept."""
    flags = []
    lo, hi = tukey_fences(values)
    if lo is not None:
        for v in values:
            if v < lo or v > hi:
                flags.append({"value": v, "method": "tukey_1.5iqr",
                              "reason": "outside Tukey fences", "kept": True})
    m = mad(values)
    if m is not None and m > 0:
        med = median(values)
        cutoff = 3.5 * 1.4826 * m
        for v in values:
            if abs(v - med) > cutoff:
                if not any(f["value"] == v for f in flags):
                    flags.append({"value": v, "method": "mad_3.5",
                                  "reason": "outside 3.5 MAD", "kept": True})
    return flags


# --------------------------------------------------------------------------
# 5. Ranks with ties
# --------------------------------------------------------------------------
def _average_ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0  # 1-based average rank
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def _tie_correction(values):
    """Sum of (t^3 - t) over tied groups."""
    s = sorted(values)
    total = 0.0
    i = 0
    n = len(s)
    while i < n:
        j = i
        while j + 1 < n and s[j + 1] == s[i]:
            j += 1
        t = j - i + 1
        total += t ** 3 - t
        i = j + 1
    return total


# --------------------------------------------------------------------------
# 6. Hypothesis tests
# --------------------------------------------------------------------------
def ttest_ind(a, b, equal_var=True):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    ma, mb = mean(a), mean(b)
    va, vb = variance(a), variance(b)
    if va is None or vb is None:
        return None
    if equal_var:
        sp = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
        se = math.sqrt(sp * (1.0 / na + 1.0 / nb))
        df = na + nb - 2
        method = "student-t"
    else:
        se = math.sqrt(va / na + vb / nb)
        num = (va / na + vb / nb) ** 2
        den = (va / na) ** 2 / (na - 1) + (vb / nb) ** 2 / (nb - 1)
        df = num / den
        method = "welch-t"
    t = (ma - mb) / se
    p = 2.0 * (1.0 - t_cdf(abs(t), df))
    return {"method": method, "statistic": t, "pvalue": p, "df": df,
            "mean_diff": ma - mb, "n1": na, "n2": nb}


def mannwhitneyu(a, b, alternative="two-sided"):
    na, nb = len(a), len(b)
    if na == 0 or nb == 0:
        return None
    combined = list(a) + list(b)
    ranks = _average_ranks(combined)
    r1 = sum(ranks[:na])
    u1 = r1 - na * (na + 1) / 2.0          # scipy convention: U for sample a
    u2 = na * nb - u1
    n = na + nb
    mu = na * nb / 2.0
    tie = _tie_correction(combined)
    sigma = math.sqrt(na * nb / 12.0 * ((n + 1) - tie / (n * (n - 1))))
    if sigma <= 0:
        return None
    # Continuity correction always pulls the statistic toward the centre.
    numerator = u1 - mu
    sign = 1.0 if numerator >= 0 else -1.0
    numerator -= 0.5 * sign
    z = numerator / sigma
    if alternative == "greater":
        p = 1.0 - normal_cdf(z)
    elif alternative == "less":
        p = normal_cdf(z)
    else:
        p = 2.0 * (1.0 - normal_cdf(abs(z)))
    return {"method": "mann-whitney-u", "statistic": u1, "pvalue": p,
            "u1": u1, "u2": u2, "n1": na, "n2": nb,
            "z": z, "alternative": alternative}


def ttest_rel(a, b):
    n = len(a)
    if n < 2 or len(b) != n:
        return None
    d = [x - y for x, y in zip(a, b)]
    md = mean(d)
    sd = std(d)
    if sd == 0:
        return None
    t = md / (sd / math.sqrt(n))
    p = 2.0 * (1.0 - t_cdf(abs(t), n - 1))
    return {"method": "paired-t", "statistic": t, "pvalue": p, "df": n - 1,
            "mean_diff": md, "n_pairs": n}


def wilcoxon(a, b, zero_method="wilcox", correction=True):
    n = len(a)
    if n < 1 or len(b) != n:
        return None
    d = [x - y for x, y in zip(a, b)]
    d = [v for v in d if v != 0.0]
    nn = len(d)
    if nn == 0:
        return None
    absd = [abs(v) for v in d]
    ranks = _average_ranks(absd)
    t_plus = sum(r for r, v in zip(ranks, d) if v > 0)
    t_minus = sum(r for r, v in zip(ranks, d) if v < 0)
    statistic = min(t_plus, t_minus)
    mu = nn * (nn + 1) / 4.0
    tie = _tie_correction(absd)
    sigma = math.sqrt(nn * (nn + 1) * (2 * nn + 1) / 24.0 - tie / 48.0)
    if sigma <= 0:
        return None
    corr = 0.5 if correction else 0.0
    if statistic > mu:
        corr = -corr
    z = (statistic - mu + corr) / sigma
    p = 2.0 * (1.0 - normal_cdf(abs(z)))
    return {"method": "wilcoxon-signed-rank", "statistic": statistic,
            "pvalue": p, "z": z, "n_nonzero": nn,
            "t_plus": t_plus, "t_minus": t_minus}


def f_oneway(groups):
    groups = [list(g) for g in groups if list(g)]
    k = len(groups)
    if k < 2:
        return None
    n_total = sum(len(g) for g in groups)
    grand = sum(sum(g) for g in groups) / n_total
    ss_between = sum(len(g) * (mean(g) - grand) ** 2 for g in groups)
    ss_within = sum((x - mean(g)) ** 2 for g in groups for x in g)
    df_between = k - 1
    df_within = n_total - k
    if ss_within <= 0.0 or df_within <= 0:
        return None
    f = (ss_between / df_between) / (ss_within / df_within)
    p = 1.0 - f_cdf(f, df_between, df_within)
    return {"method": "one-way-anova", "statistic": f, "pvalue": p,
            "df_between": df_between, "df_within": df_within,
            "ss_between": ss_between, "ss_within": ss_within,
            "k": k, "n_total": n_total}


def welch_anova(groups):
    groups = [list(g) for g in groups if list(g)]
    k = len(groups)
    if k < 2:
        return None
    means = [mean(g) for g in groups]
    vars_ = [variance(g) for g in groups]
    if any(v is None or v <= 0 for v in vars_):
        return None
    w = [len(g) / v for g, v in zip(groups, vars_)]
    wsum = sum(w)
    xbar = sum(wi * mi for wi, mi in zip(w, means)) / wsum
    ss_between = sum(wi * (mi - xbar) ** 2 for wi, mi in zip(w, means))
    lam = sum((1 - wi / wsum) ** 2 / (len(g) - 1)
              for wi, g in zip(w, groups))
    f = (ss_between / (k - 1)) / (1 + 2 * (k - 2) / (k * k - 1) * lam)
    df1 = k - 1
    df2 = (k * k - 1) / (3 * lam) if lam > 0 else None
    if df2 is None:
        return None
    p = 1.0 - f_cdf(f, df1, df2)
    return {"method": "welch-anova", "statistic": f, "pvalue": p,
            "df1": df1, "df2": df2, "k": k}


def kruskal(groups):
    groups = [list(g) for g in groups if list(g)]
    k = len(groups)
    if k < 2:
        return None
    n_total = sum(len(g) for g in groups)
    all_vals = [x for g in groups for x in g]
    ranks = _average_ranks(all_vals)
    offset = 0
    rank_sums = []
    for g in groups:
        rank_sums.append(sum(ranks[offset:offset + len(g)]))
        offset += len(g)
    h = 12.0 / (n_total * (n_total + 1)) * sum(
        rs ** 2 / len(g) for rs, g in zip(rank_sums, groups)) - 3 * (n_total + 1)
    tie = _tie_correction(all_vals)
    if tie > 0:
        h = h / (1 - tie / (n_total ** 3 - n_total))
    p = 1.0 - chi2_cdf(h, k - 1)
    return {"method": "kruskal-wallis", "statistic": h, "pvalue": p,
            "df": k - 1, "k": k, "n_total": n_total}


def chi2_contingency(table):
    """``table`` is a list of rows (lists of observed counts)."""
    rows = [list(r) for r in table]
    n_rows = len(rows)
    if n_rows < 2:
        return None
    n_cols = len(rows[0])
    if n_cols < 2 or any(len(r) != n_cols for r in rows):
        return None
    n = sum(sum(r) for r in rows)
    if n == 0:
        return None
    row_sum = [sum(r) for r in rows]
    col_sum = [sum(rows[i][j] for i in range(n_rows)) for j in range(n_cols)]
    statistic = 0.0
    for i in range(n_rows):
        for j in range(n_cols):
            expected = row_sum[i] * col_sum[j] / n
            if expected > 0:
                statistic += (rows[i][j] - expected) ** 2 / expected
    df = (n_rows - 1) * (n_cols - 1)
    p = 1.0 - chi2_cdf(statistic, df)
    return {"method": "chi2-independence", "statistic": statistic, "pvalue": p,
            "df": df, "n": n}


def pearsonr(x, y):
    n = len(x)
    if n < 3 or len(y) != n:
        return None
    sx = std(x)
    sy = std(y)
    if sx == 0 or sy == 0:
        return None
    mx, my = mean(x), mean(y)
    r = sum((a - mx) * (b - my) for a, b in zip(x, y)) / ((n - 1) * sx * sy)
    r = max(-1.0, min(1.0, r))
    if abs(r) >= 1.0 - 1e-15:
        return {"method": "pearson-r", "statistic": r, "pvalue": 0.0,
                "df": n - 2, "n": n}
    t = r * math.sqrt((n - 2) / (1 - r * r))
    p = 2.0 * (1.0 - t_cdf(abs(t), n - 2))
    return {"method": "pearson-r", "statistic": r, "pvalue": p, "df": n - 2, "n": n}


def spearmanr(x, y):
    n = len(x)
    if n < 3 or len(y) != n:
        return None
    rx = _average_ranks(list(x))
    ry = _average_ranks(list(y))
    return pearsonr(rx, ry)


# --------------------------------------------------------------------------
# 7. Effect sizes with confidence intervals
# --------------------------------------------------------------------------
def _pooled_sd(a, b):
    na, nb = len(a), len(b)
    va, vb = variance(a), variance(b)
    if na + nb <= 2 or va is None or vb is None:
        return None
    return math.sqrt(((na - 1) * va + (nb - 1) * vb) / (na + nb - 2))


def cohen_d(a, b, ci=0.95):
    na, nb = len(a), len(b)
    sp = _pooled_sd(a, b)
    if sp is None or sp == 0:
        return None
    d = (mean(a) - mean(b)) / sp
    z = normal_ppf(0.5 + ci / 2.0)
    se = math.sqrt((na + nb) / (na * nb) + d * d / (2 * (na + nb)))
    return {"name": "cohens-d", "value": d, "ci": [d - z * se, d + z * se],
            "ci_level": ci, "ci_method": "hedges-olkin-large-sample",
            "direction": "a - b"}


def hedges_g(a, b, ci=0.95):
    na, nb = len(a), len(b)
    df = na + nb - 2
    d = cohen_d(a, b, ci)
    if d is None or df <= 1:
        return None
    j = 1 - 3 / (4 * df - 1)
    g = d["value"] * j
    lo = d["ci"][0] * j
    hi = d["ci"][1] * j
    return {"name": "hedges-g", "value": g, "ci": [lo, hi],
            "ci_level": ci, "ci_method": "hedges-olkin-large-sample",
            "correction_j": j, "direction": "a - b"}


def _omega_squared(f_oneway_result):
    k = f_oneway_result["k"]
    n = f_oneway_result["n_total"]
    ss_between = f_oneway_result["ss_between"]
    ss_within = f_oneway_result["ss_within"]
    df_between = f_oneway_result["df_between"]
    ms_within = ss_within / (n - k)
    omega2 = (ss_between - df_between * ms_within) / (ss_between + ss_within + ms_within)
    return omega2


def eta_squared(groups):
    res = f_oneway(groups)
    if res is None:
        return None
    eta2 = res["ss_between"] / (res["ss_between"] + res["ss_within"])
    omega2 = _omega_squared(res)
    return {"eta_squared": eta2, "omega_squared": omega2, "anova": res}


def cramers_v(table):
    res = chi2_contingency(table)
    if res is None:
        return None
    n_rows = len(table)
    n_cols = len(table[0])
    v = math.sqrt(res["statistic"] / (res["n"] * min(n_rows - 1, n_cols - 1)))
    return {"name": "cramers-v", "value": v, "chi2": res["statistic"],
            "n": res["n"]}


def rank_biserial(a, b):
    res = mannwhitneyu(a, b)
    if res is None:
        return None
    r = 2.0 * res["u1"] / (res["n1"] * res["n2"]) - 1.0
    return {"name": "rank-biserial", "value": r, "u1": res["u1"],
            "n1": res["n1"], "n2": res["n2"],
            "interpretation": "a > b tendency (+1 to -1)"}


# --------------------------------------------------------------------------
# 8. Bootstrap percentile confidence interval (fixed seed, reproducible)
# --------------------------------------------------------------------------
def bootstrap_ci(stat_fn, data, seed=0, n_boot=2000, alpha=0.05):
    """Percentile bootstrap CI of ``stat_fn(*data)``; ``data`` is a tuple of
    parallel lists. Fixed seed makes the interval byte-for-byte reproducible.
    """
    rng = random.Random(seed)
    idx = [list(range(len(data[0]))) for _ in data]
    n = len(data[0])
    estimates = []
    for _ in range(n_boot):
        draw = [rng.randrange(n) for _ in range(n)]
        sample = tuple([lst[i] for i in draw] for lst in data)
        try:
            val = stat_fn(*sample)
        except Exception:
            continue
        if val is not None:
            estimates.append(val)
    if len(estimates) < 10:
        return {"lo": None, "hi": None, "n_valid": len(estimates)}
    estimates.sort()
    lo_idx = int(math.floor(alpha / 2.0 * len(estimates)))
    hi_idx = int(math.ceil((1 - alpha / 2.0) * len(estimates))) - 1
    return {"lo": estimates[lo_idx], "hi": estimates[hi_idx],
            "n_boot": n_boot, "n_valid": len(estimates), "seed": seed}


# --------------------------------------------------------------------------
# 9. Multiple comparison corrections
# --------------------------------------------------------------------------
def holm(pvalues):
    """Holm-Bonferroni adjusted p-values (same order as input)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        cand = pvalues[idx] * (m - rank)
        prev = max(prev, cand)
        adjusted[idx] = min(1.0, prev)
    return adjusted


def benjamini_hochberg(pvalues):
    """Benjamini-Hochberg FDR-adjusted p-values (same order as input)."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: pvalues[i])
    adjusted = [0.0] * m
    prev = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        cand = pvalues[idx] * m / (rank + 1)
        prev = min(prev, cand)
        adjusted[idx] = min(1.0, prev)
    return adjusted
