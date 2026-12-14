# Example

This directory contains one minimal input and its invocation. The output under
`example-output/` is **an illustrative example, not a graded case result**; the
graded cases and their comparison whiteboards are supplied by the platform, not
by this submission.

## Invocation

```bash
python3 scripts/analyze_case.py --case examples/case-mini.json --out examples/example-output
```

`case-mini.json` is a synthetic two-group case with a data dictionary, a task
text, one missing value and one duplicate row, plus an `output_contract`. It
exercises: discovery, missing/duplicate accounting, descriptive statistics,
D'Agostino-Pearson normality, Brown-Forsythe homogeneity, the Student-t route,
Hedges' g with a confidence interval, sensitivity analysis, contract-adaptive
`result.json`, the report and the self-check.

## What to check

- `result.json` fills every `output_contract` field and lists none as unfilled.
- `cleaned_table.csv` has one fewer row than the input (the duplicate).
- `change_log.jsonl` has one entry for that removal.
- `analysis_report.md` reports the missing count, the removed duplicate, and the
  effect size with its CI.
- `figure_spec.json` recommends a box/violin plot for the two-group comparison.

## Self-checks

Run the full assertion suite (cross-checks the engine and every test against
scipy, then exercises the anti-pattern rules) with:

```bash
python3 tests/run_checks.py
```

The suite contains 42 assertions: the distribution backbone is checked against
scipy to 1e-6, and each of the nine failure modes in
`references/statistics-rules.md` is exercised so the claims in this submission
are executed rather than asserted.
