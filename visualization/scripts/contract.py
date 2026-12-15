"""Assemble the visualization deliverable: result.json and the report.

Contract fields are matched semantically and anything that cannot be filled is
listed under ``contract_fields_unfilled`` instead of being invented.
"""

import csv
import io
import json
import os

_FILLERS = [
    ("figures", ("figure", "plot", "chart", "图", "fig")),
    ("captions", ("caption", "legend", "图注", "标注")),
    ("data_quality", ("quality", "missing", "outlier", "duplicate", "质量",
                      "缺失", "异常", "重复", "清洗")),
    ("cleaned_table", ("cleaned", "clean", "table", "records", "清洗后", "数据")),
    ("status", ("status", "outcome", "state")),
    ("sources", ("source", "provenance", "input", "来源")),
    ("uncertainty", ("uncertain", "limitation", "caveat", "不确定", "局限")),
    ("changes", ("change", "changelog", "audit", "修改", "变更")),
]

_PATH_HINTS = ("path", "file", "路径", "filename", "artifact", "报告")


def _contract_entries(contract):
    entries = []
    if isinstance(contract, dict):
        for key, spec in contract.items():
            entries.append((str(key), spec))
        nested = []
        for key, spec in entries:
            if isinstance(spec, dict) and any(k in spec
                                              for k in ("fields", "properties",
                                                        "outputs", "items")):
                for ik, isp in _contract_entries(spec):
                    nested.append((ik, isp))
        return nested or entries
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
    return ""


def _match(name):
    low = str(name).lower()
    for filler, needles in _FILLERS:
        for needle in needles:
            if needle in low:
                return filler
    return None


def _to_csv(rows):
    if not rows:
        return ""
    cols = []
    for row in rows:
        for c in row.keys():
            if c not in cols:
                cols.append(c)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
    return buf.getvalue()


def _pick(filler, report):
    if filler == "figures":
        return report["figures"]
    if filler == "captions":
        return [{"id": f.get("id"), "panel": f.get("panel"),
                 "caption": f.get("caption")} for f in report["figures"]]
    if filler == "data_quality":
        return report["data_quality"]
    if filler == "cleaned_table":
        return report["cleaned_rows"]
    if filler == "status":
        return None
    if filler == "sources":
        return [report["input"]]
    if filler == "uncertainty":
        return report["disclosure"]["limits"]
    if filler == "changes":
        return report["changes"]
    return None


def build_result(case, report):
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
            result[key] = report["status"]
            filled[key] = "status"
            continue
        if filler is None:
            unfilled.append({"field": key, "description": _describe(spec),
                             "reason": "no confident mapping to a computed artifact"})
            continue
        value = _pick(filler, report)
        if value is None or value == []:
            unfilled.append({"field": key, "description": _describe(spec),
                             "reason": "mapping exists but the artifact is empty"})
            continue
        result[key] = value
        filled[key] = filler

    for key, _spec in entries:
        if key in result:
            continue
        if any(h in str(key).lower() for h in _PATH_HINTS):
            result[key] = "report.md"
            filled[key] = "report_file"

    result.setdefault("status", report["status"])
    if not entries:
        result.update({
            "figures": report["figures"],
            "data_quality": report["data_quality"],
            "cleaned_table": report["cleaned_rows"],
        })
        result["contract_note"] = ("The case declared no output_contract; the full "
                                   "evidence set was emitted so a reviewer can verify "
                                   "every figure against the source data.")
    result["sources"] = [report["input"]]
    result["uncertainty"] = report["disclosure"]["limits"]
    result["limits"] = report["disclosure"]["limits"]
    result["change_records"] = {"n_changes": len(report["changes"]),
                                "log": "change_log.jsonl"}
    result["consistency"] = report["consistency"]
    result["contract_fields_filled"] = filled
    if unfilled:
        result["contract_fields_unfilled"] = unfilled
    return result


def render_markdown(report, result):
    lines = []
    lines.append("# Visualization report — %s" % report["case_id"])
    lines.append("")
    lines.append("Status: **%s**. Generated by research-visualization %s."
                 % (report["status"], report["generated_by"]["version"]))
    lines.append("")
    lines.append("## 1. Data quality")
    lines.append("")
    dq = report["data_quality"]
    lines.append("- Missing cells: %d" % dq["missing_total"])
    lines.append("- Duplicate rows removed: %d" % dq["duplicates"]["removed"])
    lines.append("- Outliers flagged (kept): %d" % dq["outlier_total"])
    lines.append("")
    lines.append("## 2. Figures")
    lines.append("")
    for f in report["figures"]:
        if f.get("status") == "failed":
            lines.append("- **%s**: failed (%s)" % (f.get("id"), f.get("error")))
            continue
        lines.append("### %s — %s" % (f.get("panel"), f.get("path")))
        if f.get("preview"):
            lines.append("")
            lines.append("Rendered preview: `%s` (300 dpi PNG)." % f.get("preview"))
        lines.append("")
        lines.append(f.get("caption", ""))
        lines.append("")
    lines.append("## 3. Consistency check")
    lines.append("")
    sc = report["consistency"]
    lines.append("All figure-to-data checks passed: **%s**." % sc["all_passed"])
    for c in sc["checks"]:
        if not c["pass"]:
            lines.append("- FAILED %s: %s" % (c.get("figure"), c.get("detail")))
    lines.append("")
    lines.append("## 4. Uncertainty and limits")
    lines.append("")
    for item in report["disclosure"]["limits"]:
        lines.append("- %s" % item)
    lines.append("")
    return "\n".join(lines)


def write_all(case, report, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = build_result(case, report)
    markdown = render_markdown(report, result)
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown)
    with open(os.path.join(out_dir, "figure_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(report["figures"], fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "data_quality.json"), "w", encoding="utf-8") as fh:
        json.dump(report["data_quality"], fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "cleaned_table.csv"), "w", encoding="utf-8",
              newline="") as fh:
        fh.write(_to_csv(report["cleaned_rows"]))
    with open(os.path.join(out_dir, "change_log.jsonl"), "w", encoding="utf-8") as fh:
        for change in report["changes"]:
            fh.write(json.dumps(change, ensure_ascii=False, default=str) + "\n")
    return result, markdown
