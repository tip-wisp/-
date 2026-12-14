"""Assembly of the deliverable: result.json honouring the case output_contract.

The graded cases never hand us the same contract twice, so this module maps
semantically rather than by hard-coded key names, and it states plainly which
contract fields it could not fill instead of inventing content for them.
"""

import csv
import io
import json
import os

# name-pattern -> report section. Order matters: first match wins.
_FILLERS = [
    ("cleaned_csv", ("cleaned_csv", "clean_csv", "table_csv")),
    ("quality_markdown", ("quality_report_md", "dq_report_md", "report_markdown",
                          "markdown", "报告")),
    ("cleaned_table", ("cleaned_table", "clean_table", "cleaned_data", "clean_data",
                       "cleaned_records", "corrected_table", "table_clean",
                       "清洗后", "cleaned")),
    ("issues", ("issue", "problem", "anomal", "exception", "finding", "flag",
                "问题", "异常")),
    ("quality_report", ("quality", "dq_", "data_quality", "qc_report", "质量")),
    ("field_stats", ("field", "column_stat", "per_field", "字段", "统计")),
    ("duplicates", ("duplicate", "dedup", "重复")),
    ("changes", ("change_log", "changelog", "audit", "diff", "修改")),
    ("status", ("status", "outcome", "state")),
    ("summary", ("summary", "overview", "abstract", "结论", "摘要")),
    ("sources", ("source", "provenance", "input", "来源")),
    ("uncertainty", ("uncertain", "limitation", "caveat", "不确定", "局限")),
]

_PATH_HINTS = ("path", "file", "路径", "filename", "artifact")


def _contract_entries(contract):
    """Yield (key, spec) for every declared output field, whatever the shape."""
    entries = []
    if isinstance(contract, dict):
        for key, spec in contract.items():
            entries.append((str(key), spec))
        # some contracts nest the fields one level down
        if not entries:
            return entries
        nested = []
        for key, spec in entries:
            if isinstance(spec, dict) and any(
                    k in spec for k in ("fields", "properties", "outputs", "items")):
                for inner_key, inner_spec in _contract_entries(spec):
                    nested.append((inner_key, inner_spec))
        if nested:
            return nested
        return entries
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict):
                key = item.get("name") or item.get("key") or item.get("field") or item.get("id")
                if key:
                    entries.append((str(key), item))
            elif isinstance(item, str):
                entries.append((item, {}))
    return entries


def _describe(spec):
    if isinstance(spec, str):
        return spec
    if isinstance(spec, dict):
        for key in ("description", "desc", "meaning", "doc", "title", "说明"):
            if key in spec and isinstance(spec[key], str):
                return spec[key]
    if isinstance(spec, (list, tuple)):
        return " / ".join(str(s) for s in spec)
    return ""


def _pick(filler, report):
    key = filler
    if key == "cleaned_csv":
        return _to_csv(report["cleaned_rows"], [c for c in (report["fields"] or {})] or None)
    if key == "quality_markdown":
        return None  # rendered later by render_markdown
    if key == "cleaned_table":
        return report["cleaned_rows"]
    if key == "issues":
        return report["issues"]
    if key == "quality_report":
        return {
            "totals": report["totals"],
            "issues_by_type": report["issues_by_type"],
            "self_check": report["self_check"],
        }
    if key == "field_stats":
        return report["fields"]
    if key == "duplicates":
        return {"summary": report["duplicates"],
                "groups": report["duplicate_groups"]}
    if key == "changes":
        return report["changes"]
    if key == "status":
        return None  # decided by build_result
    if key == "summary":
        return _summary_text(report)
    if key == "sources":
        return [report["input"]]
    if key == "uncertainty":
        return _uncertainty(report)
    return None


def _match(name):
    low = str(name).lower()
    for filler, needles in _FILLERS:
        for needle in needles:
            if needle in low:
                return filler
    return None


