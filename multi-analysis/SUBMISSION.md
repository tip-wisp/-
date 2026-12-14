# SUBMISSION — research-multistep

## 好任务：这道题解决什么真实问题

科研人员交给 Agent 的往往不是干净的编程题，而是一批原始表格加一句需求：缺失值和重复记录怎么处理、几个分组有没有差异、结果画成什么图、最后能不能给一份能进组会的说明。这类任务的真实形态是**多步骤编排**——导入、核对字段、清洗、统计、出图、写报告，每一步依赖上一步产物，任何一步口径走偏，后面的数字和图形整体失真。现有 Agent 的典型失败是：任务边界不清（不知道读哪张表、算哪一列）、输入输出不固定（换一份同结构数据就跑不动）、过程不可复核（只剩结论和截图）、关键证据缺失（清洗掉多少行、按什么规则筛的说不清）、失败后无法定位恢复。本作品把这条链做成一个**纯标准库、逐步骤留痕、报告数字可回算**的 Skill。

## 好作品：方案怎么用，关键流程、输入输出与适用条件

**方案**：一个零依赖（仅 Python 标准库）的六段分析 pipeline，复用并串联三套已验证模块——`tableio`（数据发现）、`statistics`+`engine`（假设驱动推断）、`svg`+`charts`（确定性出图），新增三块题目点名的增量能力：`align`（字段对齐与多表拼接）、`provenance`（逐步骤溯源 + 检查点续跑）、`report`（报告数字回填 + 可回算）。

**调用方式**：

```bash
python scripts/run_pipeline.py --case /input/case.json --out /app/output --work /app/work
```

**六段流程**（见 `SKILL.md`）：导入（records/columns+rows/CSV/SQLite 只读）→ 字段对齐（名称规范化、类型/单位/角色解析、数值串强制转换、多表左连接，输出字段映射）→ 清洗（去重留痕、缺失计数、1.5×IQR 异常标记不删除）→ 分析（描述统计 → 正态性+方差齐性先决 → 选检验 → 效应量带 CI → Holm/BH 事后校正 → 敏感性 → 自检）→ 可视化（箱线/散点/直方/相关热图/柱状带误差线/折线，色盲友好）→ 报告（数字回填，`[tN]` 锚点 + `traceability.json` 溯源）。

**输入**：`case.json`（含 `records`/`rows`/CSV/SQLite 与可选 `data_dictionary`、`output_contract`）。

**输出**：`result.json`（analyses/figures/traceability/data_quality/status/limits/consistency/provenance + `contract_fields_unfilled`）、`report.md`（带锚点的回填报告）、`traceability.json`（锚点→来源列+公式）、`figures/*.svg`、`cleaned_table.csv`、`change_log.jsonl`、`provenance.jsonl`。

**适用条件**：表格型科研数据的多步分析，宽/长表、中文列名、日期时间、含缺失列均可运行；跨表主键可对齐时自动拼接。**不适用**：实验设计、统计方法创新、论文写作、图像后期美化、PDF/Office 渲染。

## 好效果：有无对照、效果如何

相对"基础 Agent 给结论 + 截图"的对照是可核验机制，而非文字自述：

- **数字可回算**：报告里每个 `[tN]` 数字在 `traceability.json` 里记录来源列与公式；`report_self_check` 从源数据独立重算 rows_in/duplicates_removed/rows_out/missing_total 并逐项比对，任一不符即降级 `partial`。
- **图源一致**：`consistency.py` 从源数据独立重算每张图数值（箱线分位数、散点坐标、直方计数、相关矩阵对称性）并比对。
- **过程可定位可恢复**：六段各自写入 `provenance.jsonl`（step/status/输入规模/规则），并在 `--work` 下保存检查点，失败可续跑。
- **确定性**：全标准库、无随机、输入 SHA-256 落盘，换机重跑逐字节一致。
- **测试**：`tests/run_checks.py` 62 项断言——统计函数对 scipy 交叉校验（t/Welch/MWU/D'Agostino/ANOVA/Kruskal/Pearson/Hedges g）、端到端自检、字段对齐、回填自检、图源一致、无 matplotlib/scipy 依赖、确定性。
- **示例**：`examples/case-mini.json`（含 1 重复行、1 缺失、2 异常）跑出 6 段、6 个分析、6 张图，`self_check_passed: true`，示例输出标注为示例、非正式案例结果。
