#!/usr/bin/env python3
"""Entry point: analyse one case and write the deliverable set.

Usage:
    python3 scripts/analyze_case.py --case /input/case.json --out /app/output
    python3 scripts/analyze_case.py --case case.json --out ./output --quiet

Exit codes: 0 success or partial, 1 failed (no tabular data / unreadable case).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import contract          # noqa: E402
import pipeline          # noqa: E402
import tableio           # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", default="/input/case.json",
                        help="path to case.json (default: /input/case.json)")
    parser.add_argument("--out", default="/app/output",
                        help="output directory (default: /app/output)")
    parser.add_argument("--quiet", action="store_true",
                        help="print only a one-line summary")
    parser.add_argument("--dry-run", action="store_true",
                        help="run the pipeline without writing files")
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

    analyzer = pipeline.Analyzer(case).run()
    report = analyzer.report()
    totals = {
        "rows_in": len(case.rows),
        "rows_out": len(report["cleaned_rows"]),
        "missing_total": report["data_quality"]["missing_total"],
        "n_analyses": len(report["analyses"]),
    }

    if args.dry_run:
        summary = {
            "case_id": report["case_id"],
            "records_source": report["input"]["records_source"],
            "db_path": report["input"]["db_path"],
            "columns": report["columns"],
            "totals": totals,
            "analyses": [a.get("id") for a in report["analyses"]],
            "self_check_passed": report["self_check"].get("all_passed"),
            "dry_run": True,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0 if case.rows else 1

    result, _markdown = contract.write_all(case, report, args.out)

    if args.quiet:
        print("%s  status=%s  rows=%d->%d  analyses=%d  self_check=%s"
              % (result["case_id"], result.get("status"),
                 totals["rows_in"], totals["rows_out"], totals["n_analyses"],
                 report["self_check"].get("all_passed")))
    else:
        print(json.dumps({
            "status": result.get("status"),
            "case_id": result["case_id"],
            "out_dir": os.path.abspath(args.out),
            "files": sorted(os.listdir(args.out)) if os.path.isdir(args.out) else [],
            "self_check_passed": report["self_check"].get("all_passed"),
            "contract_fields_filled": sorted(result.get("contract_fields_filled", {})),
            "contract_fields_unfilled": [u["field"] for u in
                                         result.get("contract_fields_unfilled", [])],
            "totals": totals,
        }, ensure_ascii=False, indent=2, default=str))

    return 0 if case.rows else 1


if __name__ == "__main__":
    sys.exit(main())
