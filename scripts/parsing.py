"""Value-level parsing primitives for the research data cleaning skill.

Standard library only: the graded runtime must not depend on pandas/scipy being
importable. Every function returns a note list so the caller can audit why a
value changed; nothing here silently swallows an input it could not interpret.
"""

import decimal
import re
import unicodedata
from datetime import datetime

# --------------------------------------------------------------------------
# Missing / censored value vocabulary
# --------------------------------------------------------------------------

# Values that mean "the measurement was attempted and nothing was detected".
NOT_DETECTED = {
    "nd", "n.d", "n.d.", "not detected", "notdetected", "no detect",
    "未检出", "未检测", "未测", "未检出(<lod)",
}

# Values that mean "the instrument reported a result below its detection limit".
BELOW_LOD = {"<lod", "< lod", "<dl", "< dl", "bdl", "b.d.l", "b.d.l."}

# Values that mean "the cell is empty in the transcription": never a measurement.
ENTRY_MISSING = {
    "", " ", "  ", "-", "--", "---", "—", "–", "?", "??",
    "na", "n/a", "n.a", "n.a.", "nan", "null", "none", "nil", "missing",
    "无", "空", "缺失", "未填", "待填", "nodata", "no data",
}

# Sentinels that encode a missing value as a number. Configurable per case via
# the dictionary's sentinel list; these are the common defaults only.
DEFAULT_NUMERIC_SENTINELS = {"-999", "-999.0", "-9999", "-9999.0", "-99999",
                             "9999", "99999", "-1e30", "1e30"}

# A true zero is a measurement, not a missing value. Kept separate on purpose:
# conflating 0 with "not detected" is the single most common cleaning error.
ZERO_TOKENS = {"0", "0.0", "0.00", "0.000", "+0", "-0"}


def classify_missing(raw, numeric_sentinels=None):
    """Classify a raw cell token as missing and, if so, why.

    Returns (is_missing, reason, detail). ``reason`` is one of
    ``not_detected``, ``below_lod``, ``entry_missing``, ``invalid_sentinel``,
    ``unparseable``; or None when the value is a real measurement.
    """
    if raw is None:
        return True, "entry_missing", "null cell"
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        s = repr(raw)
    else:
        s = str(raw)
    token = s.strip()
    low = token.lower()

    if low in ZERO_TOKENS or token == "0":
        return False, None, None
    if low in NOT_DETECTED:
        return True, "not_detected", "reported as not detected"
    if low in BELOW_LOD:
        return True, "below_lod", "reported below detection limit"
    if low in ENTRY_MISSING:
        return True, "entry_missing", "empty/placeholder cell"
    sentinels = numeric_sentinels if numeric_sentinels is not None else DEFAULT_NUMERIC_SENTINELS
    norm = re.sub(r"\s+", "", low)
    if norm in sentinels:
        return True, "invalid_sentinel", "numeric missing sentinel %s" % token
    return False, None, None


# --------------------------------------------------------------------------
# Encoding and whitespace repair
# --------------------------------------------------------------------------

_MOJIBAKE_MARKERS = ("Ã", "Â", "â€", "Ð", "Ñ", "ï»¿", "\ufffd", "Ã‚", "Ãƒ")


def _suspicion_score(s):
    return sum(s.count(m) for m in _MOJIBAKE_MARKERS)


def repair_text(raw):
    """Undo UTF-8-decoded-as-latin1/cp1252 damage. Returns (text, notes)."""
    if raw is None:
        return None, []
    if not isinstance(raw, str):
        return raw, []
    text = raw
    notes = []

    if text.startswith("\ufeff"):
        text = text.lstrip("\ufeff")
        notes.append("bom_stripped")

    if _suspicion_score(text):
        best, best_score = text, _suspicion_score(text)
        for enc in ("latin-1", "cp1252", "cp1251"):
            try:
                cand = text.encode(enc).decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
                continue
            score = _suspicion_score(cand)
            if score < best_score:
                best, best_score = cand, score
        if best != text:
            notes.append("mojibake_repaired")
            text = best

    if text != raw and not notes:
        notes.append("text_normalized")
    return text, notes


