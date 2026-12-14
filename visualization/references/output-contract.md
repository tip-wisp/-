# Output contract (semantic, adaptive)

The platform's cases may not expose a machine-readable `output_contract` (the
resource often returns 404). This skill therefore matches whatever contract
fields exist by meaning and fills only what it actually computes.

## Canonical fields this skill produces

| Field | Meaning | Source |
|---|---|---|
| `case_id` | the input case identifier, carried through unchanged | input |
| `figures` | list of rendered figures: id, panel, type, path, caption | `charts.render` |
| `captions` | id/panel/caption per figure | `charts.render` |
| `data_quality` | missing, outliers, duplicate counts (numbers are disclosed, not silently edited) | `plot_case.data_quality` |
| `cleaned_table` | rows after duplicate removal (the basis of every figure) | `plot_case` |
| `status` | `success` / `partial` / `failed` | `plot_case` |
| `sources` | input path + SHA-256 + database path | `plot_case` |
| `uncertainty` / `limits` | honest list of what was flagged or could not be done | `plot_case` |
| `changes` | the change log (duplicate removal etc.) | `plot_case` |
| `consistency` | per-figure recomputation result against the source table | `consistency.check` |

## Unfilled-field disclosure

Any contract field that cannot be mapped to a computed artifact is listed under
`contract_fields_unfilled` with a reason, instead of being fabricated. If the
case declares no contract at all, the full evidence set is emitted and a
`contract_note` says so.

## Verification path

`result.json` → `figures/*.svg` (vector) → `figure_manifest.json` (per-element
source mapping) → `consistency` in `result.json` (independent recomputation).
A reviewer can therefore re-run `scripts/plot_case.py` and compare every
plotted number without trusting any prose.
