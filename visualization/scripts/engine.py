"""Pure-standard-library statistical distributions.

This module is the numerical backbone of the statistics skill. It implements,
without any dependency on scipy/numpy:

  - normal CDF / PDF / quantile
  - regularized incomplete gamma P(a, x) and incomplete beta I_x(a, b)
  - Student t, F and chi-square CDF and quantiles

Only the Python ``math`` module is used for the elementary special functions
(erf, lgamma), which are part of the standard library and available on every
supported CPython. The cumulative distributions and quantiles themselves are
implemented here, and their numerical accuracy is cross-checked against scipy
in ``tests/run_checks.py`` to a tolerance of 1e-6 (in practice the backbone
reaches ~1e-12 on the checked grid).

Conventions:

  - CDFs are lower-tail probabilities P(X <= x).
  - Quantiles are the lower-tail inverse: ppf(p) = x with cdf(x) = p.
  - All functions raise ValueError on non-positive degrees of freedom.
"""

import math

__all__ = [
    "normal_pdf", "normal_cdf", "normal_ppf",
    "gammainc", "gammaincc", "betainc",
    "t_cdf", "t_ppf", "f_cdf", "f_ppf", "chi2_cdf", "chi2_ppf",
    "invert_monotonic",
]

_EPS = 3.0e-14
_FPMIN = 1.0e-300
_MAXIT = 10000
_SQRT2 = math.sqrt(2.0)
_SQRT_2PI = math.sqrt(2.0 * math.pi)


# --------------------------------------------------------------------------
# Normal distribution
# --------------------------------------------------------------------------
def normal_pdf(x):
    return math.exp(-0.5 * x * x) / _SQRT_2PI


def normal_cdf(x):
    # Use erfc for the lower tail: "0.5*(1+erf)" cancels catastrophically in
    # the far tail and would lose ~7 digits of relative accuracy at p ~ 1e-10.
    if x >= 0.0:
        return 0.5 * (1.0 + math.erf(x / _SQRT2))
    return 0.5 * math.erfc(-x / _SQRT2)


# Coefficients of Peter J. Acklam's rational approximation to the inverse
# normal CDF (relative error ~1.15e-9), polished with Newton steps below.
_ACK_A = (-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
          1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00)
_ACK_B = (-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
          6.680131188771972e+01, -1.328068155288572e+01)
_ACK_C = (-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
          -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00)
_ACK_D = (7.784695709041462e-03, 3.224671290700398e-01,
          2.445134137142996e+00, 3.754408661907416e+00)
_ACK_PLOW = 0.02425
_ACK_PHIGH = 1.0 - _ACK_PLOW


def normal_ppf(p):
    if not (0.0 < p < 1.0):
        if p == 0.0:
            return -math.inf
        if p == 1.0:
            return math.inf
        raise ValueError("probability must be in (0, 1)")
    if p < _ACK_PLOW:
        q = math.sqrt(-2.0 * math.log(p))
        num = (((((_ACK_C[0] * q + _ACK_C[1]) * q + _ACK_C[2]) * q
                 + _ACK_C[3]) * q + _ACK_C[4]) * q + _ACK_C[5])
        den = (((_ACK_D[0] * q + _ACK_D[1]) * q + _ACK_D[2]) * q + _ACK_D[3]) * q + 1.0
        x = num / den
    elif p <= _ACK_PHIGH:
        q = p - 0.5
        r = q * q
        num = (((((_ACK_A[0] * r + _ACK_A[1]) * r + _ACK_A[2]) * r
                 + _ACK_A[3]) * r + _ACK_A[4]) * r + _ACK_A[5]) * q
        den = ((((_ACK_B[0] * r + _ACK_B[1]) * r + _ACK_B[2]) * r
                + _ACK_B[3]) * r + _ACK_B[4]) * r + 1.0
        x = num / den
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        num = (((((_ACK_C[0] * q + _ACK_C[1]) * q + _ACK_C[2]) * q
                 + _ACK_C[3]) * q + _ACK_C[4]) * q + _ACK_C[5])
        den = (((_ACK_D[0] * q + _ACK_D[1]) * q + _ACK_D[2]) * q + _ACK_D[3]) * q + 1.0
        x = -num / den
    # Two Newton steps using the exact CDF/PDF polish the result toward
    # machine precision and turn any approximation error into a negligible one.
    for _ in range(3):
        err = (normal_cdf(x) - p) / normal_pdf(x)
        x -= err
        if abs(err) < 1e-15:
            break
    return x


# --------------------------------------------------------------------------
# Incomplete gamma
# --------------------------------------------------------------------------
def gammainc(a, x):
    """Lower regularized incomplete gamma P(a, x)."""
    if a <= 0.0:
        raise ValueError("shape parameter a must be > 0")
    if x < 0.0:
        raise ValueError("x must be >= 0")
    if x == 0.0:
        return 0.0
    if x < a + 1.0:
        return _gser(a, x)
    return 1.0 - _gcf(a, x)


