# Multi-step pipeline rules

The skill's full rule set. Every rule is executed by `run_pipeline.py` and the
modules it calls, or asserted in `tests/run_checks.py`; nothing here is a claim
the code does not run.

## 1. The six stages and what each one guarantees

| Stage | Module | Rule enforced |
|---|---|---|
| import | `tableio.py` | discover the table (records / columns+rows / CSV text / sibling CSV / read-only SQLite); never guess a field that is absent |
| align | `align.py` | normalise field names, resolve declared type/unit/role, coerce numeric strings, left-join extra tables on a common key; emit a field map |
| clean | `analyzer.py` | drop exact duplicates (logged), count missing per field (never impute), flag 1.5×IQR outliers (kept, marked) |
| analyze | `analyzer.py` | descriptive → normality + homogeneity → pick the test → effect size + CI → posthoc with Holm/BH → sensitivity → self-check |
| visualize | `charts.py` | choose the figure from data types + purpose; categorical x-axis, zero baseline, colour-blind-safe palette, units, captions |
| report | `report.py` | fill a template from computed artifacts; every number carries a `[tN]` anchor resolved in `traceability.json` |

## 2. Traceability (report backfill)

`report.py` builds the report by filling computed values into the text; each
filled value gets an anchor `[tN]` and an entry in `traceability.json` with its
label, value, source column and formula. `run_pipeline._report_self_check`
recomputes the key numbers (rows in, duplicates removed, rows out, missing
total) independently from the source table and compares them against the
reported values. A reported number can never silently drift from the table.

## 3. Provenance and checkpointing

`provenance.StepLog` appends one record per stage: step, status, input size,
rule and notes, written to `provenance.jsonl`. `provenance.Checkpoint` saves a
JSON checkpoint per stage under `--work`, so a failed run can resume from the
last completed stage instead of starting over (the "cannot locate or recover a
failure" failure mode).

## 4. Failure modes this skill prevents

| # | Failure mode | Rule |
|---|---|---|
| 1 | Unknown task boundary (which table, which column) | import + align emit an explicit field map; columns absent from the dictionary are reported, not invented |
| 2 | Fixed I/O that breaks on a same-shape table | structural discovery + semantic contract matching (`contract.py`) |
| 3 | Unreproducible process (only a conclusion + screenshot) | deterministic pure-stdlib run, input SHA-256, six-step provenance log, cleaned table + change log |
| 4 | Missing evidence (how many rows dropped, by what rule) | duplicate/missing/outlier counts disclosed with rules and row indexes |
| 5 | Failure cannot be located or resumed | per-stage checkpoints + status in provenance |
| 6 | Report number disagrees with the figure/table | report backfill from the same computed artifacts + independent recompute |

## 5. Design-routing rule (statistics)

The test is chosen after checking assumptions, never before: normality
(D'Agostino-Pearson) and homogeneity (Levene, median-centred) decide between
Student t / Welch t / Mann-Whitney for two groups, and ANOVA / Welch ANOVA /
Kruskal-Wallis for three or more. Correlations choose Pearson or Spearman from
the marginal normality. Effect sizes always carry a CI; post-hoc p-values are
Holm- and BH-corrected.

## 6. Figure rules

Same rules as the visualization skill: unordered categories never get a pie;
time series get a line; the y-axis starts at zero; log axes only when declared
and data > 0; series are separated by colour and marker shape (Okabe-Ito,
greyscale-distinguishable); every axis carries its unit and every error bar its
definition (SD/SEM/CI); significance markers are computed, not hand-placed.
