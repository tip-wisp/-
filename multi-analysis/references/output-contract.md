# Output contract (semantic, adaptive)

The platform's cases may not expose a machine-readable `output_contract`. This
skill matches whatever fields exist by meaning and fills only what it computes.

## Canonical fields

| Field | Meaning |
|---|---|
| `case_id` | input case identifier, carried through |
| `analyses` | list of statistical analyses: method, statistic, p-value, effect size + CI, interpretation |
| `figures` | rendered figures: id, panel, type, path, caption |
| `captions` | id/panel/caption per figure |
| `traceability` | every reported number: anchor, label, value, source column, formula |
| `data_quality` | missing / outlier / duplicate counts |
| `cleaned_table` | rows after duplicate removal |
| `report` | the backfilled markdown report |
| `status` | success / partial / failed |
| `uncertainty` / `limits` | honest list of flagged issues |
| `changes` | the change log |
| `consistency` | per-figure recomputation against the source table |
| `report_self_check` | independent recompute of backfilled numbers |
| `provenance` | per-stage summary (step, status) |

## Unfilled-field disclosure

Any contract field that cannot be mapped is listed under
`contract_fields_unfilled` with a reason; if no contract exists, the full
evidence set is emitted and a `contract_note` says so.

## Verification path

`result.json` → `report.md` (with `[tN]` anchors) → `traceability.json`
(anchor → source + formula) → `cleaned_table.csv` + `change_log.jsonl`
(data basis) → `figures/*.svg` + `figure_manifest.json` (per-element mapping) →
`provenance.jsonl` (per-stage record). A reviewer can re-run
`scripts/run_pipeline.py` and check every number and figure against the source.
