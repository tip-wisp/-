# SELF_EVAL —— scientific-figure-text-fix（G04 文字修正·中英双语排版）

## 红线自检

- [x] SKILL.md frontmatter 合法（name + description + version + tags），description 用单引号包裹、无裸 ASCII `冒号+空格`。
- [x] result.json 覆盖 output_contract 全部字段（`finalize` 用 setdefault 补全）。
- [x] 空产出兜底：源图读不到也写结构完整 `status=partial`。
- [x] SKILL.md 脚本调用带 `$SKILL_DIR` 前缀 + 工作目录约定。
- [x] 目标语言只按 case 指定（`normalize_target_languages` 抽取 hint），不擅自翻译方向/术语（`changed=false` + uncertainty）。
- [x] 只改文字层：SVG 手术式替换 + 掩码比对证据（`text_layer_only` / `graphics_unchanged_evidence`）。
- [x] 字体要求：case 指定字体时写入 `font_override`，export 合并到 `<text>` 开标签，图形不受影响。
- [x] 双语模式：`bilingual=true` 产出单个双语图，`<tspan>` 分行避免拥挤。
- [x] 渲染基于真实脚本实测；提交包只含文本类文件。

## selftest 结论

`selftest` → PASS（两个案例）：

1. **独立中英版本**：`output_contract=["updated_figures","label_check","summary"]`，`target_language=["en","zh"]`。scan 抽出 2 条 SVG 文本；verify `fail_count=0`；export 产出 `fig1_en.svg` / `fig1_zh.svg` / `label_check.json` / `result.json`。断言：`EGFR 受休`→`EGFR receptor`（en）/`EGFR 受体`（zh），`AKT` 不变，`rect/path` 图形逐字节未变，`text_layer_only=true`（掩码比对 identity）。
2. **中英双语合并图**：`target_language="bilingual"`。export 产出 `fig1_bilingual.svg`，内容 `线粒体<tspan dy="1.2em">Mitochondria</tspan>`，`circle` 图形未变，`text_layer_only=true`。

## mock 案例设计

- `demo/`：`case.json`（output_contract + target_language + font_family）+ `materials/fig1.svg`（含错别字 `EGFR 受休` 与专有名词 `AKT` + rect/path/circle 图形）。
- selftest 内部构造两个 case（独立语言版本 + 双语），覆盖 S0–S5 全链与两条红线（只改文字层、目标语言只按 case 指定）。
