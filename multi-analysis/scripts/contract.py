"""Assemble the multi-step deliverable set: result.json and report.

Contract fields are matched semantically; anything that cannot be filled is
listed under ``contract_fields_unfilled`` instead of being invented.
"""

import csv
import io
import json
import os

_FILLERS = [
    ("analyses", ("analys", "statistic", "test", "result", "统计", "检验")),
    ("figures", ("figure", "plot", "chart", "图", "fig")),
    ("captions", ("caption", "legend", "图注")),
    ("data_quality", ("quality", "missing", "outlier", "duplicate", "质量",
                      "缺失", "异常", "重复", "清洗")),
    ("cleaned_table", ("cleaned", "clean", "table", "records", "清洗后", "数据")),
    ("traceability", ("trace", "provenance", "source", "来源", "溯源", "可回算")),
    ("report", ("report", "报告", "summary")),
    ("status", ("status", "outcome", "state")),
    ("uncertainty", ("uncertain", "limitation", "caveat", "不确定", "局限")),
    ("changes", ("change", "changelog", "audit", "修改", "变更")),
]

_PATH_HINTS = ("path", "file", "路径", "filename", "artifact")


def _contract_entries(contract):
    entries = []
    if isinstance(contract, dict):
        for key, spec in contract.items():
            entries.append((str(key), spec))
        for key, spec in entries:
            if isinstance(spec, dict) and any(k in spec
                                              for k in ("fields", "properties",
                                                        "outputs", "items")):
                for ik, isp in _contract_entries(spec):
                    entries.append((ik, isp))
    elif isinstance(contract, list):
        for item in contract:
            if isinstance(item, dict):
                key = (item.get("name") or item.get("key")
                       or item.get("field") or item.get("id"))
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
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore",
                       lineterminator="\n")
    w.writeheader()
    for row in rows:
        w.writerow({c: ("" if row.get(c) is None else row.get(c)) for c in cols})
    return buf.getvalue()


def _pick(filler, rp):
    if filler == "analyses":
        return rp["analyses"]
    if filler == "figures":
        return rp["figures"]
    if filler == "captions":
        return [{"id": f.get("id"), "panel": f.get("panel"),
                 "caption": f.get("caption")} for f in rp["figures"]]
    if filler == "data_quality":
        return rp["data_quality"]
    if filler == "cleaned_table":
        return rp["cleaned_rows"]
    if filler == "traceability":
        return rp["traceability"]
    if filler == "report":
        return rp["report_text"]
    if filler == "status":
        return None
    if filler == "uncertainty":
        return rp["disclosure"]["limits"]
    if filler == "changes":
        return rp["changes"]
    return None


def build_result(case, rp):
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
            result[key] = rp["status"]
            filled[key] = "status"
            continue
        if filler is None:
            unfilled.append({"field": key, "description": _describe(spec),
                             "reason": "no confident mapping to a computed artifact"})
            continue
        value = _pick(filler, rp)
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

    result.setdefault("status", rp["status"])
    result.setdefault("analyses", rp["analyses"])
    result.setdefault("figures", rp["figures"])
    result.setdefault("traceability", rp["traceability"])
    result.setdefault("data_quality", rp["data_quality"])
    result.setdefault("cleaned_table", rp["cleaned_rows"])
    result["sources"] = [rp["input"]]
    result["uncertainty"] = rp["disclosure"]["limits"]
    result["limits"] = rp["disclosure"]["limits"]
    result["change_records"] = {"n_changes": len(rp["changes"]),
                                "log": "change_log.jsonl"}
    result["consistency"] = rp["consistency"]
    result["report_self_check"] = rp.get("report_self_check")
    result["align"] = rp.get("align")
    result["provenance"] = rp["provenance_summary"]
    if not entries:
        result["contract_note"] = ("The case declared no output_contract; the full "
                                   "evidence set was emitted so a reviewer can verify "
                                   "every number and figure against the source data.")
    result["contract_fields_filled"] = filled
    if unfilled:
        result["contract_fields_unfilled"] = unfilled
    return result


def write_all(case, rp, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    result = build_result(case, rp)
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8") as fh:
        fh.write(rp["report_text"])
    with open(os.path.join(out_dir, "traceability.json"), "w", encoding="utf-8") as fh:
        json.dump(rp["traceability"], fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "figure_manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(rp["figures"], fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "data_quality.json"), "w", encoding="utf-8") as fh:
        json.dump(rp["data_quality"], fh, ensure_ascii=False, indent=2, default=str)
    with open(os.path.join(out_dir, "cleaned_table.csv"), "w", encoding="utf-8",
              newline="") as fh:
        fh.write(_to_csv(rp["cleaned_rows"]))
    with open(os.path.join(out_dir, "change_log.jsonl"), "w", encoding="utf-8") as fh:
        for change in rp["changes"]:
            fh.write(json.dumps(change, ensure_ascii=False, default=str) + "\n")
    with open(os.path.join(out_dir, "provenance.jsonl"), "w", encoding="utf-8") as fh:
        for step in rp["provenance"]:
            fh.write(json.dumps(step, ensure_ascii=False, default=str) + "\n")
    return result
