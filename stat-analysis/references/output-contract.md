# Output contract

`result.json` is assembled from the case's own `output_contract` by semantic
match, exactly as the cleaning skill does: a contract key is matched to a
computed artifact, and keys that cannot be filled confidently are listed in
`contract_fields_unfilled` with a reason — they are never invented.

## Always present, whatever the contract

| Field | Meaning |
|---|---|
| `case_id` | the case identifier, passed through untouched |
| `status` | `success` / `partial` / `failed` |
| `sources` | input path + SHA-256 + database path + discovery provenance |
| `uncertainty` / `limits` | honest limitations, never rounded up |
| `change_records` | duplicate removal and disclosure basis |
| `contract_fields_filled` | map from contract key to the matched artifact |
| `contract_fields_unfilled` | fields that had no confident mapping (when any) |

## Artifacts that may fill contract fields

| Artifact | Content |
|---|---|
| `descriptive_statistics` | per numeric field: n, mean, sd, median, IQR, skew, kurtosis, 95% CI of the mean |
| `test_results` / `analyses` | each test with method, statistic, df, p-value |
| `effect_size` | effect size name, value, and CI where available |
| `assumptions` | normality and homogeneity results per group |
| `interpretation` | researcher-facing reading of each result |
| `cleaned_table` | records after duplicate removal |
| `data_quality` | missing / outlier / duplicate counts |

## Files written per case

| File | Content |
|---|---|
| `result.json` | the deliverable |
| `analysis_report.md` | the human-readable report |
| `cleaned_table.csv` | data after duplicate removal |
| `change_log.jsonl` | one line per duplicate removal |
| `findings.json` | data quality + descriptive + analyses + self-check |
| `figure_spec.json` | chart-selection recommendations |

## Reproducibility

- The pipeline is deterministic: no randomness in any reported statistic.
- Bootstrap CIs use a fixed seed, so they are byte-for-byte reproducible.
- The input SHA-256 is recorded so a reviewer can confirm they re-ran the same
  data. Every reported count is recomputed from the emitted table by the
  self-check; a mismatch downgrades the run to `partial` and names the check.
