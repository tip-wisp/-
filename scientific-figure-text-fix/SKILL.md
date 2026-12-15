---
name: scientific-figure-text-fix
description: '科研绘图·图中文字修正与中英双语排版。当任务要求修正科研图中的文字标签（错别字、科学符号、单位写法）、把短标签换成长标签、或按指定语言版本（中文、英文、中英双语）重新排版时使用。矢量 SVG 直接读取 <text> 文本，栅格图用 OCR 或视觉定位，按 case 指定的 target language 与中英对照表修正文字，用脚本做“只改文字层”的手术式重绘，产出更新图、标签核对结果（原文↔译文↔位置）与 result.json。不擅自翻译术语、不改非目标图形、不因中文提问擅改英文图为中文。Use when fixing, correcting, or localizing text labels inside scientific figures, or producing Chinese/English/bilingual label versions, without touching the non-target graphics.'
version: 1.0.0
tags:
  - bohrium
  - figures
  - svg
  - text-fix
  - bilingual
---

# scientific-figure-text-fix —— 图中文字修正·中英双语排版

对科研图中的**文字层**做最小、可复核的修正与排版：只改题面指定要改的标签文字，**图形结构、颜色、指示关系与非目标文字逐字节保持原样**。核心是「只改文字层」的手术式重绘，而不是整图重画或让生图模型自由发挥。

## 工作目录约定

- `$SKILL_DIR` 指向本 skill 根目录；确定性脚本在 `$SKILL_DIR/scripts/text_fix.py`。
- 输入：`/input/case.json` + `/input/task.md`；源图在 case.json 指明的材料目录或 `/input` 下。
- 工作目录 `/app/work`；结果目录 `/app/output`（写 `result.json` + 更新图 + `label_check.json`）。
- 脚本统一用 `python3 -B "$SKILL_DIR/scripts/text_fix.py"` 调用，禁止裸写 `text_fix.py`。

## 硬规则（违反任何一条都判失败）

1. **只改文字层**：SVG 输入时仅替换 `<text>…</text>` 内的文本，其余元素（rect/path/circle/g 等）逐字节保留；export 用「掩码比对」证明非文本元素零改动，证据写入 `label_check.json`。栅格输入时底图不触碰，仅在原坐标叠加文字层。
2. **目标语言只按 case 指定**：`target_languages` 必须来自 case（`input.target_language` / `task.target_language` 等），不得因中文提问擅自把英文图改成中文，也不得擅自新增或遗漏语言版本。
3. **不擅自翻译术语**：译文只使用 case 提供的替换文字或明确的中英对照表；无依据的术语一律 `changed=false` 保持原文，并在 `uncertainty` 记录。错别字/符号/单位修正需在 `note` 说明依据。
4. **不改非目标图形与文字**：只处理 case 指定要改的标签；未列出的文字与所有图形零改动。
5. **可编辑矢量源**：更新图由脚本 `text_fix.py` 真实生成；禁止手写静态 SVG 冒充。
6. **逐字溯源**：每条标签 `source: {file, quote}`，`quote` 是图中精确原文。
7. **result.json 覆盖 output_contract 全部字段**：`contract_utils.finalize` 用 setdefault 补全；源图读不到也写结构完整 `status=partial`。
8. **诚实**：`status` 仅 `ok` / `partial`；`sources` / `uncertainty` 真实；OCR 不确定时记录不确定项，不臆造替换。
9. **预算**：S0 scan 与 S4/S5 verify/export 零模型请求，优先跑、尽早落盘。

## 适用场景

科研图中文字需要修正（错别字/科学符号/单位写法）或需要换语言（中文/英文/中英双语标签版本），且要求：更新后的可编辑图 + 标签核对结果（原文↔译文↔位置），且不动图形。

## 输入契约（脚本 CLI）

```bash
python3 -B "$SKILL_DIR/scripts/text_fix.py" scan   --case /input/case.json --input <材料目录> --work /app/work
python3 -B "$SKILL_DIR/scripts/text_fix.py" verify --input /app/work/label_model.json --work /app/work
python3 -B "$SKILL_DIR/scripts/text_fix.py" export --input /app/work/label_model.json --work /app/work --output /app/output
python3 -B "$SKILL_DIR/scripts/text_fix.py" selftest --work /tmp/selftest
```

- `scan` 零模型：抽 SVG `<text>`（含坐标/字体属性）与图片清单、目标语言提示、字体要求提示，写 `extracted.json` + `contract.json`。
- `verify` 零模型：校验契约覆盖 + 原文/译文 + 目标语言一致性 + 只改文字层红线 + 字体要求。
- `export` 零模型：产更新图 + `label_check.json` + `result.json`。

## 工作流（六阶段）

