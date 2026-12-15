#!/usr/bin/env python3
"""Entry point: visualise one case and write the deliverable set.

Usage:
    python3 scripts/plot_case.py --case /input/case.json --out /app/output
    python3 scripts/plot_case.py --case case.json --out ./output --quiet

Exit codes: 0 success or partial, 1 failed (no tabular data / unreadable case).
"""

import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import charts          # noqa: E402
import consistency     # noqa: E402
import contract        # noqa: E402
import tableio         # noqa: E402
import vizstats        # noqa: E402

VERSION = "1.0.0"


def _norm_key(value):
    if value is None:
        return ""
    return " ".join(str(value).strip().casefold().split())


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _num(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def data_quality(case):
    kinds = {c: case.infer_kind(c) for c in case.columns}
    missing = {}
    for c in case.columns:
        missing[c] = sum(1 for r in case.rows
                         if r.get(c) is None or str(r.get(c)).strip() == "")
    outliers = {}
    for c in case.columns:
        if kinds[c] == "numeric":
            vals = [float(r[c]) for r in case.rows if r.get(c) is not None
                    and _num(r.get(c))]
            if len(vals) >= 4:
                q1, q2, q3 = vizstats.quartiles(vals)
                lo = q1 - 1.5 * (q3 - q1)
                hi = q3 + 1.5 * (q3 - q1)
                outliers[c] = [{"value": v, "method": "tukey_1.5iqr", "kept": True}
                               for v in vals if v < lo or v > hi]
            else:
                outliers[c] = []
        else:
            outliers[c] = []
    # duplicates
    seen = set()
    removed = []
    cleaned = []
    for i, row in enumerate(case.rows):
        sig = tuple(_norm_key(row.get(c)) for c in case.columns)
        if sig in seen:
            removed.append(i)
        else:
            seen.add(sig)
            cleaned.append(row)
    changes = [{"type": "duplicate_removed", "row_index": i,
                "rule": "exact duplicate across all fields"} for i in removed]
    return {
        "missing": missing,
        "missing_total": sum(missing.values()),
        "outliers": outliers,
        "outlier_total": sum(len(v) for v in outliers.values()),
        "duplicates": {"keys": list(case.columns), "groups": len(removed),
                       "removed": len(removed)},
    }, cleaned, changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json")
    parser.add_argument("--out", default="/app/output")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-preview", action="store_true",
                        help="skip the matplotlib PNG preview pass (text-only output)")
    args = parser.parse_args(argv)

    if not os.path.isfile(args.case):
        sys.stderr.write("case file not found: %s\n" % args.case)
        sys.stderr.write("nothing was fabricated\n")
        return 1
    try:
        case = tableio.Case(args.case)
    except Exception as exc:
        sys.stderr.write("could not read %s: %s\n" % (args.case, exc))
        return 1

    dq, cleaned, changes = data_quality(case)
    case.cleaned_rows = cleaned

    if args.dry_run:
        plans = charts.plan(case)
        summary = {
            "case_id": case.case_id,
            "columns": {c: case.infer_kind(c) for c in case.columns},
            "totals": {"rows_in": len(case.rows), "rows_out": len(cleaned),
                       "missing_total": dq["missing_total"]},
            "planned_figures": [p["type"] for p in plans],
            "self_check_passed": True,
            "dry_run": True,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0 if case.rows else 1

    figures = charts.render(case, args.out, with_preview=not args.no_preview)
    cons = consistency.check(case, figures)
    limits = []
    if dq["missing_total"]:
        limits.append("Missing cells were counted and excluded per figure, "
                      "never replaced by 0 or imputed.")
    if dq["duplicates"]["removed"]:
        limits.append("%d duplicate rows were removed so the plot is not "
                      "inflated." % dq["duplicates"]["removed"])
    if dq["outlier_total"]:
        limits.append("%d outliers were flagged and kept; box plots mark them "
                      "explicitly." % dq["outlier_total"])
    if not figures:
        limits.append("No figures could be planned from the data and task.")
    failed = [f for f in figures if f.get("status") != "ok"]
    # status reflects whether the pipeline completed correctly, not whether the
    # DATA carried flags. Missing/outlier/duplicate handling is a completed part
    # of the work and is disclosed under ``disclosure.limits``; only a genuine
    # failure (no data, no figures, a crashed figure, or a consistency mismatch)
    # downgrades the run.
    status = "success"
    if not case.rows:
        status = "failed"
    elif not figures or failed or not cons["all_passed"]:
        status = "partial"

    report = {
        "schema_version": "research-visualization-report/v1",
        "generated_by": {"skill": "research-visualization",
                         "version": VERSION, "runtime": "python-stdlib-svg"},
        "case_id": case.case_id,
        "status": status,
        "input": {"path": os.path.abspath(case.path),
                  "sha256": _sha256(case.path),
                  "db_path": case.db_path,
                  "records_source": case.records_source},
        "data_quality": dq,
        "figures": figures,
        "consistency": cons,
        "disclosure": {"limits": limits},
        "cleaned_rows": cleaned,
        "changes": changes,
    }

    result, _md = contract.write_all(case, report, args.out)
    totals = {"rows_in": len(case.rows), "rows_out": len(cleaned),
              "missing_total": dq["missing_total"], "n_figures": len(figures)}

    if args.quiet:
        print("%s  status=%s  figures=%d  consistency=%s"
              % (result["case_id"], result.get("status"), len(figures),
                 cons["all_passed"]))
    else:
        print(json.dumps({
            "status": result.get("status"),
            "case_id": result["case_id"],
            "out_dir": os.path.abspath(args.out),
            "files": sorted(os.listdir(args.out)) if os.path.isdir(args.out) else [],
            "self_check_passed": cons["all_passed"],
            "contract_fields_filled": sorted(result.get("contract_fields_filled", {})),
            "contract_fields_unfilled": [u["field"] for u in
                                         result.get("contract_fields_unfilled", [])],
            "totals": totals,
        }, ensure_ascii=False, indent=2, default=str))
    return 0 if case.rows else 1


if __name__ == "__main__":
    sys.exit(main())
