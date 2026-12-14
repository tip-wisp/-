# SUBMISSION — research data cleaning skill

## 好任务 (a good task)

Aggregate tables from published papers arrive as transcriptions, and transcription
is where data quietly stops being data: a lost micro sign turns `0.8 µg/L` into
`800`, a `-999` masquerades as a measurement, `n.d.` and `0` become the same cell,
and the same sample appears three times with three different spellings. The tempting
fix — fill the gaps with a column mean — destroys exactly the information the
analysis needs.

This is worth doing because the failure is systematic, not exotic: it is the step
every downstream statistic silently depends on, and it is the step that is almost
never recorded. A cleaning step that cannot be replayed cannot be reviewed, and one
that imputes cannot be told apart from the experiment it claims to describe.

The concrete problem this submission solves: given a case containing a dirty table,
a data dictionary and a cleaning workorder, produce a cleaned table **plus the record
of every decision**, so a reviewer can land on any cell, see its raw token, the rule
that changed it and the class it was assigned.

## 好作品 (a good piece of work)

The deliverable is a skill: `SKILL.md` plus a standard-library-only Python executor.

**Invocation** (one command, no install step, no pandas/numpy/scipy dependency):

```bash
python3 <skill-dir>/scripts/clean_case.py --case /input/case.json --out /app/output
```

**Input** — `case.json`, any of the shapes a case may use: records as a list of
objects, `{columns, rows}`, CSV text, or a sibling file. The dictionary, workorder
and output contract are discovered structurally, and the discovery map is emitted.

**Output** —

| Artifact | Role |
|---|---|
| `result.json` | fills the case's own `output_contract`, adds `case_id`, `status`, `sources`, `uncertainty`, `limits` |
| `cleaned_table.csv` | the cleaned table |
| `data_quality_report.md` | field-level report, numbers recomputed from the emitted table |
| `change_log.jsonl` | one line per mutation: raw, cleaned, reason, rule source |
| `case_findings.json` | discovery, workorder, every issue, self-check |

**Key methods**

1. **Contract-adaptive output.** Contract keys are matched semantically, so the same
   skill serves different case shapes. Keys it cannot fill confidently are listed in
   `contract_fields_unfilled` rather than invented.
2. **Four-class missing taxonomy.** `not_detected`, `below_lod`, `entry_missing`,
   `invalid_sentinel` stay distinct, and a measured `0` is never among them.
3. **Reversible conversion.** `Decimal` unit factors, the original token and the
   factor are all retained; cross-dimension requests are refused, not guessed.
4. **Unit-error detection without imputation.** A bound violation whose power-of-ten
   rescaling lands inside the column's own range is recorded as a candidate with
   `"applied": false` — evidence for a human, never a silent correction.
5. **Report–table binding.** `_verify_consistency` recomputes every reported count
   from the emitted table; a mismatch downgrades the run to `partial` and names the
   failing field.

**Applicable when** the input is a table plus a dictionary/workorder and the result
must be auditable. **Not applicable** to modelling, hypothesis testing or figure
design, or to tables that exist only inside a PDF or image.

**Hard boundary**: there is no imputation path in the code — no flag, no option, no
branch. That is the point of the work, not an omission.

`tests/run_checks.py` runs 39 assertions against a fixture with known injected
faults, so the claims above are executed rather than asserted.

## 好效果 (a good effect)

**Baseline comparison available in-repo, not against the platform's whiteboard.**
`tests/run_checks.py` encodes the naive workflow as explicit expectations and fails
if the skill degrades to it. Concretely, on the fault fixture the skill and a
typical one-pass script diverge in five measurable ways:

| Behaviour | Naive baseline | This skill | Assertion |
|---|---|---|---|
| `0` vs `n.d.` in `NO3_mgL` | both become NaN, `0` lost | `0` kept, `n.d.` classed `not_detected` | `true zero preserved as 0, not missing` |
| `-999` in `pH` | treated as a measured pH | classed `invalid_sentinel`, retained as missing | `pH sentinel -999 classified as invalid_sentinel` |
| `0.002 mg/L` in a `µg/L` column | left as `0.002` | converted to `2`, factor logged | `unit suffix converted` |
| 1000× transcription slip | silently kept as a real value | bound violation + candidate recorded, **not applied** | `…reports a unit-error candidate without applying it` |
| duplicates | exact-match only, `s-01 ` survives | normalized key merges the group, kept row named | `duplicate group detected` |

Report consistency is verified rather than claimed: every number in
`data_quality_report.md` is recomputed from `cleaned_table.csv`, and
`self_check.all_passed` is `true` for the fixture.

**Efficiency**: one command, no dependency install, deterministic re-runs
(byte-identical artifacts, no randomness, no model call in the pipeline).

**Honest limits**: no imputation means a downstream step needing complete cases must
make that call itself; tables embedded only in PDFs or images are out of scope;
outlier detection needs ≥4 numeric values.

## Note on the GitHub link

No public GitHub repository is supplied with this submission, so the optional
5-point GitHub link is deliberately not claimed: `GITHUB_URL.txt` is absent rather
than containing a link that does not resolve. Every other artifact is included here.

## Reproducing this submission

```bash
python3 tests/run_checks.py
rm -rf examples/example-output
python3 scripts/clean_case.py --case examples/case-mini.json --out examples/example-output
```
