# scientific-figure-text-fix —— 图中文字修正·中英双语排版

识别图中文字（矢量 SVG 直接读 `<text>`，栅格用 OCR/视觉），按 case 指定的 target language 修正或更新文字，用脚本做「只改文字层」的手术式重绘，产出各语言版本的更新图 + 标签核对结果（原文↔译文↔位置）+ result.json。不擅自翻译术语、不改非目标图形、不因中文提问擅改英文图为中文。

## 目录

```text
submission/
  SKILL.md                      # 入口：frontmatter + 硬规则 + 六阶段工作流 + 输出契约
  scripts/text_fix.py           # scan / verify / export / selftest（零模型确定性脚本）
  scripts/contract_utils.py     # 契约工具：load_case / finalize / missing_fields 等
  templates/result.template.json
  reference/schema.md           # label_model.json 结构参考
  demo/                         # 自建 mock 样例（含错别字 SVG）
  README.md
  SELF_EVAL.md
  SUBMISSION.md
  GITHUB_URL.txt
```

## 用法

```bash
python3 -B "$SKILL_DIR/scripts/text_fix.py" scan   --case /input/case.json --input <材料目录> --work /app/work
python3 -B "$SKILL_DIR/scripts/text_fix.py" verify --input /app/work/label_model.json --work /app/work
python3 -B "$SKILL_DIR/scripts/text_fix.py" export --input /app/work/label_model.json --work /app/work --output /app/output
python3 -B "$SKILL_DIR/scripts/text_fix.py" selftest --work /tmp/selftest
```

## 只改文字层实现

- **SVG**：仅替换 `<text>…</text>` 内的文本，其余元素逐字节保留；用「掩码比对」（把每个 `<text>` 整体替换为 `<text/>` 后比较前后）证明非文本元素零改动。
- **栅格**：底图不触碰，仅用 PIL 在原坐标叠加文字层（优先 CJK/通用字体）。
- **双语**：`bilingual=true` 时产出单个双语图，中英文本用 `\n` 分行、`<tspan dy="1.2em">` 换行。

## 运行前提

- Python 3，脚本只用标准库（PIL/matplotlib 仅在栅格叠字/字体查找时按需 import，缺失时诚实降级为 partial）。
- 无网络、无 API Key 依赖；`scan`/`verify`/`export` 均零模型请求。
