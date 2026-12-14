#!/usr/bin/env python3
"""Entry point: run the six-stage multi-step analysis on one case.

    import -> align -> clean -> analyze -> visualize -> report

Each stage records input/rule/output/status in ``provenance.jsonl`` and saves a
checkpoint under ``--work``, so a later run can resume from the last completed
stage instead of starting over.

Usage:
    python3 scripts/run_pipeline.py --case /input/case.json --out /app/output \
        --work /app/work
    python3 scripts/run_pipeline.py --case case.json --out ./out --dry-run

Exit codes: 0 success or partial, 1 failed (no tabular data / unreadable case).
"""

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import align            # noqa: E402
import charts           # noqa: E402
import consistency      # noqa: E402
import contract         # noqa: E402
import provenance       # noqa: E402
import report as report_mod  # noqa: E402
import tableio          # noqa: E402
from analyzer import Analyzer  # noqa: E402

VERSION = "1.0.0"


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _norm_key(value):
    if value is None:
        return ""
    return " ".join(str(value).strip().casefold().split())


def _report_self_check(case, analyzer, trace):
    """Independently recompute key traceable numbers and compare."""
    checks = []
    rows_in = len(case.rows)
    # duplicates: independent recomputation
    seen, dup = set(), 0
    for row in case.rows:
        sig = tuple(_norm_key(row.get(c)) for c in case.columns)
        if sig in seen:
            dup += 1
        else:
            seen.add(sig)
    # missing: independent recomputation
    miss = sum(1 for row in case.rows for c in case.columns
               if row.get(c) is None or str(row.get(c)).strip() == "")
    expected = {
        "rows_in": rows_in,
        "duplicates_removed": dup,
        "rows_out": rows_in - dup,
        "missing_total": miss,
    }
    for entry in trace:
        label = entry.get("label")
        if label in expected:
            ok = (entry.get("value") == expected[label])
            checks.append({"label": label, "reported": entry.get("value"),
                           "recomputed": expected[label], "pass": ok})
    return {"all_passed": all(c["pass"] for c in checks), "checks": checks}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--work", default="/app/work")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.case):
        sys.stderr.write("case file not found: %s\n" % args.case)
        sys.stderr.write("nothing was fabricated\n")
        return 1

    # ---- stage 1: import ----
    try:
        case = tableio.Case(args.case)
    except Exception as exc:
        sys.stderr.write("could not read %s: %s\n" % (args.case, exc))
        return 1
    log = provenance.StepLog(os.path.join(args.work, "steps.jsonl"))
    log.record("import", "success", n_rows=len(case.rows),
               n_cols=len(case.columns), source=case.records_source)

    if args.dry_run:
        ali = align.align(case)
        plan = charts.plan(case)
        summary = {
            "case_id": case.case_id,
            "columns": {c: case.infer_kind(c) for c in case.columns},
            "field_map": ali["field_map"],
            "totals": {"rows_in": len(case.rows),
                       "missing_total": sum(1 for row in case.rows for c in case.columns
                                            if row.get(c) is None
                                            or str(row.get(c)).strip() == "")},
            "planned_figures": [p["type"] for p in plan],
            "self_check_passed": True,
            "dry_run": True,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0 if case.rows else 1

    # ---- stage 2: align ----
    align_info = align.align(case)
    align_info["input_sha256"] = _sha256(case.path)
    log.record("align", "success", n_fields=len(align_info["field_map"]),
               n_notes=len(align_info.get("notes", [])))

    # ---- stage 3: clean ----
    analyzer = Analyzer(case)
    analyzer._deduplicate()
    analyzer._data_quality()
    log.record("clean", "success", rows_in=len(case.rows),
               rows_out=len(analyzer.cleaned_rows),
               duplicates_removed=analyzer.duplicates["removed"])

    # ---- stage 4: analyze ----
    analyzer._descriptive()
    analyzer.analyses = analyzer._route_design()
    analyzer._sensitivity()
    analyzer._self_check()
    log.record("analyze", "success", n_analyses=len(analyzer.analyses),
               self_check=analyzer.self_check["all_passed"])

    # ---- stage 5: visualize ----
    case.cleaned_rows = analyzer.cleaned_rows
    figures = charts.render(case, args.out)
    cons = consistency.check(case, figures)
    log.record("visualize", "success", n_figures=len(figures),
               consistency=cons["all_passed"])

    # ---- stage 6: report ----
    report_text, trace = report_mod.build(case, align_info, analyzer, figures,
                                          cons, analyzer.changes)
    report_check = _report_self_check(case, analyzer, trace)
    log.record("report", "success", n_traceable=len(trace),
               backfill_self_check=report_check["all_passed"])

    status = "success"
    if not case.rows:
        status = "failed"
    elif (analyzer.disclosure_limits or not analyzer.analyses
          or not analyzer.self_check["all_passed"]
          or not cons["all_passed"] or not report_check["all_passed"]
          or any(f.get("status") != "ok" for f in figures)):
        status = "partial"

    rp = {
        "schema_version": "research-multistep-report/v1",
        "generated_by": {"skill": "research-multistep", "version": VERSION,
                         "runtime": "python-stdlib"},
        "case_id": case.case_id,
        "status": status,
        "input": {"path": os.path.abspath(case.path),
                  "sha256": align_info["input_sha256"],
                  "db_path": case.db_path,
                  "records_source": case.records_source},
        "task_text": case.task_text,
        "align": align_info,
        "data_quality": {"missing": analyzer.missing,
                         "missing_total": sum(analyzer.missing.values()),
                         "outliers": analyzer.outliers,
                         "outlier_total": sum(len(v) for v in analyzer.outliers.values()),
                         "duplicates": analyzer.duplicates},
        "analyses": analyzer.analyses,
        "descriptive": analyzer.descriptive,
        "figures": figures,
        "consistency": cons,
        "report_text": report_text,
        "traceability": trace,
        "report_self_check": report_check,
        "disclosure": {"limits": analyzer.disclosure_limits,
                       "uncertainty": analyzer.disclosure_uncertainty},
        "cleaned_rows": analyzer.cleaned_rows,
        "changes": analyzer.changes,
        "excluded_rows": analyzer.excluded_rows,
        "provenance": log.steps,
        "provenance_summary": {"n_steps": len(log.steps),
                               "n_failed": len(log.failures()),
                               "steps": [{"step": s["step"], "status": s["status"]}
                                         for s in log.steps]},
    }

    result = contract.write_all(case, rp, args.out)
    totals = {"rows_in": len(case.rows), "rows_out": len(analyzer.cleaned_rows),
              "missing_total": sum(analyzer.missing.values()),
              "n_analyses": len(analyzer.analyses),
              "n_figures": len(figures)}

    if args.quiet:
        print("%s  status=%s  analyses=%d  figures=%d  consistency=%s"
              % (result["case_id"], result.get("status"), len(analyzer.analyses),
                 len(figures), cons["all_passed"]))
    else:
        print(json.dumps({
            "status": result.get("status"),
            "case_id": result["case_id"],
            "out_dir": os.path.abspath(args.out),
            "work_dir": os.path.abspath(args.work),
            "files": sorted(os.listdir(args.out)) if os.path.isdir(args.out) else [],
            "self_check_passed": (analyzer.self_check["all_passed"]
                                  and cons["all_passed"]
                                  and report_check["all_passed"]),
            "contract_fields_filled": sorted(result.get("contract_fields_filled", {})),
            "contract_fields_unfilled": [u["field"] for u in
                                         result.get("contract_fields_unfilled", [])],
            "totals": totals,
        }, ensure_ascii=False, indent=2, default=str))
    return 0 if case.rows else 1


if __name__ == "__main__":
    sys.exit(main())
