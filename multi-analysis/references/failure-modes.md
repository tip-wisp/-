# Failure and edge-case handling

## Input problems

| Situation | Handling |
|---|---|
| Case file missing / unreadable | exit 1, stderr message, nothing fabricated |
| No tabular rows | `failed` status, no analyses/figures, limits state it |
| Missing cells | counted per field, excluded listwise per test, never imputed |
| Duplicate rows | removed and logged in `change_log.jsonl` |
| Outliers (1.5×IQR) | flagged and kept; box plots mark them |
| Numeric-as-string cells | coerced in the align stage, noted in the field map |
| Non-numeric cell in a numeric column | skipped for that statistic/figure only |
| Column absent from the dictionary | reported in the field map, not guessed |

## Analysis problems

| Situation | Handling |
|---|---|
| Group with fewer than 2 observations | analysis skipped with a reason |
| Constant column | SD/CI `n/a`, disclosed |
| Degenerate test input | test returns `None` → skipped with a reason |
| No design resolvable | descriptive statistics only, run marked `partial` |

## Figure problems

| Situation | Handling |
|---|---|
| A figure cannot render | recorded `failed`, the rest ship |
| Too many groups for readable significance brackets | brackets only up to 4 groups |
| Complete-pair correlation with missing cells | pairs aligned on both fields present; matrix symmetric by construction |
| Data ≤ 0 with a requested log axis | scale falls back to linear |

## Environment / run problems

| Situation | Handling |
|---|---|
| matplotlib / font files missing | irrelevant: pure-stdlib SVG renderer |
| SQLite database unavailable | read-only connection; failure reported, not swallowed |
| Write permission denied | exception propagates with the OS error |
| A later stage fails | earlier stages are checkpointed under `--work`; a rerun resumes |

## Out of scope (stated, not attempted)

Experimental design, statistical-method innovation, paper writing, image
retouching, PDF/Office rendering of figures. The pipeline produces text + SVG;
any renderer can convert the SVG.