def normalize_whitespace(raw):
    """Collapse exotic spaces and pad characters without touching content."""
    if not isinstance(raw, str):
        return raw, []
    notes = []
    text = raw
    for ch, repl in (("\u00a0", " "), ("\u2007", " "), ("\u202f", " "),
                     ("\u2009", " "), ("\u200b", ""), ("\ufeff", "")):
        if ch in text:
            text = text.replace(ch, repl)
            notes.append("nonbreaking_space_removed" if ch == "\u00a0" else "invisible_char_removed")
    stripped = text.strip()
    if stripped != text:
        notes.append("whitespace_trimmed")
    text = re.sub(r"[ \t]{2,}", " ", stripped)
    return text, notes


# --------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------

_MINUS_VARIANTS = str.maketrans({
    "\u2212": "-", "\u2013": "-", "\u2014": "-", "\u2010": "-", "\u2011": "-",
    "\uff0d": "-", "+": "+",
})
_MULTIPLY = re.compile(r"(?:[×x*]\s*10\s*\^?\s*)([+-]?\d+)", re.IGNORECASE)
_SCI_SUFFIX = re.compile(r"[eE]([+-]?\d+)$")
_APPROX_PREFIX = ("~", "≈", "∼", "~")
_CENSOR_PREFIX = ("<", "≤", ">", "≥")


def parse_number(raw):
    """Parse a numeric cell. Returns (Decimal|None, info).

    ``info`` carries: ``operator`` (None/'<'/'<='/'>'/'>='), ``approx``,
    ``thousands_sep`` ('comma'/'dot'/'space'/None), ``decimal_sep``, and
    ``notes`` explaining any repair. Returns (None, info) when unparseable so
    the caller can flag rather than coerce.
    """
    info = {"operator": None, "approx": False, "thousands_sep": None,
            "decimal_sep": None, "notes": []}
    if raw is None or isinstance(raw, bool):
        return None, info
    if isinstance(raw, decimal.Decimal):
        return raw, info
    if isinstance(raw, int):
        return decimal.Decimal(raw), info
    if isinstance(raw, float):
        return decimal.Decimal(repr(raw)), info

    s = str(raw).strip()
    if not s:
        return None, info

    # censoring operators ("<0.01", "≤ 3") carry meaning; record then drop them
    for op in _CENSOR_PREFIX:
        if s.startswith(op):
            info["operator"] = {"<": "<", "≤": "<=", ">": ">", "≥": ">="}[op]
            s = s[len(op):].strip()
            info["notes"].append("censored_operator")
            break
    if s and s[0] in _APPROX_PREFIX:
        info["approx"] = True
        s = s[1:].strip()
        info["notes"].append("approx_prefix")
    if not s:
        return None, info

    s = s.translate(_MINUS_VARIANTS)

    # negative in accounting parentheses: (1.23)
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
        info["notes"].append("accounting_negative")

    # "1.2 x 10^3" / "1.2×10-4" -> scientific notation
    m = _MULTIPLY.search(s)
    if m:
        mantissa = s[: m.start()].strip()
        s = "%se%s" % (mantissa, m.group(1))
        info["notes"].append("scientific_notation")

    # strip a trailing unit so "12.5 mg/L" parses; caller reads the unit separately
    s = re.sub(r"[^\d\.\,\+\-eE]+$", "", s).strip()
    if not s:
        return None, info

    body = s.lstrip("+-")
    has_comma, has_dot = "," in body, "." in body
    if has_comma and has_dot:
        if body.rfind(",") > body.rfind("."):
            info["decimal_sep"], info["thousands_sep"] = ",", "dot"
            s = s.replace(".", "").replace(",", ".")
        else:
            info["decimal_sep"], info["thousands_sep"] = ".", "comma"
            s = s.replace(",", "")
    elif has_comma:
        head, _, tail = body.rpartition(",")
        if len(tail) == 3 and head and tail.isdigit() and len(head.replace(".", "")) <= 3:
            info["thousands_sep"] = "comma"
            s = s.replace(",", "")
        else:
            info["decimal_sep"] = ","
            s = s.replace(",", ".")
            info["notes"].append("decimal_comma")
    elif " " in body:
        # "1 234.5" / "1 234,5": space as thousands separator
        if re.match(r"^[+-]?\d{1,3}(\s\d{3})+([\.,]\d+)?$", s):
            info["thousands_sep"] = "space"
            s = s.replace(" ", "")
            info["notes"].append("space_thousands_sep")

    try:
        value = decimal.Decimal(s)
    except decimal.InvalidOperation:
        return None, info
    if not value.is_finite():
        return None, info
    return value, info


