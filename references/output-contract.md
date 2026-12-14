# Output contract

`result.json` is the deliverable. It is assembled from the case's own
`output_contract`, so the same skill serves any case shape.

## Always present

| Key | Type | Meaning |
|---|---|---|
| `case_id` | string | taken from the case payload, never fabricated |
| `status` | `success` \| `partial` \| `failed` | see below |
| `sources` | array | input path and SHA-256 of the case file |
| `uncertainty` | array of strings | what a reader must not over-read |
| `limits` | array of strings | why the run is partial, empty on success |
| `change_records` | object | change count, log filename, basis |
| `contract_fields_filled` | object | contract key → the artifact used to fill it |
| `contract_fields_unfilled` | array | keys that could not be filled, with a reason |
| `report.field_stats` | object | per-column statistics |
| `report.totals` | object | run totals |
| `report.self_check` | object | recomputation checks |

## Contract matching

Keys are matched semantically, first match wins:

| Contract key contains | Filled with |
|---|---|
| `cleaned_csv`, `clean_csv`, `table_csv` | CSV text of the cleaned table |
| `quality_report_md`, `markdown`, `报告` | the quality report Markdown |
| `cleaned_table`, `cleaned_data`, `cleaned_records`, `清洗后` | cleaned records |
| `issue`, `problem`, `anomal`, `exception`, `finding`, `flag` | issue list |
| `quality`, `dq_`, `data_quality`, `qc_report` | totals + issue counts + self-check |
| `field`, `column_stat`, `per_field`, `字段` | per-field statistics |
| `duplicate`, `dedup`, `重复` | duplicate summary + groups |
| `change_log`, `audit`, `diff`, `修改` | the change log |
| `status`, `outcome`, `state` | run status |
| `summary`, `overview`, `abstract`, `摘要` | one-paragraph summary |
| `source`, `provenance`, `input`, `来源` | input provenance |
| `uncertain`, `limitation`, `caveat` | uncertainty list |

A contract key containing `path`/`file`/`路径` receives a filename only when the
corresponding artifact is actually written.

## Status rules

- `failed` — no table located, or zero records. Artifacts are still written so the
  failure is inspectable.
- `partial` — the run completed but a self-check failed, or a warning was raised
  (unreadable root, ambiguous date order recorded as such). `limits` names each one.
- `success` — every consistency check passed and no warning was raised.

`partial` is not a failure: it means the result is usable and its boundary is known.
It is never upgraded to `success` by rewriting the report.

## `change_log.jsonl`

One JSON object per changed cell:

```json
{"row_index": 3, "column": "Hg_ugL", "raw_value": "0.002 mg/L",
 "cleaned_value": 2, "reason": "unit_conversion", "rule_source": "dictionary.unit"}
```

`row_index` refers to the position in the **input** table, so a reviewer can open the
original case and land on the exact cell. Rows removed as duplicates keep their
input index too, which is why row indices in the log are not always contiguous.

## Reproducing a result

1. `result.json` → `sources[0].sha256` identifies the exact input.
2. `change_log.jsonl` replays every mutation in input order.
3. `data_quality_report.md` §7 lists the recomputation checks that bind the report
   numbers to the emitted table.

Re-running the same input yields byte-identical artifacts: there is no randomness,
no sampling and no model call in the pipeline.
