---
name: research-multistep
description: >-
  Run a reproducible six-stage scientific data analysis end to end: import,
  field alignment, cleaning, statistics, visualization, and a report with
  backfilled numbers. Each stage records its input, rule, output and status in a
  provenance log, saves checkpoints for resume, and every reported number links
  back to its source column and formula via a traceability file. Use for
  'analyze this data', 'run the full analysis', 'multi-step analysis', 'clean,
  test and plot' tasks on tabular research data (CSV/SQLite/JSON records); not
  for experimental design, statistics innovation, paper writing or image
  retouching.
---

# research-multistep

A Skill that turns raw research data into a checkable report through one
six-stage pipeline: import → align → clean → analyze → visualize → report.
Every number in the report can be traced back to the data row and formula that
produced it.

## When to use

Use when a case asks to analyze, clean-then-test-then-plot, or "do the full
analysis" on tabular data (CSV / SQLite / JSON records). Do **not** use for
experimental design, statistical-method innovation, paper writing, or image
retouching.

## How to run

```bash
python scripts/run_pipeline.py --case /input/case.json --out /app/output --work /app/work
```

- `--case` is the case file; `--out` receives the deliverables; `--work` holds
  the per-stage checkpoints (a failed run resumes from the last stage).
- `--dry-run` prints the plan without writing; `--quiet` prints one status line.
- Python 3 only (pure standard library, no `pip install`).

## What each stage does

1. **import** — `tableio` discovers the table (records / columns+rows / CSV text
   / sibling CSV / read-only SQLite).
2. **align** — `align` normalises field names, resolves declared type/unit/role,
   coerces numeric strings, left-joins extra tables, and emits a field map.
3. **clean** — drop exact duplicates (logged), count missing per field, flag
   1.5×IQR outliers (kept, marked).
4. **analyze** — descriptive stats, then assumption-driven test selection
   (normality + homogeneity decide Student t / Welch / Mann-Whitney, ANOVA /
   Welch ANOVA / Kruskal-Wallis, Pearson / Spearman), effect sizes with CI,
   Holm/BH-corrected post-hoc, sensitivity, self-check.
5. **visualize** — box / scatter / histogram / correlation heatmap / bar-with-
   error-bars / line, colour-blind-safe, with units and captions.
6. **report** — a markdown report with backfilled numbers; each `[tN]` anchor
   resolves in `traceability.json`.

## Input

`/input/case.json`; may include `records`, `rows`, `data`, a CSV or SQLite path,
`data_dictionary` and `output_contract`. The actual file is the source of truth.

## Output (under `--out`)

- `result.json` — structured result (analyses, figures, traceability, data
  quality, status, limits, consistency, provenance) with `contract_fields_unfilled`
  for anything not mapped.
- `report.md` — the backfilled report with `[tN]` anchors.
- `traceability.json` — anchor → source column + formula.
- `figures/*.svg`, `figure_manifest.json` — figures + per-element source mapping.
- `cleaned_table.csv`, `change_log.jsonl`, `data_quality.json`, `provenance.jsonl`.

## Failure handling

- Missing/unreadable case → exit 1, stderr message, nothing fabricated.
- No rows → `failed` status.
- Any stage that cannot run → its status recorded in the provenance log; earlier
  stages are checkpointed so a rerun resumes.
- Never silently impute, hide outliers, or report a number without a source.

## Limits

Focused on the five directions in the task (import/alignment, cleaning,
statistics, visualization, report backfill). Out of scope: experimental design,
novel statistics, paper writing, image retouching, PDF/Office rendering.