# --------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------

# dimension -> canonical base unit, and unit -> factor to that base
_DIMENSIONS = {
    "mass_concentration": ("g/L", {
        "g/l": decimal.Decimal("1"),
        "mg/l": decimal.Decimal("1e-3"),
        "ug/l": decimal.Decimal("1e-6"), "µg/l": decimal.Decimal("1e-6"),
        "μg/l": decimal.Decimal("1e-6"), "mcg/l": decimal.Decimal("1e-6"),
        "ng/l": decimal.Decimal("1e-9"),
        "ug/ml": decimal.Decimal("1e-3"), "µg/ml": decimal.Decimal("1e-3"),
        "μg/ml": decimal.Decimal("1e-3"), "mcg/ml": decimal.Decimal("1e-3"),
        "mg/ml": decimal.Decimal("1"), "ng/ml": decimal.Decimal("1e-6"),
        "ug/dl": decimal.Decimal("1e-5"), "µg/dl": decimal.Decimal("1e-5"),
        "mg/dl": decimal.Decimal("1e-2"), "mg/m3": decimal.Decimal("1e-6"),
        "ug/m3": decimal.Decimal("1e-9"), "µg/m3": decimal.Decimal("1e-9"),
    }),
    "molar_concentration": ("mol/L", {
        "mol/l": decimal.Decimal("1"), "m": decimal.Decimal("1"),
        "mmol/l": decimal.Decimal("1e-3"), "mm": decimal.Decimal("1e-3"),
        "umol/l": decimal.Decimal("1e-6"), "µm": decimal.Decimal("1e-6"),
        "μm": decimal.Decimal("1e-6"), "nm": decimal.Decimal("1e-9"),
        "pm": decimal.Decimal("1e-12"), "nm": decimal.Decimal("1e-9"),
    }),
    "mass": ("g", {
        "g": decimal.Decimal("1"), "kg": decimal.Decimal("1e3"),
        "mg": decimal.Decimal("1e-3"), "ug": decimal.Decimal("1e-6"),
        "µg": decimal.Decimal("1e-6"), "μg": decimal.Decimal("1e-6"),
        "ng": decimal.Decimal("1e-9"),
    }),
    "length": ("m", {
        "m": decimal.Decimal("1"), "km": decimal.Decimal("1e3"),
        "cm": decimal.Decimal("1e-2"), "mm": decimal.Decimal("1e-3"),
        "um": decimal.Decimal("1e-6"), "µm": decimal.Decimal("1e-6"),
        "μm": decimal.Decimal("1e-6"), "nm": decimal.Decimal("1e-9"),
        "a": decimal.Decimal("1e-10"), "å": decimal.Decimal("1e-10"),
    }),
    "temperature": ("K", {
        "k": decimal.Decimal("1"), "c": decimal.Decimal("1"),
        "°c": decimal.Decimal("1"), "f": decimal.Decimal("1"),
        "°f": decimal.Decimal("1"),
    }),
    "pressure": ("Pa", {
        "pa": decimal.Decimal("1"), "kpa": decimal.Decimal("1e3"),
        "mpa": decimal.Decimal("1e6"), "bar": decimal.Decimal("1e5"),
        "mbar": decimal.Decimal("1e2"), "atm": decimal.Decimal("101325"),
        "mmhg": decimal.Decimal("133.322387415"), "psi": decimal.Decimal("6894.757293168"),
    }),
    "energy": ("J", {
        "j": decimal.Decimal("1"), "kj": decimal.Decimal("1e3"),
        "mj": decimal.Decimal("1e6"), "ev": decimal.Decimal("1.602176634e-19"),
        "cal": decimal.Decimal("4.184"), "kcal": decimal.Decimal("4184"),
        "wh": decimal.Decimal("3600"), "kwh": decimal.Decimal("3.6e6"),
    }),
    "time": ("s", {
        "s": decimal.Decimal("1"), "sec": decimal.Decimal("1"),
        "min": decimal.Decimal("60"), "h": decimal.Decimal("3600"),
        "hr": decimal.Decimal("3600"), "d": decimal.Decimal("86400"),
        "day": decimal.Decimal("86400"),
    }),
    "ratio": ("1", {
        "%": decimal.Decimal("0.01"), "pct": decimal.Decimal("0.01"),
        "percent": decimal.Decimal("0.01"), "‰": decimal.Decimal("0.001"),
        "ppm": decimal.Decimal("1e-6"), "ppb": decimal.Decimal("1e-9"),
        "1": decimal.Decimal("1"),
    }),
}

