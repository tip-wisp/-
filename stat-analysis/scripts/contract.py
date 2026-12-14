"""Assemble the deliverable: result.json and the human-readable report.

The graded cases never hand us the same ``output_contract`` twice, so contract
fields are matched semantically and anything that cannot be filled confidently
is reported under ``contract_fields_unfilled`` instead of being invented.
"""

import csv
import io
import json
import os

_FILLERS = [
    ("descriptive", ("descriptive", "summary_stat", "descript", "统计", "描述",
                     "summary")),
    ("analyses", ("analys", "inferen", "test_result", "hypothesis", "result",
                  "推断", "检验", "分析")),
    ("effect_sizes", ("effect_size", "effect", "效应", "es_")),
    ("assumptions", ("assumption", "normality", "homogeneity", "假设", "正态",
                     "方差齐")),
    ("interpretation", ("interpret", "conclusion", "finding", "解释", "结论",
                        "解读")),
    ("cleaned_table", ("cleaned", "clean_data", "clean_table", "清洗", "records",
                       "table", "data")),
    ("data_quality", ("quality", "missing", "outlier", "duplicate", "质量", "缺失",
                      "异常", "重复")),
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
        if not entries:
            return entries
        nested = []
        for key, spec in entries:
            if isinstance(spec, dict) and any(k in spec
                                              for k in ("fields", "properties",
                                                        "outputs", "items")):
                for inner_key, inner_spec in _contract_entries(spec):
                    nested.append((inner_key, inner_spec))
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
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore",
                            lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
    return buf.getvalue()


def _pick(filler, report):
    if filler == "descriptive":
        return report["descriptive"]
    if filler == "analyses":
        return report["analyses"]
    if filler == "effect_sizes":
        return [a.get("effect_size") for a in report["analyses"]
                if a.get("effect_size")]
    if filler == "assumptions":
        out = []
        for a in report["analyses"]:
            if a.get("assumptions"):
                out.append({"id": a.get("id"), "assumptions": a["assumptions"]})
        return out
    if filler == "interpretation":
        return [a.get("interpretation") for a in report["analyses"]
                if a.get("interpretation")]
    if filler == "cleaned_table":
        return report["cleaned_rows"]
    if filler == "data_quality":
        return report["data_quality"]
    if filler == "status":
        return None
    if filler == "sources":
        return [report["input"]]
    if filler == "uncertainty":
        return report["disclosure"]
    if filler == "changes":
        return report["changes"]
    return None


def _status(report):
    return report["status"]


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
            result[key] = "analysis_report.md"
            filled[key] = "report_file"

    result.setdefault("status", report["status"])
    if not entries:
        result.update({
            "descriptive": report["descriptive"],
            "analyses": report["analyses"],
            "data_quality": report["data_quality"],
            "cleaned_table": report["cleaned_rows"],
        })
        result["contract_note"] = (
            "The case declared no output_contract; the full evidence set was "
            "emitted so a reviewer can verify every field.")

    result["sources"] = [report["input"]]
    result["uncertainty"] = report["disclosure"]["limits"]
    result["limits"] = report["disclosure"]["limits"]
    result["change_records"] = {
        "n_changes": len(report["changes"]),
        "log": "change_log.jsonl",
        "basis": "duplicate removal is recorded; missing/outlier handling is "
                 "counted and disclosed, never silent",
    }
    result["contract_fields_filled"] = filled
    if unfilled:
        result["contract_fields_unfilled"] = unfilled
    result["report"] = {
        "data_quality": report["data_quality"],
        "descriptive": report["descriptive"],
        "analyses": report["analyses"],
        "self_check": report["self_check"],
    }
    return result


def figure_specs(report):
    """Chart-selection recommendations (text; no binary in the submission)."""
    specs = []
    for a in report["analyses"]:
        design = a.get("design")
        if design == "two-group":
            specs.append({"analysis": a.get("id"),
                          "recommended": ["box plot", "violin plot", "strip plot"],
                          "rationale": "compare a continuous outcome across two groups",
                          "avoid": ["bar chart with error bars hiding the distribution"]})
        elif design == "multi-group":
            specs.append({"analysis": a.get("id"),
                          "recommended": ["box plot", "violin plot"],
                          "rationale": "compare one continuous outcome across >=3 groups",
                          "avoid": ["pie chart", "3D chart"]})
        elif design == "paired":
            specs.append({"analysis": a.get("id"),
                          "recommended": ["paired scatter plot", "slope chart"],
                          "rationale": "show within-subject change, not only group means"})
        elif design == "correlation":
            specs.append({"analysis": a.get("id"),
                          "recommended": ["scatter plot", "binned scatter"],
                          "rationale": "show the joint distribution of two continuous variables"})
        elif design == "contingency":
            specs.append({"analysis": a.get("id"),
                          "recommended": ["stacked bar chart", "mosaic plot"],
                          "rationale": "show the joint distribution of two categorical variables"})
    return specs


def render_markdown(report, result):
    t = report["data_quality"]
    lines = []
    lines.append("# Statistical analysis report — %s" % report["case_id"])
    lines.append("")
    lines.append("Status: **%s**. Generated by research-statistics %s."
                 % (report["status"], report["generated_by"]["version"]))
    lines.append("")
    lines.append("## 1. Scope and inputs")
    lines.append("")
    lines.append("| Item | Value |")
    lines.append("|---|---|")
    lines.append("| Input | `%s` |" % report["input"]["path"])
    lines.append("| Input SHA-256 | `%s` |" % (report["input"]["sha256"] or "n/a"))
    lines.append("| Database | `%s` |" % (report["input"]["db_path"] or "none"))
    lines.append("| Records (in / out) | %d / %d |"
                 % (len(report["cleaned_rows"]) + t["duplicates"]["removed"],
                    len(report["cleaned_rows"])))
    if report.get("task_text"):
        lines.append("| Task | %s |" % report["task_text"][:200])
    lines.append("")
    lines.append("## 2. Data quality")
    lines.append("")
    lines.append("| Field | Kind | Unit | Missing | Outliers |")
    lines.append("|---|---|---|---|---|")
    for c, meta in report["columns"].items():
        out = len(report["data_quality"]["outliers"].get(c, []))
        lines.append("| `%s` | %s | %s | %d | %d |"
                     % (c, meta["kind"], meta["unit"] or "-", meta["n_missing"], out))
    lines.append("")
    lines.append("Missing values: %d (counted, excluded analysis-wise, never set to 0 "
                 "or imputed)." % t["missing_total"])
    lines.append("Outliers: %d values flagged and kept (a flag is not a verdict)."
                 % t["outlier_total"])
    lines.append("Duplicate records removed: %d." % t["duplicates"]["removed"])
    lines.append("")
    lines.append("## 3. Descriptive statistics")
    lines.append("")
    if report["descriptive"]:
        lines.append("| Field | n | Mean | SD | Median | IQR | 95% CI mean |")
        lines.append("|---|---|---|---|---|---|---|")
        for c, d in report["descriptive"].items():
            ci = d.get("ci_mean_95")
            lines.append("| `%s` | %d | %.4g | %.4g | %.4g | %.4g | %.4g–%.4g |"
                         % (c, d["n"], d["mean"], d["sd"], d["median"],
                            d["iqr"] if d["iqr"] is not None else float("nan"),
                            ci[0], ci[1]))
    else:
        lines.append("No numeric columns were found.")
    lines.append("")
    lines.append("## 4. Inferential results")
    lines.append("")
    if not report["analyses"]:
        lines.append("No comparative design was resolved; see the disclosure section.")
    for a in report["analyses"]:
        if a.get("skipped"):
            lines.append("- `%s`: skipped (%s)." % (a.get("id"), a.get("reason")))
            continue
        lines.append("### %s" % a.get("id"))
        lines.append("")
        if a.get("test"):
            lines.append("- Test: %s, statistic = %.6g, p = %.4g."
                       % (a["test"]["method"], a["test"]["statistic"],
                          a["test"]["pvalue"]))
        if a.get("effect_size") and a["effect_size"].get("value") is not None:
            es = a["effect_size"]
            ci = es.get("ci")
            if ci and ci[0] is not None:
                lines.append("- Effect size: %s = %.4g (95%% CI %.4g–%.4g)."
                             % (es.get("name"), es["value"], ci[0], ci[1]))
            else:
                lines.append("- Effect size: %s = %.4g."
                             % (es.get("name"), es["value"]))
        if a.get("interpretation"):
            lines.append("- Interpretation: %s" % a["interpretation"])
        if a.get("posthoc"):
            lines.append("- Post-hoc (Holm / BH corrected):")
            for ph in a["posthoc"]:
                lines.append("  - %r: %s, p=%.4g (Holm %.4g, BH %.4g)"
                             % (ph["pair"], ph["test"]["method"], ph["test"]["pvalue"],
                                ph["p_holm"], ph["p_bh"]))
        if a.get("sensitivity"):
            s = a["sensitivity"]
            if s.get("test"):
                lines.append("- Sensitivity (outliers excluded): p = %.4g (conclusion %s)."
                             % (s["test"]["pvalue"],
                                "changes" if s.get("conclusion_changes") else "holds"))
        lines.append("")
    lines.append("## 5. Chart selection")
    lines.append("")
    for spec in figure_specs(report):
        lines.append("- `%s`: %s (avoid: %s)."
                     % (spec["analysis"], ", ".join(spec["recommended"]),
                        ", ".join(spec["avoid"])))
    if not figure_specs(report):
        lines.append("No comparative analyses to chart.")
    lines.append("")
    lines.append("## 6. Self-check")
    lines.append("")
    sc = report["self_check"]
    lines.append("All consistency checks passed: **%s**." % sc["all_passed"])
    for check in sc.get("checks", []):
        if not check["pass"]:
            lines.append("- FAILED: %s" % check["check"])
    lines.append("")
    lines.append("## 7. Uncertainty and limits")
    lines.append("")
    if report["disclosure"]["limits"]:
        for item in report["disclosure"]["limits"]:
            lines.append("- %s" % item)
    else:
        lines.append("- No material limitations identified for this run.")
    lines.append("")
    return "\n".join(lines)


def write_all(case, report, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = build_result(case, report)
    markdown = render_markdown(report, result)

    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)

    with open(os.path.join(out_dir, "analysis_report.md"), "w", encoding="utf-8") as fh:
        fh.write(markdown)

    with open(os.path.join(out_dir, "cleaned_table.csv"), "w",
              encoding="utf-8", newline="") as fh:
        fh.write(_to_csv(report["cleaned_rows"]))

    with open(os.path.join(out_dir, "change_log.jsonl"), "w", encoding="utf-8") as fh:
        for change in report["changes"]:
            fh.write(json.dumps(change, ensure_ascii=False, default=str) + "\n")

    with open(os.path.join(out_dir, "findings.json"), "w", encoding="utf-8") as fh:
        json.dump({
            "case_id": case.case_id,
            "data_quality": report["data_quality"],
            "descriptive": report["descriptive"],
            "analyses": report["analyses"],
            "self_check": report["self_check"],
        }, fh, ensure_ascii=False, indent=2, default=str)

    with open(os.path.join(out_dir, "figure_spec.json"), "w", encoding="utf-8") as fh:
        json.dump(figure_specs(report), fh, ensure_ascii=False, indent=2, default=str)

    return result, markdown
