---
name: research-visualization
description: Visualize tabular research data (CSV, SQLite, or JSON records) into publication-ready figures. Use when the task asks to plot, chart, or visualize data.
---

# research-visualization

Run this ONE command to produce the complete deliverable for a case:

```bash
python /skills/weekly-skill/run.py --case /input/case.json --out /app/output
```

If that path is missing, `run.py` is in the same directory as this SKILL.md.

## What it writes (under --out)

- `result.json` — structured result: figures, data_quality, status, captions, consistency
- `report.md` — chart choice rationale, captions, limits
- `figures/*.svg` — editable vector figures (box / scatter / histogram / heatmap)
- `figures/*.png` — 300 dpi rendered previews of the same figures (skipped if matplotlib is unavailable)
- `cleaned_table.csv`, `change_log.jsonl`, `data_quality.json`

## Rules (do not skip)

1. Read `/input/case.json` and its data dictionary before plotting.
2. Choose the figure from the data type and purpose — never a pie for unordered categories, never a truncated axis.
3. Units and error-bar definitions (SD/SEM/CI) go on every axis and in every caption.
4. Never impute missing values or delete outliers silently; disclose them in `result.json`.
5. Every plotted value maps 1:1 to source data (a consistency check verifies this).

## On failure

- Missing/unreadable case → exit code 1 with a message, nothing fabricated.
- A figure that cannot render → recorded `failed`, the rest still ship.
