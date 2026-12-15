# research-visualization — 示例（example）

示例输入 `case-mini.json` 与示例输出 `example-output/` 仅供说明接口与完整调用流程，**不是正式案例结果**，不冒充平台三个固定案例的答案。运行：

```bash
python scripts/plot_case.py --case examples/case-mini.json --out examples/example-output
```

`case-mini.json` 故意含 1 行重复记录（用于演示去重留痕）与若干异常值（用于演示箱线图离群点标注）。运行后 `result.json` 中 `self_check_passed: true`（`consistency.all_passed`），表示每张图背后的数值已从源数据独立重算并逐项比对通过。

示例输出保持纯文本（仅 SVG），以便打包时满足「提交包只收文本」的约束；在实际案例运行时（不加 `--no-preview`），每张 SVG 旁边会额外生成同数据的 300 dpi PNG 预览 `figures/*.png`，供复核者直接查看。若要本地复现文本版示例输出：

```bash
python scripts/plot_case.py --case examples/case-mini.json \
  --out examples/example-output --no-preview
```

Core SVG rendering is pure standard library; the optional 300 dpi PNG preview pass uses matplotlib and is skipped gracefully when matplotlib is absent.

## Layout

- `SKILL.md` — the skill contract (name/description frontmatter, usage, I/O).
- `scripts/` — `plot_case.py` (entry), `svg.py` (renderer), `charts.py`
  (selection), `palette.py`, `vizstats.py`, `sigtest.py`, `consistency.py`,
  `contract.py`, `tableio.py` (case discovery), `engine.py` (distributions).
- `references/` — chart rules, output contract, failure modes.
- `examples/` — a mini case and its generated output (labelled as example).
- `tests/run_checks.py` — the self-check suite (scipy cross-validation + rules).