def gammaincc(a, x):
    """Upper regularized incomplete gamma Q(a, x) = 1 - P(a, x)."""
    if x == 0.0:
        return 1.0
    if x < a + 1.0:
        return 1.0 - _gser(a, x)
    return _gcf(a, x)


def _gser(a, x):
    gln = math.lgamma(a)
    ap = a
    total = 1.0 / a
    delta = total
    for _ in range(_MAXIT):
        ap += 1.0
        delta *= x / ap
        total += delta
        if abs(delta) < abs(total) * _EPS:
            break
    return total * math.exp(-x + a * math.log(x) - gln)


def _gcf(a, x):
    gln = math.lgamma(a)
    b = x + 1.0 - a
    c = 1.0 / _FPMIN
    d = 1.0 / b
    h = d
    for i in range(1, _MAXIT + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = b + an / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return math.exp(-x + a * math.log(x) - gln) * h


# --------------------------------------------------------------------------
# Incomplete beta
# --------------------------------------------------------------------------
def betainc(a, b, x):
    """Regularized incomplete beta I_x(a, b)."""
    if a <= 0.0 or b <= 0.0:
        raise ValueError("shape parameters a, b must be > 0")
    if not (0.0 <= x <= 1.0):
        raise ValueError("x must be in [0, 1]")
    if x == 0.0:
        return 0.0
    if x == 1.0:
        return 1.0
    bt = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                  + a * math.log(x) + b * math.log(1.0 - x))
    if x < (a + 1.0) / (a + b + 2.0):
        return bt * _betacf(a, b, x) / a
    return 1.0 - bt * _betacf(b, a, 1.0 - x) / b


def _betacf(a, b, x):
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _FPMIN:
        d = _FPMIN
    d = 1.0 / d
    h = d
    for m in range(1, _MAXIT + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _FPMIN:
            d = _FPMIN
        c = 1.0 + aa / c
        if abs(c) < _FPMIN:
            c = _FPMIN
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


# --------------------------------------------------------------------------
# Student t
# --------------------------------------------------------------------------
def t_cdf(t, df):
    if df <= 0.0:
        raise ValueError("df must be > 0")
    x = df / (df + t * t)
    if t >= 0.0:
        return 1.0 - 0.5 * betainc(df / 2.0, 0.5, x)
    return 0.5 * betainc(df / 2.0, 0.5, x)


def t_ppf(p, df):
    if df <= 0.0:
        raise ValueError("df must be > 0")
    if not (0.0 < p < 1.0):
        raise ValueError("probability must be in (0, 1)")
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -t_ppf(1.0 - p, df)
    # p > 0.5: find positive t with P(T <= t) = p.
    return invert_monotonic(lambda t: t_cdf(t, df), p, 0.0, 1.0)


# --------------------------------------------------------------------------
# F
# --------------------------------------------------------------------------
def f_cdf(x, df1, df2):
    if df1 <= 0.0 or df2 <= 0.0:
        raise ValueError("degrees of freedom must be > 0")
    if x <= 0.0:
        return 0.0
    z = df1 * x / (df1 * x + df2)
    return betainc(df1 / 2.0, df2 / 2.0, z)


def f_ppf(p, df1, df2):
    if df1 <= 0.0 or df2 <= 0.0:
        raise ValueError("degrees of freedom must be > 0")
    if not (0.0 < p < 1.0):
        raise ValueError("probability must be in (0, 1)")
    return invert_monotonic(lambda x: f_cdf(x, df1, df2), p, 0.0, 1.0)


# --------------------------------------------------------------------------
# Chi-square
# --------------------------------------------------------------------------
def chi2_cdf(x, df):
    if df <= 0.0:
        raise ValueError("df must be > 0")
    if x <= 0.0:
        return 0.0
    return gammainc(df / 2.0, x / 2.0)


def chi2_ppf(p, df):
    if df <= 0.0:
        raise ValueError("df must be > 0")
    if not (0.0 < p < 1.0):
        raise ValueError("probability must be in (0, 1)")
    return invert_monotonic(lambda x: chi2_cdf(x, df), p, 0.0, 1.0)


# --------------------------------------------------------------------------
# Generic monotonic inversion
# --------------------------------------------------------------------------
def invert_monotonic(cdf, target, lo, hi, tol=1e-13, max_expansions=200):
    """Invert a strictly increasing ``cdf`` at ``target`` by bracketed bisection.

    The lower bound ``lo`` must satisfy cdf(lo) < target; the upper bound is
    expanded geometrically until it brackets the root, then bisected. This keeps
    the inversion robust across the whole tail without a hand-tuned bracket.
    """
    flo = cdf(lo)
    if flo > target:
        raise ValueError("lower bound already brackets the target")
    for _ in range(max_expansions):
        fhi = cdf(hi)
        if fhi >= target:
            break
        lo, flo = hi, fhi
        hi *= 2.0
    else:
        raise RuntimeError("failed to bracket the quantile")
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if cdf(mid) < target:
            lo = mid
        else:
            hi = mid
        if hi - lo < tol * max(1.0, abs(mid)):
            return (lo + hi) / 2.0
    return (lo + hi) / 2.0
