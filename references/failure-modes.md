# Failure modes and error taxonomy

The skill must behave predictably when the input is hostile. Each row states what is
detected, what is emitted, and what a reader sees.

| Situation | Detection | Emitted | Reader sees |
|---|---|---|---|
| `case.json` absent | `os.path.isfile` | exit 1 | `case file not found: <path>` plus a note that nothing was fabricated |
| corrupt / undecodable JSON | decode attempts over 6 encodings | exit 1 | `could not read <path>: <reason>` |
| JSON valid, no table | `discover_tables` returns empty | `status: failed`, empty artifacts | `limits: ["no tabular records were found…"]` |
| table present, zero rows | `rows_in == 0` | `status: failed` | empty CSV, report with 0 counts |
| field absent from dictionary | lookup miss | inferred kind | issue `field_not_in_dictionary`, rule source `inference` |
| whole column missing | every cell classified missing | column kept in schema | issue `column_all_missing` |
| unparseable number | `parse_number` returns `None` | cell `null`, reason `unparseable_number` | issue `unparseable_number` |
| unparseable date | all formats fail | cell `null` | issue `unparsed_date` |
| ambiguous day/month order | both orders valid for the column | first format that parses; dialect recorded | issue detail names the dialect |
| unit unknown | not in the factor table | value kept unconverted | issue `unit_unrecognised`, detail `unknown_unit` |
| unit wrong dimension | `find_dimension` mismatch | value kept unconverted | issue `unit_unrecognised`, detail `dimension_mismatch:…` |
| bound violated with a power-of-ten rescaling inside the column range | ratio test | cell `null`; candidate in `suspected_unit_error` | detail ending `NOT applied` |
| duplicate key collision across batches | key normalization | duplicates removed, kept row named | `excluded_rows` + duplicate group table |
| self-check mismatch | recomputation | `status: partial` | failing checks named in `self_check` |
| write permission denied | `OSError` from `write_all` | exception propagates, exit non-zero | Python traceback naming the path |

## Deliberate refusals

- **No imputation path exists.** There is no flag, no option and no code branch that
  fills a missing value. A caller who needs complete cases must decide that outside
  the skill, on the recorded missing classes.
- **No cross-dimension conversion.** `mg/L` to `K` returns a mismatch rather than a
  factor. Inventing one would corrupt every downstream number silently.
- **No automatic adoption of a unit-error candidate.** It is recorded with
  `"applied": false`; a human confirms it.
- **No fabricated contract fields.** An unmapped contract key goes to
  `contract_fields_unfilled`; the JSON never gains a plausible-looking placeholder.

## Recovering from a bad run

Artifacts are written to `--out` and never overwrite the input. To retry, delete the
output directory and re-run; the pipeline is deterministic, so a second run either
reproduces the first exactly or the difference is a change in the input (compare
`sources[0].sha256`).