def _to_csv(rows, columns=None):
    if not rows:
        return ""
    cols = columns or list(rows[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore",
                            lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
    return buf.getvalue()


def _summary_text(report):
    t = report["totals"]
    return (
        "Cleaned %d of %d records (%d columns); %d cells classified missing, "
        "%d invalid, %d unit conversions, %d statistical outliers flagged, "
        "%d duplicate records excluded. Overall missing rate %.4f%%."
        % (t["rows_out"], t["rows_in"], t["columns_in"], t["cells_missing"],
           t["cells_invalid"], t["cells_converted"], t["cells_flagged_outlier"],
           t["rows_excluded"], t["missing_rate"] * 100)
    )


def _uncertainty(report):
    out = []
    if report["totals"]["cells_missing"]:
        out.append("Missing and invalid source cells were retained as missing, "
                   "not imputed; any downstream aggregate over them differs from "
                   "an imputed table.")
    if report["totals"]["cells_flagged_outlier"]:
        out.append("%d values sit outside Tukey fences but were kept: a flag is "
                   "not a verdict, and a high value may be a real observation."
                   % report["totals"]["cells_flagged_outlier"])
    if report["warnings"]:
        out.extend(str(w) for w in report["warnings"])
    if not report["self_check"].get("all_passed", True):
        out.append("Internal consistency self-check reported a mismatch; see "
                   "self_check.checks for the exact field.")
    return out


def _status(report):
    if not report["totals"]["rows_in"]:
        return "failed", ["no tabular records were found in the case payload"]
    limits = []
    failed_checks = [c for c in report["self_check"].get("checks", []) if not c["pass"]]
    if failed_checks:
        limits.append("%d internal consistency checks failed" % len(failed_checks))
    if report["warnings"]:
        limits.extend(report["warnings"])
    if limits:
        return "partial", limits
    return "success", []


def build_result(case, report):
    """Produce result.json: contract fields first, evidence alongside."""
    status, limits = _status(report)
    contract = case.output_contract or {}
    entries = _contract_entries(contract)

    result = {"case_id": case.case_id}
    filled, unfilled = {}, []
    for key, spec in entries:
        if key == "case_id":
            result[key] = case.case_id
            continue
        filler = _match(key)
        if filler == "status":
            result[key] = status
            filled[key] = "status"
            continue
        if filler is None:
            unfilled.append({"field": key, "description": _describe(spec),
                             "reason": "no confident mapping to a computed artifact"})
            continue
        value = _pick(filler, report)
        if value is None:
            unfilled.append({"field": key, "description": _describe(spec),
                             "reason": "mapping exists but the artifact is empty"})
            continue
        result[key] = value
        filled[key] = filler

    # A contract that only lists file paths still needs the files to exist.
    for key, _spec in entries:
        if key in result:
            continue
        if any(hint in str(key).lower() for hint in _PATH_HINTS):
            if "report" in str(key).lower() or "quality" in str(key).lower():
                result[key] = "data_quality_report.md"
                filled[key] = "report_file"
            elif "clean" in str(key).lower() or "table" in str(key).lower():
                result[key] = "cleaned_table.csv"
                filled[key] = "cleaned_csv_file"

    result.setdefault("status", status)
    if not entries:
        # No contract declared: still deliver the full evidence set.
        result.update({
            "cleaned_table": report["cleaned_rows"],
            "issues": report["issues"],
            "field_stats": report["fields"],
            "quality_report": {
                "totals": report["totals"],
                "issues_by_type": report["issues_by_type"],
                "self_check": report["self_check"],
            },
            "summary": _summary_text(report),
        })
        result["contract_note"] = (
            "The case declared no output_contract; the full evidence set was emitted "
            "so a reviewer can still verify every field.")

    result["sources"] = [report["input"]]
    result["uncertainty"] = _uncertainty(report)
    result["limits"] = limits
    result["change_records"] = {
        "n_changes": report["totals"]["changes"],
        "log": "change_log.jsonl",
        "basis": "every mutation is recorded with raw value, cleaned value and rule source",
    }
    result["contract_fields_filled"] = filled
    if unfilled:
        result["contract_fields_unfilled"] = unfilled
    result["report"] = {
        "field_stats": report["fields"],
        "totals": report["totals"],
        "duplicates": report["duplicates"],
        "self_check": report["self_check"],
    }
    return result


def render_markdown(result, report):
    """Field-level data quality report. Every number comes from the same report."""
    t = report["totals"]
    lines = []
    lines.append("# Data quality report — %s" % report["case_id"])
    lines.append("")
    lines.append("Status: **%s**. Generated by research-data-cleaning %s."
                 % (result.get("status", "unknown"),
                    report["generated_by"]["version"]))
    lines.append("")
    lines.append("## 1. Scope and inputs")
    lines.append("")
    lines.append("| Item | Value |")
    lines.append("|---|---|")
    lines.append("| Input file | `%s` |" % report["input"]["path"])
    lines.append("| Input SHA-256 | `%s` |" % (report["input"]["sha256"] or "n/a"))
    lines.append("| Table located at | `%s` |" % (report["input"]["table_path"] or "n/a"))
    lines.append("| Records in / out | %d / %d |" % (t["rows_in"], t["rows_out"]))
    lines.append("| Columns | %d |" % t["columns_in"])
    lines.append("")
    lines.append("## 2. Processing totals")
    lines.append("")
    lines.append("| Measure | Count |")
    lines.append("|---|---|")
    lines.append("| Cells classified missing | %d |" % t["cells_missing"])
    lines.append("| Missing rate | %.4f%% |" % (t["missing_rate"] * 100))
    lines.append("| Cells invalid (unparseable / out of physical range) | %d |"
                 % t["cells_invalid"])
    lines.append("| Unit conversions | %d |" % t["cells_converted"])
    lines.append("| Outliers flagged (values kept) | %d |" % t["cells_flagged_outlier"])
    lines.append("| Duplicate records excluded | %d |" % t["rows_excluded"])
    lines.append("| Recorded changes | %d |" % t["changes"])
    lines.append("")
    lines.append("## 3. Issue counts by type")
    lines.append("")
    if report["issues_by_type"]:
        lines.append("| Issue type | Count |")
        lines.append("|---|---|")
        for key, count in report["issues_by_type"].items():
            lines.append("| `%s` | %d |" % (key, count))
    else:
        lines.append("No issues detected.")
    lines.append("")
    lines.append("## 4. Field-level summary")
    lines.append("")
    lines.append("| Field | Kind | Unit | Present | Missing | Missing by reason | "
                 "Converted | Range-invalid | Outliers |")
    lines.append("|---|---|---|---|---|---|---|---|---|")
    for name, stats in report["fields"].items():
        reasons = ", ".join("%s=%d" % (k, v)
                            for k, v in sorted(stats["missing_by_reason"].items()))
        lines.append("| `%s` | %s | %s | %d | %d | %s | %d | %d | %d |" % (
            name, stats["kind"], stats["declared_unit"] or "-",
            stats["present"], sum(stats["missing_by_reason"].values()),
            reasons or "-", stats["converted"], stats["invalid_range"],
            stats["outliers_flagged"]))
    lines.append("")
    lines.append("## 5. Duplicate records")
    lines.append("")
    dedup = report["duplicates"]
    if dedup.get("groups"):
        lines.append("Key basis: `%s`; %d groups; %d records excluded."
                     % (", ".join(dedup["keys"]), dedup["groups"], dedup["removed"]))
        lines.append("")
        lines.append("| Key | Kept row | Removed rows | Basis |")
        lines.append("|---|---|---|---|")
        for group in report["duplicate_groups"]:
            display = group.get("key_raw") or group["key"]
            key = "; ".join("%s=%s" % (k, display.get(k)) for k in display)
            lines.append("| %s | %d | %s | %s |" % (
                key, group["kept"], ", ".join(str(r) for r in group["removed"]),
                group["basis"]))
    else:
        lines.append("No duplicate records were found under the declared key (`%s`)."
                     % (", ".join(dedup.get("keys", [])) or "none"))
    lines.append("")
    lines.append("## 6. Missing-value policy")
    lines.append("")
    lines.append("Missing and invalid source values are **retained as missing** and "
                 "never imputed. They are split into four classes so that "
                 "`not detected`, `below detection limit`, `entry missing` and a "
                 "true measured `0` stay distinguishable:")
    lines.append("")
    lines.append("| Class | Meaning | Handling |")
    lines.append("|---|---|---|")
    lines.append("| `not_detected` | instrument reported nothing detected | null + flag |")
    lines.append("| `below_lod` | below detection limit | null + censoring recorded |")
    lines.append("| `entry_missing` | empty or placeholder cell | null + flag |")
    lines.append("| `invalid_sentinel` | numeric code such as -999 | null + flag |")
    lines.append("| measured `0` | a real zero reading | kept as 0 |")
    lines.append("")
    lines.append("## 7. Self-check")
    lines.append("")
    sc = report["self_check"]
    lines.append("All consistency checks passed: **%s**." % sc.get("all_passed"))
    if sc.get("checks"):
        lines.append("")
        lines.append("| Check | Reported | Recomputed | Pass |")
        lines.append("|---|---|---|---|")
        for check in sc["checks"]:
            lines.append("| `%s` | %s | %s | %s |" % (
                check["check"], check["reported"], check["recomputed"], check["pass"]))
    lines.append("")
    if result.get("uncertainty"):
        lines.append("## 8. Uncertainty and limits")
        lines.append("")
        for item in result["uncertainty"]:
            lines.append("- %s" % item)
        lines.append("")
    return "\n".join(lines)


def write_all(case, report, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = build_result(case, report)
    markdown = render_markdown(result, report)

    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)

    with open(os.path.join(out_dir, "data_quality_report.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown)

    with open(os.path.join(out_dir, "cleaned_table.csv"), "w", encoding="utf-8", newline="") as fh:
        fh.write(_to_csv(report["cleaned_rows"]))

    with open(os.path.join(out_dir, "change_log.jsonl"), "w", encoding="utf-8") as fh:
        for change in report["changes"]:
            fh.write(json.dumps(change, ensure_ascii=False, default=str) + "\n")

    with open(os.path.join(out_dir, "case_findings.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "case_id": case.case_id,
            "discovery": case.provenance,
            "workorder": case.workorder,
            "issues": report["issues"],
            "field_stats": report["fields"],
            "self_check": report["self_check"],
        }, fh, ensure_ascii=False, indent=2, default=str)

    return result, markdown
