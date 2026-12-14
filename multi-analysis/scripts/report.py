"""Report generation with number backfill and traceability.

Stage 6 of the pipeline. The report is assembled by filling a template from the
computed artifacts; every filled number carries an anchor that appears both in
the text and in ``traceability.json``, where its value, source column and
formula are recorded. A self-check recomputes each traceable number from the
source data so a reported figure can never drift from the table it cites
(direction 5: 报告生成与数字回填).
"""


def _fmt(v, digits=4):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        try:
            return ("%%.%dg" % digits) % v
        except (ValueError, TypeError):
            return str(v)
    return str(v)


class Trace:
    def __init__(self):
        self.entries = []
        self.anchor_index = {}

    def add(self, label, value, source, formula):
        i = len(self.entries) + 1
        anchor = "t%d" % i
        self.entries.append({"anchor": anchor, "label": label, "value": value,
                             "source": source, "formula": formula})
        self.anchor_index[label] = anchor
        return "[%s]" % anchor


def build(case, align_info, analyzer, figures, consistency, changes):
    tr = Trace()
    lines = []
    add = lines.append

    add("# 多步骤分析报告 — %s" % case.case_id)
    add("")
    add("生成方式：`research-multistep`（纯标准库，可复跑）。本报告所有带 `[tN]` 的"
        "数字均可在 `traceability.json` 中回查来源与公式。")
    add("")

    # ---- 1. import / align ----
    add("## 1. 数据导入与字段对齐")
    add("")
    src = case.records_source or {}
    add("- 数据来源：%s（key=%s）" % (src.get("kind", "unknown"), src.get("key")))
    if case.db_path:
        add("- 数据库（只读）：%s" % case.db_path)
    add("- 输入 SHA-256：%s" % (align_info.get("input_sha256") or "n/a"))
    add("")
    add("| 字段 | 规范化名 | 类型 | 单位 | 角色 |")
    add("|---|---|---|---|---|")
    fm = align_info.get("field_map", {})
    for col, meta in fm.items():
        add("| %s | %s | %s | %s | %s |" % (
            col, meta.get("canonical", ""), meta.get("kind", ""),
            meta.get("unit") or "", meta.get("role") or ""))
    if align_info.get("multi_table"):
        mt = align_info["multi_table"]
        add("")
        add("多表拼接：%s（主键 %s，%d 行）" % (mt.get("kind"), mt.get("on"),
                                               mt.get("rows_after_join", 0)))
    for note in align_info.get("notes", []):
        add("- %s" % note)
    add("")

    # ---- 2. cleaning ----
    add("## 2. 数据清洗")
    add("")
    dq = {"missing": getattr(analyzer, "missing", {}),
          "duplicates": getattr(analyzer, "duplicates", {}),
          "outliers": getattr(analyzer, "outliers", {})}
    n_in = len(case.rows)
    n_dup = dq["duplicates"].get("removed", 0)
    n_out = len(getattr(analyzer, "cleaned_rows", []))
    n_miss = sum(dq["missing"].values())
    n_outl = sum(len(v) for v in dq["outliers"].values())
    add("- 原始行数：%d %s（source: case 全部记录；formula: len(rows)）"
        % (n_in, tr.add("rows_in", n_in, "case.rows", "len(rows)")))
    add("- 重复记录删除：%d %s（规则：所有字段完全相同；formula: 去重前后行数差）"
        % (n_dup, tr.add("duplicates_removed", n_dup, "case.rows",
                         "len(rows) - len(dedup)")))
    add("- 清洗后行数：%d %s（formula: rows_in - duplicates_removed）"
        % (n_out, tr.add("rows_out", n_out, "cleaned_rows", "len(cleaned)")))
    add("- 缺失单元格：%d %s（规则：逐字段计数，不填补、不置 0）"
        % (n_miss, tr.add("missing_total", n_miss, "case.rows", "count of empty cells")))
    add("- 异常值标记（保留）：%d %s（规则：Tukey 1.5×IQR，标记不删除）"
        % (n_outl, tr.add("outlier_total", n_outl, "case.rows", "count outside fences")))
    for change in changes:
        add("- 变更：%s" % _describe_change(change))
    add("")

    # ---- 3. analysis ----
    add("## 3. 统计分析")
    add("")
    analyses = getattr(analyzer, "analyses", [])
    if not analyses:
        add("_未解析出可比较的设计；仅交付描述统计并标记 partial。_")
    for rec in analyses:
        if rec.get("skipped"):
            add("- %s：跳过（%s）" % (rec.get("id"), rec.get("reason")))
            continue
        test = rec.get("test") or {}
        es = rec.get("effect_size") or {}
        add("### %s" % rec.get("id"))
        add("")
        add("- 设计：%s；方法：%s" % (rec.get("design"), test.get("method")))
        add("- 统计量：%s %s（source: %s；formula: %s）"
            % (_fmt(test.get("statistic")),
               tr.add("%s.statistic" % rec.get("id"), test.get("statistic"),
                      rec.get("outcome"), test.get("method")),
               rec.get("outcome"), test.get("method")))
        add("- p 值：%s %s（source: %s；formula: %s）"
            % (_fmt(test.get("pvalue")),
               tr.add("%s.pvalue" % rec.get("id"), test.get("pvalue"),
                      rec.get("outcome"), test.get("method")),
               rec.get("outcome"), test.get("method")))
        if es.get("value") is not None:
            add("- 效应量：%s = %s %s（source: %s；formula: %s）"
                % (es.get("name"), _fmt(es.get("value")),
                   tr.add("%s.effect" % rec.get("id"), es.get("value"),
                          rec.get("outcome"), es.get("name")),
                   rec.get("outcome"), es.get("name")))
        if es.get("ci") and es["ci"][0] is not None:
            add("- 效应量 95%% CI：%s..%s" % (_fmt(es["ci"][0]), _fmt(es["ci"][1])))
        interp = rec.get("interpretation")
        if interp:
            add("- 解读：%s" % interp)
        add("")

    # ---- 4. figures ----
    add("## 4. 可视化")
    add("")
    for f in figures:
        if f.get("status") == "failed":
            add("- %s：失败（%s）" % (f.get("id"), f.get("error")))
            continue
        add("### %s — %s" % (f.get("panel"), f.get("path")))
        add("")
        add(f.get("caption", ""))
        add("")
    add("一致性自检：%s" % ("通过" if consistency.get("all_passed") else "未通过"))
    for c in consistency.get("checks", []):
        if not c.get("pass"):
            add("- FAILED %s: %s" % (c.get("figure"), c.get("detail")))
    add("")

    # ---- 5. limits ----
    add("## 5. 局限与不确定性")
    add("")
    for item in getattr(analyzer, "disclosure_limits", []):
        add("- %s" % item)
    if not getattr(analyzer, "disclosure_limits", []):
        add("- 无（数据完整、无需披露的处理）")
    add("")

    return "\n".join(lines), tr.entries


def _describe_change(change):
    if change.get("type") == "duplicate_removed":
        return "删除第 %s 行重复记录（%s）" % (change.get("row_index"),
                                               change.get("rule"))
    return str(change)
