# research-data-cleaning

A skill for cleaning dirty research tables — missing values, outliers, duplicate
records, format/unit conversion, and a field-level data quality report — where the
cleaning must be **reproducible** and every change must be **reviewable**.

Submitted work for the Playground challenge `challenge-a0e888fa`
(科研数据清洗与处理 · research data cleaning skill authoring).

## What problem it solves

Published aggregate tables arrive as transcriptions, and transcription is where data
quietly stops being data: a lost micro sign turns `0.8 µg/L` into `800`, a `-999`
masquerades as a measurement, `n.d.` and `0` become the same cell, and one sample
appears three times with three spellings. Filling those gaps with a column mean
destroys exactly the information the analysis needs.

This skill cleans the table **and** records every decision, so a reviewer can land on
any cell and see its raw token, the rule that changed it, and the class it was given.

## Core rules

1. **Never impute.** A missing, censored or invalid value stays missing and gets a
   class, a row index and a reason — not a mean or a model.
2. **`not detected` ≠ `below detection limit` ≠ `entry missing` ≠ a measured `0`.**
   Four classes, kept apart; a real zero is a measurement.
3. **Every mutation is reversible** — raw token, cleaned value and rule source all
   recorded.
4. **A statistical flag is not a verdict** — outliers are kept and flagged unless a
   declared physical bound says otherwise.
5. **A power-of-ten unit error is recorded, not corrected**: the candidate appears
   with `"applied": false` for a human to confirm.

## Run it

No install step. Python standard library only (verified on CPython 3.12 and 3.14).

```bash
python3 scripts/clean_case.py --case /input/case.json --out /app/output
```

```bash
python3 scripts/clean_case.py --case examples/case-mini.json --out /tmp/out   # try the example
python3 tests/run_checks.py                                                  # 39 assertions
```

## Outputs

| File | Contents |
|---|---|
| `result.json` | the deliverable; fills the case's own `output_contract` |
| `cleaned_table.csv` | the cleaned table, missing cells empty |
| `data_quality_report.md` | field-level report, numbers recomputed from the table |
| `change_log.jsonl` | one line per changed cell: raw, cleaned, reason, rule |
| `case_findings.json` | discovery map, workorder, every issue, self-check |

## Layout

```
SKILL.md                    the skill: when to use, hard rules, the five passes
SUBMISSION.md               task / work / effect, and the baseline comparison
scripts/
  clean_case.py             CLI entry point
  pipeline.py               cleaning engine, audit records, self-check
  contract.py               contract-adaptive result assembly + report rendering
  tableio.py                structural discovery of table / dictionary / workorder
  parsing.py                missing taxonomy, numbers, dates, units, robust stats
references/
  cleaning-rules.md         the full decision table
  output-contract.md        result.json contract, change log, reproduction
  failure-modes.md          error taxonomy and deliberate refusals
examples/
  case-mini.json            one input with deliberately injected faults
  README.md                 invocation and a clearly-labelled example output
tests/run_checks.py         39 assertions over a fixture with known faults
```

## Scope

**Applicable** when the input is a table plus a dictionary or workorder and the result
must be auditable. **Not applicable** to statistical modelling, hypothesis testing,
figure design, or tables that exist only inside a PDF or an image.