_MU_VARIANTS = ("µ", "μ", "μ", "mc", "u")


def canonical_unit(raw):
    """Normalize a unit token: Greek mu variants, case, spaces, per-volume slash."""
    if raw is None:
        return None
    if not isinstance(raw, str):
        return None
    u = unicodedata.normalize("NFKC", raw).strip()
    u = u.replace("\u00b5", "µ").replace("\u03bc", "µ")
    u = re.sub(r"\s*/\s*", "/", u)
    u = re.sub(r"\s+", "", u)
    u = u.replace("·", "*")
    low = u.lower()
    return low


def find_dimension(unit):
    """Return (dimension, factor_to_base) or (None, None)."""
    if not unit:
        return None, None
    u = canonical_unit(unit)
    if u is None:
        return None, None
    for dim, (_base, table) in _DIMENSIONS.items():
        if u in table:
            return dim, table[u]
    # "mg kg-1" style
    alt = u.replace("-1", "").replace("kg", "/kg") if "kg-1" in u else None
    if alt:
        return find_dimension(alt)
    return None, None


def convert_unit(value, from_unit, to_unit):
    """Convert with Decimal; returns (converted|None, note).

    Refuses cross-dimension conversion instead of inventing a factor.
    """
    if value is None:
        return None, "no_value"
    fdim, ffac = find_dimension(from_unit)
    tdim, tfac = find_dimension(to_unit)
    if fdim is None or tdim is None:
        return None, "unknown_unit"
    if fdim != tdim:
        return None, "dimension_mismatch:%s!=%s" % (fdim, tdim)
    if canonical_unit(from_unit) == canonical_unit(to_unit):
        return value, "same_unit"
    if fdim == "temperature":
        src = canonical_unit(from_unit)
        dst = canonical_unit(to_unit)
        celsius = value
        if src in ("f", "°f"):
            celsius = (value - decimal.Decimal(32)) * decimal.Decimal(5) / decimal.Decimal(9)
        elif src == "k":
            celsius = value - decimal.Decimal("273.15")
        out = celsius
        if dst in ("f", "°f"):
            out = celsius * decimal.Decimal(9) / decimal.Decimal(5) + decimal.Decimal(32)
        elif dst == "k":
            out = celsius + decimal.Decimal("273.15")
        return _quantize(out), "converted"
    if ffac == 0 or tfac == 0:
        return None, "zero_factor"
    return _quantize(value * ffac / tfac), "converted"


def _quantize(value, places="1e-12"):
    """Round only the float dust introduced by the factor, never real precision."""
    try:
        q = decimal.Decimal(places)
    except decimal.InvalidOperation:
        return value
    return value.quantize(q, rounding=decimal.ROUND_HALF_EVEN).normalize()


def split_value_unit(raw):
    """Split '12.5 mg/L' into ('12.5', 'mg/L'); returns (raw, None) if no unit."""
    if not isinstance(raw, str):
        return raw, None
    m = re.match(
        r"^\s*([+\-−]?[\d\.,\s]+(?:[eE][+\-]?\d+)?|[+\-−]?[\d\.,]+(?:\s*[×xX*]\s*10\s*\^?\s*[+\-]?\d+)?)\s*"
        r"([A-Za-zµμ°Å‰%][A-Za-z0-9µμ°Å‰%/\^\.\*\- ]*)?\s*$",
        raw,
    )
    if not m:
        return raw, None
    number, unit = m.group(1).strip(), (m.group(2) or "").strip() or None
    if unit and not unit.strip():
        unit = None
    return number, unit


