#!/usr/bin/env python3
"""Self-checks for the cleaning skill.

Run:  python3 tests/run_checks.py
Each case injects faults whose ground truth is known here, so the assertions
test detection and policy rather than "it ran".
"""

import json
import os
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import contract       # noqa: E402
import pipeline       # noqa: E402
import tableio        # noqa: E402

PASS, FAIL = [], []


def check(name, condition, detail=""):
    (PASS if condition else FAIL).append(name)
    print(("  PASS  " if condition else "  FAIL  ") + name + (("  — " + str(detail)) if not condition else ""))


def run_case(payload, name="case"):
    tmp = tempfile.mkdtemp(prefix="clean-%s-" % name)
    path = os.path.join(tmp, "case.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    case = tableio.Case(path)
    cleaner = pipeline.Cleaner(case).run()
    return case, cleaner, cleaner.report()


def full_fault_case():
    """A transcription of a published aggregate table with injected faults."""
    rows = [
        # clean baseline row
        {"sample_id": "S-01", "site": "Zurich", "collection_date": "2021-03-05",
         "pH": "7.2", "NO3_mgL": "12.5", "Hg_ugL": "0.8"},
        # trailing space + lowercase -> near duplicate of S-01 body but different date
        {"sample_id": "s-01 ", "site": "Zurich", "collection_date": "2021-03-05",
         "pH": "7.2", "NO3_mgL": "12.5", "Hg_ugL": "0.8"},
        # mojibake site, sentinel pH, decimal comma
        {"sample_id": "S-02", "site": "ZÃ¼rich", "collection_date": "05/03/2021",
         "pH": "-999", "NO3_mgL": "0,45", "Hg_ugL": "1.2"},
        # empty cell, not-detected, unit suffix, mg/L value needing x1000
        {"sample_id": "S-03", "site": "Bern", "collection_date": "2021/3/7",
         "pH": "", "NO3_mgL": "n.d.", "Hg_ugL": "0.002 mg/L"},
        # true zero must NOT become missing
        {"sample_id": "S-04", "site": "Bern", "collection_date": "2021-03-08",
         "pH": "6.9", "NO3_mgL": "0", "Hg_ugL": "n.d."},
        # scientific notation, mojibake unit, outlier 1000x
        {"sample_id": "S-05", "site": "Luzern", "collection_date": "2021-03-09",
         "pH": "7.0", "NO3_mgL": "1.2E-1", "Hg_ugL": "800"},
        # below detection limit with operator
        {"sample_id": "S-06", "site": "Luzern", "collection_date": "2021-03-10",
         "pH": "7.4", "NO3_mgL": "<0.01", "Hg_ugL": "0.9"},
        # exact duplicate of S-01 (same key, fewer filled) -> remove one
        {"sample_id": "S-01", "site": "Zurich", "collection_date": "2021-03-05",
         "pH": "7.2", "NO3_mgL": None, "Hg_ugL": "0.8"},
    ]
    dictionary = {
        "sample_id": {"type": "string", "primary_key": True, "description": "sampling identifier"},
        "site": {"type": "string", "description": "site name as printed"},
        "collection_date": {"type": "date", "description": "sampling date"},
        "pH": {"type": "number", "unit": "pH", "min": 0, "max": 14,
               "sentinels": ["-999"], "description": "acidity"},
        "NO3_mgL": {"type": "number", "unit": "mg/L", "min": 0, "max": 500,
                    "description": "nitrate as N"},
        "Hg_ugL": {"type": "number", "unit": "µg/L", "min": 0, "max": 100,
                   "description": "dissolved mercury"},
    }
    workorder = [
        "Repair characters damaged by a mis-declared export encoding.",
        "Normalise dates to ISO 8601 using the column's own convention.",
        "Convert every value to the unit declared in the dictionary.",
        "Treat -999 and empty cells as missing; do not impute.",
        "Merge records that share the sampling key, keeping the most complete one.",
    ]
    return {
        "case_id": "fixture-full-faults",
        "task": "Clean the transcription and report every change.",
        "data_dictionary": dictionary,
        "cleaning_workorder": workorder,
        "records": rows,
        "output_contract": {
            "cleaned_table": "records after cleaning",
            "issues": "every problem found",
            "quality_report": "field-level summary",
            "summary": "one paragraph",
            "status": "success | partial | failed",
        },
    }


def test_full_faults():
    print("\n[1] full fault fixture")
    case, cleaner, report = run_case(full_fault_case(), "full")
    issues = report["issues"]
    kinds = {i["type"] for i in issues}
    fields = report["fields"]

    check("mojibake repaired", "encoding_mojibake" in kinds, kinds)
    check("encoding fix landed in the table",
          any(r["site"] == "Zürich" for r in report["cleaned_rows"]),
          [r["site"] for r in report["cleaned_rows"]])

    ph = fields["pH"]
    check("pH sentinel -999 classified as invalid_sentinel",
          ph["missing_by_reason"].get("invalid_sentinel") == 1, ph["missing_by_reason"])
    check("pH empty cell classified as entry_missing",
          ph["missing_by_reason"].get("entry_missing") == 1, ph["missing_by_reason"])
    check("pH out-of-range values are not imputed",
          all(r["pH"] is None for r in report["cleaned_rows"]
              if r["pH"] is not None and not (0 <= r["pH"] <= 14)))

    no3 = fields["NO3_mgL"]
    check("NO3 not-detected classified separately",
          no3["missing_by_reason"].get("not_detected") == 1, no3["missing_by_reason"])
    check("NO3 below-LOD recorded from censoring operator",
          any(i["type"] == "value_censored" and i["column"] == "NO3_mgL" for i in issues),
          [i["type"] for i in issues if i["column"] == "NO3_mgL"])
    check("decimal comma parsed to 0.45",
          any(r["NO3_mgL"] == 0.45 for r in report["cleaned_rows"]),
          [r["NO3_mgL"] for r in report["cleaned_rows"]])
    check("scientific notation parsed to 0.12",
          any(r["NO3_mgL"] == 0.12 for r in report["cleaned_rows"]),
          [r["NO3_mgL"] for r in report["cleaned_rows"]])
    check("true zero preserved as 0, not missing",
          any(r["NO3_mgL"] == 0 for r in report["cleaned_rows"]),
          [r["NO3_mgL"] for r in report["cleaned_rows"]])

    hg = fields["Hg_ugL"]
    check("unit suffix converted (0.002 mg/L -> 2 ug/L)",
          any(r["Hg_ugL"] == 2 for r in report["cleaned_rows"]),
          [r["Hg_ugL"] for r in report["cleaned_rows"]])
    check("unit conversion counted", hg["converted"] >= 1, hg["converted"])
    check("1000x value rejected by physical bound, not imputed",
          hg["invalid_range"] == 1 and all(r["Hg_ugL"] is None for r in report["cleaned_rows"]
                                           if r["Hg_ugL"] == 800),
          (hg["invalid_range"], [r["Hg_ugL"] for r in report["cleaned_rows"]]))
    check("1000x value reports a unit-error candidate without applying it",
          any(i["type"] == "suspected_unit_error" and "NOT applied" in str(i.get("detail"))
              for i in issues),
          [i["type"] for i in issues if i["column"] == "Hg_ugL"])
    check("no cleaned cell was invented (Hg has exactly 4 valid values)",
          len([r for r in report["cleaned_rows"] if r["Hg_ugL"] is not None]) == 4,
          [r["Hg_ugL"] for r in report["cleaned_rows"]])

    check("duplicate group detected", report["duplicates"]["groups"] >= 1,
          report["duplicates"])
    check("duplicate records excluded", report["duplicates"]["removed"] >= 1,
          report["duplicates"])
    check("rows_out = rows_in - removed",
          report["totals"]["rows_out"] == report["totals"]["rows_in"] - report["duplicates"]["removed"],
          report["totals"])

    dates = [r["collection_date"] for r in report["cleaned_rows"]]
    check("dates normalised to ISO", all(isinstance(d, str) and len(d) == 10 and d[4] == "-"
                                         for d in dates if d), dates)

    check("self-check passes", report["self_check"]["all_passed"],
          [c for c in report["self_check"]["checks"] if not c["pass"]][:3])

    result = contract.build_result(case, report)
    for key in ("cleaned_table", "issues", "quality_report", "summary", "status"):
        check("contract field filled: %s" % key, key in result, list(result))
    check("case_id present", result["case_id"] == "fixture-full-faults")
    check("uncertainty recorded", bool(result["uncertainty"]), result["uncertainty"])
    return case, report


def test_bare_records():
    print("\n[2] no dictionary, no contract, bare records")
    payload = {"id": "bare", "records": [
        {"a": "1", "b": "x"}, {"a": "2", "b": "y"}, {"a": "", "b": "x"}]}
    case, cleaner, report = run_case(payload, "bare")
    check("pipeline completes", report["totals"]["rows_in"] == 3, report["totals"])
    check("missing inferred without dictionary",
          report["totals"]["cells_missing"] == 1, report["totals"])
    result = contract.build_result(case, report)
    check("full evidence emitted when no contract",
          "contract_note" in result and "cleaned_table" in result, list(result))


def test_shapes():
    print("\n[3] table container shapes")
    shapes = {
        "columns_rows": {"table": {"columns": ["a", "b"], "rows": [[1, 2], [3, 4]]}},
        "csv_string": {"dataset": "a,b\n1,2\n3,4\n"},
        "list_of_dicts": {"observations": [{"a": 1, "b": 2}, {"a": 3, "b": 4}]},
    }
    for name, payload in shapes.items():
        _, _, report = run_case(payload, name)
        check("shape %s parsed" % name, report["totals"]["rows_in"] == 2, report["totals"])


def test_empty_and_broken():
    print("\n[4] empty and unreadable inputs")
    _, _, report = run_case({"id": "empty", "records": []}, "empty")
    check("empty table yields zero rows", report["totals"]["rows_in"] == 0)

    tmp = tempfile.mkdtemp(prefix="broken-")
    bad = os.path.join(tmp, "case.json")
    with open(bad, "wb") as fh:
        fh.write(b"\x00\x01\x02 not json at all")
    failed = False
    try:
        tableio.Case(bad)
    except Exception:
        failed = True
    check("corrupt case raises instead of fabricating", failed)

    missing = subprocess.run(
        [sys.executable, os.path.join(SCRIPTS, "clean_case.py"),
         "--case", os.path.join(tmp, "does-not-exist.json"), "--out", tmp],
        capture_output=True, text=True)
    check("missing case exits nonzero with a message",
          missing.returncode != 0 and "not found" in (missing.stderr or ""),
          missing.stderr)


def test_unit_guard():
    print("\n[5] unit conversion refuses cross-dimension")
    import parsing
    value, note = parsing.convert_unit(parsing.parse_number("5")[0], "mg/L", "K")
    check("mg/L -> K refused", value is None and "dimension_mismatch" in str(note), note)
    value, _ = parsing.convert_unit(parsing.parse_number("1")[0], "mg/L", "µg/mL")
    check("mg/L -> µg/mL is identity", value == 1, value)
    value, _ = parsing.convert_unit(parsing.parse_number("0")[0], "°C", "K")
    check("0 °C -> 273.15 K", str(value) == "273.15", value)


def main():
    test_full_faults()
    test_bare_records()
    test_shapes()
    test_empty_and_broken()
    test_unit_guard()
    print("\n%d passed, %d failed" % (len(PASS), len(FAIL)))
    if FAIL:
        print("failed: " + ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
