# 提交说明 —— scientific-figure-text-fix（G04 文字修正·中英双语排版）

## 好任务

本 Skill 面向科研图中「文字标签修正」与「中英双语排版」两类任务：修正图中标签的错别字、科学符号遗漏或单位写法不规范；把短标签换成长标签；或按指定语言版本（中文 / 英文 / 中英双语）重新排版。

典型输入是：原图（矢量 SVG 或栅格图）、目标标签及其位置/对应对象说明、准确的替换文字或已确认的中英对照表、以及字体要求。期望产出是：更新后的可编辑图 + 标签核对结果（每条原文↔译文↔位置）+ 满足 output_contract 的 result.json。

明确不处理的情况：不在给定准确文本范围内的术语翻译、超越目标语言版本的额外语言版本、以及对非目标图形与文字的改动。这个任务值得做，是因为科研图投稿/出版中文字错误与多语言版本是高频刚需，且红线清晰（只改文字层、不擅自翻译术语、语言版本只按 case 指定），评测可自动化（文字正确性、图形是否保持原样、标签核对完整性）。

## 好作品

入口 `SKILL.md` 定义硬规则、六阶段工作流与输出契约；`scripts/` 提供确定性脚本层，把可机器校验的部分与需要模型判断的部分分离：

- `scripts/contract_utils.py`：读 `output_contract`、setdefault 补全契约字段、判缺失、写 result.json；`normalize_target_languages` 归一各种 target_language 写法并识别双语模式。
- `scripts/text_fix.py`：`scan`（零模型抽 SVG `<text>` 含坐标/字体、图片清单、目标语言与字体提示）→ `verify`（校验契约覆盖 + 原文/译文 + 目标语言一致性 + 只改文字层红线）→ `export`（手术式替换 + 掩码比对 + 栅格叠字 + 写 label_check/result）→ `selftest`。

核心判断规则：只改文字层（SVG 仅替换 `<text>` 文本、图形逐字节保留，掩码比对证明）；目标语言只按 case 指定；术语无依据不翻译；逐字溯源（`source.quote`）。复用方式：新案例只需跑 `scan` 读入，建模 `label_model.json`，再 `verify`+`export`，脚本零模型请求、无网络依赖。

## 好效果

实际验证（本地 `selftest` 端到端 PASS，两个案例）：

1. **独立中英版本**：错别字 `EGFR 受休`→`EGFR receptor`（en）/`EGFR 受体`（zh），专有名词 `AKT` 两版本保持不变，`rect/path` 图形逐字节零改动，`label_check` 输出原文↔译文↔位置，`text_layer_only=true`（掩码比对 identity）。
2. **中英双语合并图**：`线粒体`→`线粒体\nMitochondria`，`<tspan dy="1.2em">` 分行，`circle` 图形未变，`text_layer_only=true`。

仍可能失败或受限的情况：栅格图的文字定位依赖 OCR/视觉质量，坐标缺失时需先定位、不确定处会 `changed=false` 并在 uncertainty 记录而非臆造；栅格叠字依赖 Pillow，环境缺失时会诚实降级 `status=partial`；case 未提供字体要求时保留原 SVG 字体属性（不做自行改字号，避免排版失衡）。
