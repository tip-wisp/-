# demo 自建样例

`demo/` 是一个最小可复现样例，用于说明本 Skill 的输入格式与预期产出（脚本 `selftest` 会用同样的结构自动验证）。

- `case.json`：`output_contract = ["updated_figures", "label_check", "summary"]`，`input.target_language = ["en", "zh"]`。
- `materials/fig1.svg`：含两处 `<text>` 标签，其中 `EGFR 受休` 是错别字（应为「受体」），`AKT` 是专有名词、不应改动。

预期：`scan` 抽出 2 条 SVG 文本与目标语言提示；建模后 `export` 产出 `fig1_en.svg`（`EGFR receptor`）、`fig1_zh.svg`（`EGFR 受体`），`AKT` 两版本均保持不变，`rect/path/circle` 图形逐字节零改动，`label_check.json` 输出原文↔译文↔位置。
