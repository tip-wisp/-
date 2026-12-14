---
name: research-statistics
description: "Turn a research table or SQLite database into auditable statistics: descriptive summary, assumption checks, inferential tests, effect sizes with confidence intervals and a researcher-facing interpretation. Use when a case supplies data plus a data dictionary and asks about differences between groups, before-after change, correlation, or association, and the result must be reproducible and honest. Auto-selects the test from normality and homogeneity, never imputes missing values, and reports every count that was changed."
---

# Research statistics and result interpretation

Compute statistics that a reviewer can recompute, and translate them into words
a researcher can act on. The pipeline is deterministic and uses only the Python
standard library, so it runs identically on any machine with CPython.

## Use this skill when

- A case supplies a table (records, columns+rows, CSV) or a SQLite database
  plus a data dictionary, and asks a statistical question.
- The question is about group differences, before/after change, correlation,
  association, or describing a variable's distribution.
- The result must state units, assumptions, effect sizes and confidence
  intervals, not just a p-value.

## Do not use it when

- The task is experiment design, sample-size calculation or paper writing.
- The task is predictive modelling or regression coefficients (this skill
  covers description, inference, effect size, CI and interpretation).
- The data exists only inside a PDF or image without an extracted table.

## Hard rules

1. **Never impute.** A missing cell is counted and excluded analysis-wise; it is
   never set to 0, a mean or a model value.
2. **Never silently drop.** Every duplicate and missing cell is counted and
   disclosed; duplicates are the only rows removed, and the count is reported.
3. **Assumptions before tests.** Normality (D'Agostino-Pearson) and homogeneity
   (Levene/Brown-Forsythe) are computed first and choose the test.
4. **Effect size and CI with every test.** A p-value alone is not a result; each
   test carries its effect size and, where a formula exists, its interval.
5. **Significance is not proof.** Interpretation separates statistical
   significance from practical importance and never writes "proved".
6. **Correct for multiple comparisons.** Post-hoc p-values are adjusted with
   Holm and Benjamini-Hochberg.
7. **State what you could not do.** A partial result is labelled `partial` with
   its limits; unknown units and fields are flagged, not guessed.
8. **Deterministic and reproducible.** No randomness in reported statistics;
   bootstrap CIs use a fixed seed; the input SHA-256 is recorded.

## Run it

The scripts sit next to this file under `scripts/`. One command performs every
stage and writes every artifact:

```bash
python3 <skill-dir>/scripts/analyze_case.py --case /input/case.json --out /app/output
```

- `--case` defaults to `/input/case.json`, `--out` to `/app/output`.
- Add `--dry-run` to print the discovered columns, totals and analyses without
  writing files.
- Add `--quiet` for a one-line summary.
- Exit code is `0` for success or partial, `1` when no data could be read.

Only the Python standard library is used: no pandas, numpy, scipy or matplotlib
at run time. The t/F/χ²/normal distributions are implemented in `scripts/engine.py`
and cross-checked against scipy to 1e-6 in `tests/run_checks.py`.

The command writes:

| File | Contents |
|---|---|
| `result.json` | the deliverable; fills the case `output_contract` |
| `analysis_report.md` | scope, data quality, descriptive, inference, interpretation |
| `cleaned_table.csv` | data after duplicate removal |
| `change_log.jsonl` | one line per duplicate removal |
| `findings.json` | data quality + descriptive + analyses + self-check |
| `figure_spec.json` | chart-selection recommendation per analysis |

## The pipeline

### 1. Discovery

Read `case.json` structurally: find the case id, task text, data dictionary,
output contract, tabular records (list / columns+rows / CSV / sibling CSV) and,
if present, a SQLite database opened read-only with `file:…?mode=ro`. Field kind
(numeric / categorical / date / text) and declared unit are recorded.

### 2. Data quality

- **Missing**: counted per field, excluded analysis-wise, never imputed.
- **Outliers**: flagged with Tukey 1.5×IQR and 3.5 MAD; kept, never deleted.
- **Duplicates**: exact duplicate rows removed, count reported.

### 3. Descriptive statistics

Per numeric field: n, mean, SD, SEM, median, quartiles, IQR, min, max,
skewness, kurtosis and a 95% CI for the mean.

### 4. Test selection (auto-routed)

The design is resolved from the data and the task text, then the test is chosen
by assumptions:

| Situation | Test |
|---|---|
| 2 groups, normal + homogeneous | Student's t |
| 2 groups, normal, unequal variance | Welch's t |
| 2 groups, not normal | Mann-Whitney U |
| ≥3 groups, normal + homogeneous | one-way ANOVA |
| ≥3 groups, normal, unequal variance | Welch ANOVA |
| ≥3 groups, not normal | Kruskal-Wallis |
| paired | paired t / Wilcoxon |
| correlation | Pearson / Spearman |
| two categorical | χ² + Cramér's V |

### 5. Effect size, CI, multiple comparison

Cohen's d / Hedges' g, η² / ω², Cramér's V and rank-biserial, each with a CI
where a formula or bootstrap applies. Post-hoc pairwise p-values are corrected
with Holm and Benjamini-Hochberg.

### 6. Sensitivity and interpretation

Key tests are re-run with outliers excluded and the change in conclusion is
recorded. Each result is translated into researcher-facing language that
distinguishes statistical significance from practical importance.

## Output contract

`result.json` fills the case's `output_contract` by semantic match; unfillable
fields go to `contract_fields_unfilled` and are never invented. Always present:
`case_id`, `status`, `sources` (path + SHA-256), `uncertainty`, `limits` and
`change_records`.

## Failure handling

| Situation | Behaviour |
|---|---|
| `case.json` missing / corrupt | exit 1; nothing fabricated |
| no table, SQLite present | read tables read-only, first data table used |
| group < 2 observations / zero variance | comparison skipped with a reason |
| n < 8 for normality | normality unavailable; non-parametric route |
| unit unknown | flagged, not converted |
| design unresolvable | descriptive only, `status: partial` |
| contract field unmappable | `contract_fields_unfilled`, never invented |
| self-check mismatch | `status: partial`, failing check named |

## Limits

- No imputation, no regression coefficients, no experiment design.
- Normality needs ≥8 observations per group; below that the non-parametric
  route is used.
- Chart selection is delivered as `figure_spec.json` (text), not a binary
  figure; the submission is text-only.

See `references/statistics-rules.md` for the full decision table and the nine
failure modes, `references/output-contract.md` for the result contract, and
`references/failure-modes.md` for the error taxonomy. `examples/` shows one
input, its invocation and a clearly-labelled example output.