# --------------------------------------------------------------------------
# Dates
# --------------------------------------------------------------------------

_DATE_FORMATS = [
    ("%Y-%m-%d", "iso"),
    ("%Y/%m/%d", "ymd_slash"),
    ("%Y.%m.%d", "ymd_dot"),
    ("%Y-%m", "year_month"),
    ("%Y%m%d", "compact"),
    ("%B %Y", "month_name_ym"),
    ("%b %Y", "month_abbr_ym"),
    ("%B %d, %Y", "month_name_dmy"),
    ("%b %d, %Y", "month_abbr_dmy"),
    ("%d %B %Y", "month_name_dmy2"),
    ("%d %b %Y", "month_abbr_dmy2"),
]

_NUMERIC_DATE = [
    ("%d/%m/%Y", "dmy_slash", 0, 1),
    ("%m/%d/%Y", "mdy_slash", 1, 0),
    ("%d.%m.%Y", "dmy_dot", 0, 1),
    ("%d-%m-%Y", "dmy_dash", 0, 1),
    ("%m-%d-%Y", "mdy_dash", 1, 0),
]


def detect_numeric_date_order(values):
    """Infer d/m vs m/d from the corpus: a first field >12 proves day-first."""
    day_first = 0
    month_first = 0
    for v in values:
        if not isinstance(v, str):
            continue
        m = re.match(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})\s*$", v)
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b <= 12:
            day_first += 1
        elif b > 12 and a <= 12:
            month_first += 1
    if day_first and not month_first:
        return "day_first"
    if month_first and not day_first:
        return "month_first"
    return "unknown"


def parse_date(raw, numeric_order="unknown"):
    """Parse a date to ISO-8601. Returns (iso|None, note)."""
    if raw is None:
        return None, "empty"
    if not isinstance(raw, str):
        return None, "not_text"
    s = raw.strip()
    if not s:
        return None, "empty"
    s = s.replace("年", "-").replace("月", "-").replace("日", "")
    s = re.sub(r"\s+", " ", s).strip()

    for fmt, label in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat(), label
        except ValueError:
            continue

    for fmt, label, _d, _m in _NUMERIC_DATE:
        if numeric_order == "day_first" and label.startswith("mdy"):
            continue
        if numeric_order == "month_first" and label.startswith("dmy"):
            continue
        try:
            return datetime.strptime(s, fmt).date().isoformat(), label
        except ValueError:
            continue

    if numeric_order == "day_first":
        for fmt, label, _d, _m in _NUMERIC_DATE:
            if label.startswith("dmy"):
                try:
                    return datetime.strptime(s, fmt).date().isoformat(), label
                except ValueError:
                    continue
    if numeric_order == "month_first":
        for fmt, label, _d, _m in _NUMERIC_DATE:
            if label.startswith("mdy"):
                try:
                    return datetime.strptime(s, fmt).date().isoformat(), label
                except ValueError:
                    continue

    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt.date().isoformat(), "fromisoformat"
    except ValueError:
        return None, "unparsed_date"


# --------------------------------------------------------------------------
# Robust statistics (no numpy dependency)
# --------------------------------------------------------------------------

def median(values):
    vals = sorted(v for v in values if v is not None)
    n = len(vals)
    if not n:
        return None
    mid = n // 2
    if n % 2:
        return vals[mid]
    return (vals[mid - 1] + vals[mid]) / decimal.Decimal(2)


def quantile(values, q):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    pos = decimal.Decimal(q) * decimal.Decimal(len(vals) - 1)
    low = int(pos)
    high = min(low + 1, len(vals) - 1)
    frac = pos - decimal.Decimal(low)
    return vals[low] + (vals[high] - vals[low]) * frac


def tukey_fences(values):
    """Return (lower, upper) Tukey fences, or (None, None) for tiny samples."""
    vals = [v for v in values if v is not None]
    if len(vals) < 4:
        return None, None
    q1 = quantile(vals, decimal.Decimal("0.25"))
    q3 = quantile(vals, decimal.Decimal("0.75"))
    iqr = q3 - q1
    return q1 - decimal.Decimal("1.5") * iqr, q3 + decimal.Decimal("1.5") * iqr
