---
name: research-data-cleaning
description: "Clean messy research data before analysis: missing values, outliers, duplicate records, format and unit conversion, and a field-level data quality report. Use when a task involves a transcribed or instrument-exported table with a data dictionary, sentinel codes such as -999, mixed date formats, inconsistent units, near-duplicate sample rows, or a cleaning workorder, and the result must be reproducible and auditable. Produces result.json, a cleaned table, a per-cell change log and a quality report whose numbers are recomputed from the emitted table."
---

# Research data cleaning

Turn a dirty research table into a cleaned, auditable one. Every change keeps its
raw value, its rule and its justification, and the quality report is generated
from the same table that is delivered.

## Use this skill when

- A case supplies a table plus a data dictionary, QC rules or a cleaning workorder.
- The table has sentinel missing codes (`-999`, `NA`, empty cells), mixed units
  (`mg/L` vs `µg/mL`), mixed date formats, encoding damage, or near-duplicate rows.
- A downstream statistic depends on the cleaning being correct and reviewable.

## Do not use it when

- The task asks for statistical modelling, hypothesis testing or figure design.
- The source values are already clean and the ask is only plotting.
- The data must be interpreted (e.g. assign diagnoses). This skill cleans values;
  it does not decide what values mean clinically or biologically.

## Hard rules

1. **Never impute.** A missing, censored or invalid source value stays missing.
   It gets a class, a row number and a reason — not a mean, a median or a model.
2. **Never infer population statistics.** Do not add rows, do not estimate
   unmeasured conditions, do not extrapolate a range the source does not contain.
3. **`not detected`, `below detection limit`, `entry missing` and a measured `0`
   are four different things.** A real `0` is a measurement and is never dropped.
4. **Every mutation is reversible.** The raw token, the cleaned value and the rule
   that authorised the change are all recorded in `change_log.jsonl`.
5. **A statistical flag is not a verdict.** An outlier is kept and flagged unless a
   declared physical bound, or the workorder, says otherwise.
6. **State what you could not do.** Partial work is reported as `partial` with its
   limits, never rounded up to success.

## Run it

The scripts sit next to this file under `scripts/`. One command performs every
pass and writes every artifact:

```bash
python3 <skill-dir>/scripts/clean_case.py --case /input/case.json --out /app/output
```

- `--case` defaults to `/input/case.json`, `--out` to `/app/output`.
- Add `--dry-run` to see what was discovered (dictionary fields, workorder steps,
  table location, fault counts) without writing anything.
- Add `--quiet` for a one-line summary.
- Exit code is `0` for success or partial, `1` when no table could be read.

Only the Python standard library is used, so there is no install step and no
dependency on pandas, numpy or scipy being present.

The command writes:

| File | Contents |
|---|---|
| `result.json` | the deliverable; fills the case `output_contract` |
| `cleaned_table.csv` | the cleaned table, missing cells empty |
| `data_quality_report.md` | field-level report, regenerated from the same table |
| `change_log.jsonl` | one line per changed cell: raw, cleaned, reason, rule |
| `case_findings.json` | discovery map, workorder, every issue, self-check |

## The five passes

### 1. Missing values

Classify first, then decide. The vocabulary is in `scripts/parsing.py`.

| Class | Trigger examples | Handling |
|---|---|---|
| `not_detected` | `ND`, `n.d.`, `not detected`, `未检出` | null + flag |
| `below_lod` | `<0.01`, `<LOD`, `BDL` | null + censoring operator recorded |
| `entry_missing` | empty cell, `-`, `NA`, `n/a`, `?` | null + flag |
| `invalid_sentinel` | `-999`, `-9999` (per dictionary) | null + flag |
| measured `0` | `0`, `0.0` | **kept as 0** |

A numeric sentinel list declared in the dictionary overrides the defaults. Do not
fill anything: report the per-field missing rate and the reason split instead.

### 2. Outliers

Two independent tests, reported separately:

- **Physical bounds** (`min`/`max` in the dictionary). A violation is set to
  missing with reason `out_of_physical_range`. Before discarding, the skill checks
  whether a power-of-ten rescaling would place the value inside the range the rest
  of the column occupies; if so it records `suspected_unit_error` with a candidate
  value and marks it `"applied": false`. It never applies that candidate.
- **Distribution** (Tukey fences, 1.5×IQR, needs ≥4 values). A value outside the
  fences is **kept** and flagged `statistical_outlier`. A high reading may be real.

### 3. Duplicate records

The key is taken from, in order: dictionary `primary_key` fields → name pattern
(`sample_id`, `subject`, `accession`, `timestamp`, …) → the whole row. Values are
compared after repair and NFKC normalization, whitespace collapse, case folding and
unit normalization, so `S-01`, `s-01 ` and `S-01` with different units collapse to
one key. Per group the kept row is the most complete, then the earliest; the rest
go to `excluded_rows` with the row index that was kept.

### 4. Format and unit conversion

- Encoding: Latin-1/CP1252 mojibake is repaired by round-tripping through UTF-8;
  the change is logged. BOM and invisible characters are stripped.
- Numbers: decimal comma, space/dot thousands separators, accounting negatives,
  scientific notation and census operators (`<`, `≤`, `>`, `≥`) are parsed and
  recorded, never silently coerced.
- Dates: ISO 8601 output. Day-first vs month-first is inferred from the whole
  column (a first field >12 proves the order); when the column cannot prove it,
  the ambiguity is recorded rather than guessed.
- Units: converted with `Decimal` factors to the dictionary's declared unit.
  Cross-dimension conversion is **refused** and flagged instead of inventing a
  factor. Factors and the original token are kept, so the conversion is reversible.

### 5. Data quality report

`data_quality_report.md` carries the input hash, records in/out, per-field present
and missing counts, the missing-reason split, conversions, outliers, duplicate
groups and the self-check table. Every number in it is recomputed from the emitted
table by `_verify_consistency`; a mismatch sets `status: partial` and names the
field in `self_check.checks`.

## Output contract

Cases differ, so `result.json` is assembled by semantic match, not by fixed key
names: a contract key containing `cleaned`/`table` receives the cleaned records,
`issue`/`problem`/`anomal` receives the issue list, `quality`/`report` receives the
statistics, `summary` a paragraph, `status` the run status. Keys that cannot be
filled confidently are listed in `contract_fields_unfilled` with the reason — they
are never invented. When a case declares no contract at all, the full evidence set
is emitted under a `contract_note`.

`result.json` always carries `case_id`, `status`, `sources` (path + SHA-256 of the
input), `uncertainty`, `limits` and `change_records`.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing | exit 1, message says nothing was fabricated |
| unreadable / corrupt JSON | exit 1 with the decode failure |
| no table found | `status: failed`, limits explain it, empty artifacts written |
| unknown field (no dictionary entry) | infer kind from values, issue `field_not_in_dictionary` |
| whole column empty | `column_all_missing`, kept in the schema |
| unit not in the table | value kept, `unit_unrecognised` flagged, no invented factor |
| ambiguous date order | dialect recorded in the issue detail |
| self-check mismatch | `status: partial`, failing checks named |

## Limits

- Discovery is structural: it finds list-of-records, `{columns, rows}`, CSV text and
  sibling files. A table embedded only in a PDF or an image is out of scope.
- Statistical outlier detection needs ≥4 numeric values; below that, only physical
  bounds apply.
- Imputation is deliberately absent. If a downstream step needs complete cases,
  that is a decision for the analyst, taken on the recorded missing classes.
- The skill cleans and reports. It does not choose the modelling assumptions that
  follow cleaning.

See `references/cleaning-rules.md` for the full decision table, `references/output-contract.md`
for the result contract, `references/failure-modes.md` for the error taxonomy, and
`examples/` for one input, its invocation and a clearly-labelled example output.
