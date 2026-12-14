---
name: research-visualization
description: >-
  Turn tabular research data (CSV, SQLite, or JSON records) into publication-ready
  vector figures with reproducible code and standalone captions. Given a case,
  it checks data quality, chooses the figure type from the data types and
  analysis purpose, renders deterministic colour-blind-safe SVG (bar with error
  bars, box, scatter, histogram, correlation heatmap, line), annotates units,
  error-bar definitions and computed significance markers, and emits a
  figure-to-source consistency check. Use for 'visualize', 'plot', 'figure',
  'chart', 'make a graph' tasks on research datasets; not for experimental
  design, statistics innovation, paper writing or image retouching.
---

# research-visualization

A Skill that turns research data into **可投稿图件** (publication-ready figures)
with reproducible code and captions — not a paragraph of "you should use a bar
chart".

## When to use

Use when a case asks to visualize, plot, chart, or "make a figure" from tabular
data (CSV / SQLite / JSON records). Do **not** use for experiment design,
statistical-method innovation, paper writing, or post-hoc image retouching.

## How to run

```bash
python scripts/plot_case.py --case /input/case.json --out /app/output
```

- `--case` is the case file; `--out` is where artifacts are written (default
  `/app/output`). `--quiet` prints one status line; `--dry-run` prints the plan
  without writing.
- Requires Python 3 only (pure standard library, no `pip install`).

## What it does, in order

1. **Reads** the case and its data dictionary, field semantics and constraints.
2. **Data quality**: counts missing cells per column, removes exact duplicate
   rows (logged), flags 1.5×IQR outliers (kept, marked on box plots).
3. **Chooses the figure** from data types + purpose:
   - categorical factor × numeric outcome → box plot (median, quartiles,
     whiskers, outliers, significance markers);
   - two continuous fields → scatter (series separated by colour *and* shape);
   - ≥3 continuous fields → Pearson correlation heatmap;
   - a continuous field → histogram.
4. **Encodes** correctly: categorical x-axis (no numeric ticks), y-axis from
   zero, Okabe-Ito colour-blind-safe palette, units on every axis.
5. **Annotates**: error bars are SD/SEM/CI (stated), significance uses a real
   test (Welch t, Mann-Whitney fallback, Holm-corrected), and each figure gets
   a standalone caption.
6. **Exports** deterministic vector SVG at single-column width.
7. **Verifies**: recomputes every plotted number from the source and reports
   agreement in `result.json`.

## Input

- `/input/case.json` with fields; may include `records`, `rows`, `data`, a CSV
  or SQLite path, and `output_contract`. The actual file is the source of truth;
  labels are not assumed from filenames.

## Output (under `--out`)

- `result.json` — structured result with all contract fields that were filled,
  plus `contract_fields_unfilled` for anything not mapped.
- `figures/*.svg` — the actual vector figures.
- `figure_manifest.json` — per-element mapping from plotted marks to source data.
- `data_quality.json`, `cleaned_table.csv`, `change_log.jsonl` — quality trail.
- `report.md` — human-readable rationale, captions, consistency and limits.

## Failure handling

- Missing/unreadable case → exit 1, stderr message, nothing fabricated.
- No rows → `failed` status, no figures.
- A figure that cannot render → recorded `failed`, the rest still ship.
- Never silently impute missing values, hide outliers, or place a significance
  marker without computing it.

## Limits

Focused on the five directions in the task (chart selection, encoding,
annotation, readability, publication export). It does not cover experimental
design, novel statistics, or PDF/Office rendering; those are out of scope and
stated as such.
