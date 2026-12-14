# Failure and edge-case handling

The skill must degrade honestly rather than silently altering the picture.

## Input problems

| Situation | Handling | Evidence |
|---|---|---|
| Case file missing / unreadable | exit code 1, stderr message, nothing fabricated | `plot_case.main` |
| No tabular rows | `status: failed`, no figures, limits state it | `plot_case.main` |
| Missing cells | counted per column, excluded from that figure, never replaced by 0 | `plot_case.data_quality`, limits |
| Duplicate rows | removed and logged in `change_log.jsonl`; a report note says how many | `plot_case.data_quality` |
| Outliers (1.5×IQR) | kept; box plots mark them as points; limits state the count | `plot_case.data_quality`, `svg.box_chart` |
| Non-numeric cell in a numeric column | skipped for that figure only | `charts._num_v` |

## Figure problems

| Situation | Handling | Evidence |
|---|---|---|
| A figure cannot be rendered | recorded as `status: failed` with the exception, others still ship | `charts.render` |
| Too many groups for readable significance brackets | brackets only up to 4 groups; otherwise the test is omitted, not faked | `charts.render` |
| Constant column (no spread) | box/bar still render with a degenerate range; CI/SD are `n/a`, disclosed | `vizstats` |
| Correlation with a constant column | Pearson returns 0 for that pair, flagged in the caption | `charts._corr_matrix` |
| Data ≤ 0 with a requested log axis | scale falls back to linear | `svg._Scale` |

## Environment problems

| Situation | Handling | Evidence |
|---|---|---|
| matplotlib / font files missing | irrelevant: pure-stdlib SVG renderer | `svg.py`, `requirements.txt` |
| Write permission denied on the output dir | exception propagates with the OS error | `contract.write_all` |
| No network | irrelevant: no network calls at runtime | whole package |

## What is out of scope (stated, not attempted)

- Experimental design, novel statistics, paper writing, image retouching.
- PDF/PPTX rendering of figures (the task forbids binary deliverables; the
  figures are vector SVG, which any renderer can convert).
