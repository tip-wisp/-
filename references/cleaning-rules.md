# Cleaning decision table

Every rule below is applied by `scripts/pipeline.py`. The "source" column says what
authorises the rule; a rule with no source is never applied.

## 1. Missing values

| Condition | Class | Emitted value | Issue type | Source |
|---|---|---|---|---|
| token in `NOT_DETECTED` (`nd`, `n.d.`, `not detected`, `未检出`, …) | `not_detected` | `null` | `missing_not_detected` | default vocabulary |
| token in `BELOW_LOD` (`<lod`, `bdl`, …) | `below_lod` | `null` | `missing_below_lod` | default vocabulary |
| empty, `-`, `--`, `—`, `na`, `n/a`, `nan`, `null`, `?`, `无`, `缺失` | `entry_missing` | `null` | `missing_entry_missing` | default vocabulary |
| equals a dictionary sentinel (`-999`, `-9999`, …) | `invalid_sentinel` | `null` | `missing_invalid_sentinel` | dictionary `sentinels` |
| equals `0` / `0.0` | — | `0` | none | a zero is a measurement |
| numeric census operator `<0.01`, `≤3`, `>10` | — | parsed number | `value_censored` | parser; operator retained |

The four classes are kept separate on purpose. Collapsing them is the single most
common cleaning error: `not detected` is an instrument result, `entry missing` is a
transcription gap, and neither equals a measured zero.

**No filling rule exists.** There is no mean, median, forward-fill, interpolation or
model-based path in the code, and adding one would violate the skill contract.

## 2. Outliers

| Test | Precondition | Action | Issue type |
|---|---|---|---|
| declared `min`/`max` violated | dictionary bounds present | value → `null`, reason `out_of_physical_range` | `out_of_physical_range` |
| same, and `value / 10^k` (or `× 10^k`) falls inside the range of the other values in the column (0.5×min … 2×max) | ≥1 other value | candidate recorded, `"applied": false` | `suspected_unit_error` |
| outside Tukey fences `Q1−1.5·IQR … Q3+1.5·IQR` | ≥4 numeric values | value **kept**, cell flagged `outlier: true` | `statistical_outlier` |

The rescaling search exists because aggregate-table transcriptions routinely lose a
unit, turning `0.8 µg/L` into `800`. The candidate is evidence for a human, not a
correction: applying it automatically would be imputation in disguise.

## 3. Duplicates

Key selection order:

1. every dictionary field with `primary_key: true`;
2. otherwise column names matching `^id$`, `_id$`, `sample*`, `subject`, `patient`,
   `accession`, `record_no`, `case_no`, `station`, `site_id`, `timestamp`;
3. otherwise the whole row.

Comparison normalizes: encoding repair → NFKC → trim → collapse whitespace →
casefold → unit-aware number rendering. So `S-01`, `s-01 `, `S-01 ` and a row whose
value is `0.8 mg/L` vs `800 µg/L` compare on their numeric value rather than their spelling.

Kept row: the member with the most non-missing cells, then the earliest. Removed
members appear in `excluded_rows` with `kept_row_index` and the full original row.

## 4. Formats and units

| Fault | Detection | Repair | Reversible? |
|---|---|---|---|
| Latin-1/CP1252 mojibake (`ZÃ¼rich`, `Î¼g/L`) | retry `encode(latin-1).decode(utf-8)` and keep the candidate with fewer mojibake markers | yes | raw token kept in change log |
| BOM / zero-width / non-breaking space | character scan | strip or collapse | n/a |
| decimal comma (`0,45`) | exactly one comma, ≤3 digits after it | comma → dot | separator recorded |
| thousands separator (`,`, `.`, space) | pattern or both separators present | removed | separator recorded |
| accounting negative `(1.23)` | parentheses | `-1.23` | noted |
| scientific `1.2E-1`, `1.2×10-3` | regex | Decimal | noted |
| census operator `<`, `≤`, `>`, `≥` | leading token | operator kept on the cell | noted |
| date in any of 12 layouts | try each; infer day-first vs month-first from the column | ISO 8601 `YYYY-MM-DD` | original in change log |
| unit token (`12.5 mg/L`) | split value from unit | convert to dictionary unit | factor + raw token kept |

Unit conversion covers mass concentration, molar concentration, mass, length,
temperature, pressure, energy, time and ratio. A cross-dimension request (`mg/L` →
`K`) returns `dimension_mismatch` and the value is left alone rather than coerced.

## 5. Precedence

1. dictionary-declared rules,
2. workorder wording,
3. default vocabulary and statistical diagnostics.

A later layer never overrides an earlier one; when they conflict the conflict is
recorded as an issue rather than resolved silently.