- **S0 scan（零模型）**：跑 `scan`，读 `extracted.json` 得到矢量文本（含坐标/字体）、图片清单、`hint_target_languages` / `hint_bilingual` / `hint_font`、`output_contract_fields`。
- **S1 读图取字**：矢量 SVG 直接读 scan 的 `svg_texts`；栅格图用 OCR 工具或视觉定位，记录每处文字的原文与坐标（归一化或像素）。
- **S2 确定目标语言与字体**：从 case 读 target language（`extracted.json` 的 hint 或 `task.md` 明文），构造 `target_languages` 列表与 `bilingual` 标记；读字体要求（若 case 指定 `font_family`/`font_size` 等，写入 `font_override`）。
- **S3 建模**：写 `/app/work/label_model.json`（schema 见下）。每条标签：`original`（精确原文）+ `position` + 每个输出版本的 `replacements[version] = {text, changed, note}`。
- **S4 契约对齐**：读 `contract.json` 的 fields，把每个字段实际结果作为 label_model.json 顶层同名字段写入；然后 `verify`，FAIL 则修 model 重跑。
- **S5 verify + export（零模型）**：verify 通过后 export 产更新图 + `label_check.json` + `result.json`。

## label_model.json 结构

```json
{
  "case_id": "…",
  "target_languages": ["zh", "en"],
  "bilingual": false,
  "source_figure": {"file": "materials/fig1.svg", "path": "<绝对路径>", "type": "svg"},
  "labels": [
    {
      "id": "t1",
      "original": "EGFR 受休",
      "position": {"x": "100", "y": "250"},
      "replacements": {
        "en": {"text": "EGFR receptor", "changed": true, "note": "修正错别字 受休→受体"},
        "zh": {"text": "EGFR 受体", "changed": true, "note": "修正错别字 受休→受体"}
      },
      "source": {"file": "materials/fig1.svg", "quote": "EGFR 受休"}
    }
  ],
  "touch_graphics": false,
  "font_override": null,
  "sources": ["materials/fig1.svg"],
  "uncertainty": []
}
```

- `target_languages`：只放 case 指定的语言码；`bilingual=true` 时产出单个双语图（`replacements` 的键为 `bilingual`，文本用 `\n` 分行中英）。
- `replacements[version]` 必须覆盖每个输出版本（`bilingual` 模式是 `bilingual`，否则是 `target_languages` 的每个语言）。
- `changed=false` 表示无需改动（如专有名词）；`changed=true` 必须有 `note`。
- `source_figure.type`：svg 或 image；`path` 必须能被脚本读到（scan 的 extracted.json 已给出绝对 path）。
- `touch_graphics`：必须 false（红线）。

## 输出契约

- `/app/output/result.json`：`case_id` / `status` / `sources` / `uncertainty` + output_contract 全部字段。
- 更新图：`<源名>_<版本>.svg`（SVG 输入）或 `<源名>_<版本>.png`（栅格输入）；双语模式的版本名是 `bilingual`。
- `label_check.json`：`{target_languages, bilingual, labels:[{id, original, position, replacements, source}], files:[{language, file, text_layer_only, graphics_unchanged_evidence}]}`。
- 语义兜底字段名：`updated_figures` / `updated_figure_files`、`label_check` / `label_check_result` / `labels_check`、`target_languages`、`summary`。契约字段名不同时在 S4 显式补同名字段。

## 字体要求（排版可读性）

- case 若指定字体（`font_family` / `font_size` 等），S2 把规范写入 `font_override`；export 对命中标签的 `<text>` 开标签合并字体属性，其余图形不受影响。
- case 未指定字体时，SVG 保留原 `<text>` 的字体属性（不改字号/字族，避免排版失衡）。
- 双语/长标签若换行，用 `<tspan dy="1.2em">` 分行，避免文字拥挤或遮挡图形。
- 栅格图叠字时优先找 CJK/通用字体（Noto Sans CJK、SimHei 等），保证中文可渲染。

## 预算与降级

- 模型请求只用于 S1–S4；每图取字一次、建模一次。
- 源图读不到：export 写结构完整 `status=partial`，`uncertainty` 记「源图不可读：…」。
- OCR 不确定：该标签 `changed=false` 或 uncertainty 记录，不臆造替换。
- 栅格图无 PIL 时：`partial` + uncertainty 记「栅格叠字依赖 Pillow」，不伪造成功。

## 质量自检（提交前）

- `selftest` 全 PASS。
- SVG 更新前后「掩码比对」相等（非文本元素零改动），label_check 里 `text_layer_only=true`。
- 每条 label 每个输出版本都有 replacements；`changed=true` 必有 `note`。
- 未在 labels 里的文字保持原样（export 只替换 label_map 命中的原文）。

## 失败模式

- verify FAIL：契约缺、缺某版本译文、touch_graphics=true、原文空 → 修 model 重跑。
- 掩码比对不等：替换误伤了非文本元素 → 检查 original 是否混入 HTML 标签或误配。
- 源图为栅格且坐标缺失：改前先 OCR 定位每处文字坐标。
- 双语文字拥挤：用 `\n` 分行 + `<tspan>`，或缩小字号（仅当 case 允许）。
