# Example: one input, one invocation, one illustrative output

> Everything in `example-output/` is an **example**, produced from the small fixture
> in this directory. It is not a graded case result and must not be presented as one.

## Input

`examples/case-mini.json` — a five-row transcription with deliberately injected
faults: an encoding-damaged site name, two date layouts, a `-999` sentinel, an empty
cell, a `n.d.` value, a decimal comma, a unit expressed in `mg/L` inside a `µg/L`
column, a near-duplicate sample id (`s-01 ` vs `S-01`), and a true measured `0`.

## Invocation

```bash
python3 scripts/clean_case.py --case examples/case-mini.json --out examples/example-output
```

## Illustrative output

`examples/example-output/cleaned_table.csv`:

```csv
sample_id,site,collection_date,pH,NO3_mgL,Hg_ugL
S-01,Zurich,2021-03-05,7.2,12.5,0.8
S-02,Zürich,2021-03-07,,0.45,1.2
S-03,Bern,2021-03-08,,,2
S-04,Bern,2021-03-09,6.9,0,
```

What the run decided, and why:

| Observation | Decision | Evidence |
|---|---|---|
| `ZÃ¼rich` | repaired to `Zürich` | `encoding_mojibake` in the change log |
| `05/03/2021`, `2021/3/7` | `2021-03-05`, `2021-03-07` | `date_normalized` |
| `-999` in `pH` | missing, class `invalid_sentinel` | dictionary sentinel list |
| empty `pH` | missing, class `entry_missing` | default vocabulary |
| `n.d.` in `NO3_mgL` | missing, class `not_detected` | distinct from a zero |
| `0` in `NO3_mgL` | **kept as `0`** | a zero is a measurement |
| `0,45` | `0.45` | decimal comma repaired |
| `0.002 mg/L` in `Hg_ugL` | `2` µg/L | unit conversion, factor recorded |
| `s-01 ` vs `S-01` | one row kept, one excluded | key normalization |
| 5 rows in / 4 out | duplicate removed | `excluded_rows` |

`result.json` for this example fills every declared contract key
(`cleaned_table`, `issues`, `quality_report`, `summary`, `status`) and reports
`"self_check": {"all_passed": true}`.

## Reproducing the example

```bash
rm -rf examples/example-output
python3 scripts/clean_case.py --case examples/case-mini.json --out examples/example-output
python3 tests/run_checks.py        # 39 assertions over the fault fixture
```
