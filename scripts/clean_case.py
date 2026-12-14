#!/usr/bin/env python3
"""Entry point: clean one case and write the deliverable set.

Usage:
    python3 scripts/clean_case.py --case /input/case.json --out /app/output
    python3 scripts/clean_case.py --case case.json --out ./output --quiet

Exit codes: 0 success or partial, 1 failed (no table found / unreadable case).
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
        sys.stderr.write("looked for /input/case.json and the --case value; "
                         "nothing was fabricated\n")
        return 1

    try:
        case = tableio.Case(args.case)
    except Exception as exc:                       # unreadable / undecodable input
        sys.stderr.write("could not read %s: %s\n" % (args.case, exc))
        return 1

    cleaner = pipeline.Cleaner(case).run()
    report = cleaner.report()

    if args.dry_run:
        summary = {
            "case_id": report["case_id"],
            "table_path": report["input"]["table_path"],
            "dictionary_fields": list(case.dictionary.keys()),
            "workorder_steps": len(case.workorder),
            "totals": report["totals"],
            "issues_by_type": report["issues_by_type"],
            "self_check_passed": report["self_check"].get("all_passed"),
            "dry_run": True,
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0 if report["totals"]["rows_in"] else 1

    result, _markdown = contract.write_all(case, report, args.out)

    if args.quiet:
        print("%s  status=%s  rows=%d->%d  missing=%d  issues=%d  self_check=%s"
              % (result["case_id"], result.get("status"),
                 report["totals"]["rows_in"], report["totals"]["rows_out"],
                 report["totals"]["cells_missing"], report["totals"]["issues"],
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
            "totals": report["totals"],
        }, ensure_ascii=False, indent=2, default=str))

    return 0 if report["totals"]["rows_in"] else 1


if __name__ == "__main__":
    sys.exit(main())
