# research-multistep — 示例（example）

示例输入 `case-mini.json` 与示例输出 `example-output/` 仅供说明接口与完整六段调用流程，**不是正式案例结果**，不冒充平台三个固定案例的答案。运行：

```bash
python scripts/run_pipeline.py --case examples/case-mini.json --out examples/example-output --work /tmp/multi-work
```

`case-mini.json` 故意含 1 行重复记录（演示去重留痕）、1 个缺失单元格（演示 listwise 处理与图源配对）与 2 个异常值（演示箱线离群点标注）。运行后 `result.json` 中 `self_check_passed: true`（`report_self_check.all_passed` 与 `consistency.all_passed`），报告每个 `[tN]` 数字可在 `traceability.json` 回查来源列与公式，六段各在 `provenance.jsonl` 留痕。

Pure-stdlib multi-step scientific analysis skill. No third-party runtime dependencies.

## Layout

- `SKILL.md` — the skill contract (name/description frontmatter, usage, I/O).
- `scripts/` — `run_pipeline.py` (six-stage entry), `analyzer.py` (statistics),
  `align.py`, `provenance.py`, `report.py`, `contract.py`, `charts.py`,
  `consistency.py`, `statistics.py`, `engine.py`, `svg.py`, `palette.py`,
  `sigtest.py`, `vizstats.py`, `tableio.py`.
- `references/` — pipeline rules, output contract, failure modes.
- `examples/` — a mini case and its generated output (labelled as example).
- `tests/run_checks.py` — the self-check suite (scipy cross-validation + pipeline).
