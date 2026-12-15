# label_model.json 结构参考（G04 文字修正·中英双语排版）

中间产物 `/app/work/label_model.json` 由 Agent 在 S3 建模阶段写入，S5 export 据此手术式替换文字层。

## 顶层

| 键 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| case_id | string | 是 | 用例 id |
| target_languages | list[string] | 是 | 只放 case 指定的语言码（如 `["en"]`、`["zh","en"]`） |
| bilingual | bool | 是 | 是否产出单个双语合并图（case 显式要求 bilingual/both/中英/双语 时为 true） |
| source_figure | object | 是 | 源图 `{file, path(绝对), type: svg/image}` |
| labels | list[object] | 是 | 要处理的文字标签 |
| touch_graphics | bool | 是 | 必须 false（红线：只改文字层） |
| font_override | object/null | 否 | 字体覆盖 `{font-family, font-size, …}`，仅来自 case 字体要求 |
| sources | list[string] | 否 | 溯源 |
| uncertainty | list[string] | 否 | 不确定项 |

## label 项

| 键 | 说明 |
| --- | --- |
| id | 标签 id |
| original | 图中精确原文（与 SVG `<text>` 内容一致，export 按原文命中替换） |
| position | `{x, y}` 位置（SVG 取 x/y 属性；栅格取归一化或像素坐标，可加 `fill`） |
| replacements | `{版本 → {text, changed, note}}`，每个输出版本都必须有 |
| source | `{file, quote}`，quote 为图中原文逐字引用 |

## replacements[version]

`version` 是输出版本键：双语模式为 `"bilingual"`，否则为 `target_languages` 里的每个语言码。

| 键 | 说明 |
| --- | --- |
| text | 该版本的替换文字（不改则等于 original；双语用 `\n` 分行中英） |
| changed | bool；true 表示进行了修正/换语言 |
| note | changed=true 时说明修正依据（依据 case 替换文字或中英对照表） |

## 规则

1. 术语无依据不得翻译：`changed=false` + uncertainty 记录。
2. export 只替换 label_map 命中的 `<text>` 文本；未命中文字与全部图形逐字节保留。
3. 掩码比对结果（`text_layer_only` + `graphics_unchanged_evidence`）写入 label_check.json 的 files 项。
4. 双语模式下每个 label 只需 `replacements.bilingual`（中英合并文本）。
