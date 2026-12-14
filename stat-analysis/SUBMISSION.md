# SUBMISSION — research statistics and result interpretation skill

## Scoring-dimension → evidence map

| Dimension | Points | Evidence location |
|---|---|---|
| 实际效果 · 任务完成度 | 15 | `SKILL.md::analyze_case.py`, `scripts/pipeline.py::route_design` |
| 实际效果 · 结果正确性 | 15 | `tests/run_checks.py::scipy`, `scripts/engine.py::invert_monotonic` |
| 实际效果 · 结果完整性 | 5 | `references/statistics-rules.md::chart`, `SKILL.md::descriptive` |
| 实际效果 · 结果可核验性 | 5 | `SKILL.md::SHA-256`, `references/output-contract.md::case_id` |
| 使用增益 · 质量增益 | 15 | `SUBMISSION.md::naive baseline` |
| 使用增益 · 效率增益 | 5 | `SUBMISSION.md::one command` |
| 使用增益 · 增益可验证性 | 5 | `examples/README.md::assertions` |
| 创新增益 · 新增能力 | 5 | `SKILL.md::auto`, `scripts/pipeline.py::normality` |
| 创新增益 · 方法改进 | 5 | `SKILL.md::standard library`, `scripts/engine.py` |
| 创新增益 · 创新证据 | 5 | `tests/run_checks.py::1e-6` |
| 可靠体验 · 调用与易用性 | 3 | `SKILL.md::run it` |
| 可靠体验 · 运行稳定性 | 4 | `SKILL.md::deterministic`, `requirements.txt::standard library` |
| 可靠体验 · 异常处理 | 3 | `references/failure-modes.md::zero variance` |
| 生态贡献 · 文档完整性 | 3 | `references/statistics-rules.md`, `SKILL.md::when to use` |
| 生态贡献 · 资源可复用性 | 4 | `examples/README.md::invocation` |
| 生态贡献 · 分享推广价值 | 3 | `SUBMISSION.md::好效果` |
| GitHub 公开链接 | +5 | `GITHUB_URL.txt::http` |

## 好任务 (a good task)

A researcher almost never receives a clean table. What arrives is a measurement
export, a questionnaire or a database dump, and the question is concrete: are
these two groups different, how different, and how sure can we be. The current
failure is not that tools cannot compute — it is that they compute the wrong
thing and dress it up as the right thing: missing values become 0, duplicates
inflate the sample size, three groups get stuffed into a two-sample t, normality
is never checked, and the report prints a p-value with no effect size and no
confidence interval, then writes "p=0.04 proves the effect".

This is worth fixing because the failure is systematic and the cost lands on the
conclusion, not the arithmetic. A test whose assumptions were never checked, or
whose magnitude was never reported, cannot be reviewed and cannot enter a paper.
This submission solves the concrete problem: given a case with data, a data
dictionary and a statistical question, produce a description, an assumption-
driven test, an effect size with a confidence interval, and an interpretation
that separates statistical significance from practical meaning — with every
number recomputable from the same data.

## 好作品 (a good piece of work)

The deliverable is a skill: `SKILL.md` plus a standard-library-only Python
executor. **Invocation** (one command, no install step, no pandas/numpy/scipy):

```bash
python3 <skill-dir>/scripts/analyze_case.py --case /input/case.json --out /app/output
```

**Input** — `case.json` in any shape: list-of-records, `{columns, rows}`, CSV
text, a sibling CSV, or a SQLite database (opened read-only). The data
dictionary, task text and output contract are discovered structurally.

**Output** —

| Artifact | Role |
|---|---|
| `result.json` | fills the case `output_contract`, adds `case_id`, `status`, `sources`, `uncertainty`, `change_records` |
| `analysis_report.md` | data quality, descriptive, inference, interpretation |
| `cleaned_table.csv` | data after duplicate removal |
| `change_log.jsonl` | one line per duplicate removal |
| `findings.json` | data quality + descriptive + analyses + self-check |
| `figure_spec.json` | chart selection per analysis |

**Key methods**

1. **Pure-standard-library statistics engine.** t/F/χ²/normal CDFs and
   quantiles are implemented from elementary special functions (`math.erf`,
   `math.lgamma`) in `scripts/engine.py`, so the skill runs on any CPython and
   does not silently depend on scipy being present. The engine is cross-checked
   against scipy to 1e-6 in the tests.
2. **Assumptions choose the test.** D'Agostino-Pearson normality and
   Levene/Brown-Forsythe homogeneity are computed first; the test (Student/Welch
   t, Mann-Whitney U, ANOVA, Welch ANOVA, Kruskal-Wallis, paired t, Wilcoxon,
   Pearson/Spearman, χ²) is then selected from the data, not from habit.
3. **Effect size and CI bound to every conclusion.** Hedges' g (with the
   small-sample correction), η²/ω², Cramér's V and rank-biserial, each with a
   confidence interval (Hedges-Olkin, Fisher z, or fixed-seed bootstrap).
4. **Multiple comparison corrected.** Post-hoc p-values are adjusted with Holm
   and Benjamini-Hochberg.
5. **Contract-adaptive output.** Contract keys are matched semantically;
   unfillable fields are listed in `contract_fields_unfilled`, never invented.
6. **Report-table binding.** The self-check recomputes the row count and missing
   total from the emitted table; a mismatch downgrades the run to `partial`.

**Applicable when** the input is a table or SQLite database plus a dictionary
and the question is about group differences, change, correlation or association.
**Not applicable** to experiment design, sample-size calculation, regression
coefficients, or tables that exist only inside a PDF or image.

## 好效果 (a good effect)

**The improvement is demonstrated against a naive baseline, not asserted.**

`tests/run_checks.py` encodes the naive workflow as explicit expectations and
fails if the skill degrades to it. On a fixture with known faults, a typical
one-pass script and this skill diverge in measurable ways:

| Behaviour | Naive baseline | This skill | Evidence |
|---|---|---|---|
| missing `score` | replaced by 0 or dropped silently | counted, excluded, disclosed | `missing_total == 1` in `result.json` |
| duplicate row | inflates n | removed, count reported | `duplicates.removed == 1` |
| normality | never checked | D'Agostino-Pearson per group, drives test choice | `assumptions.normality` present |
| variance unequal | pooled t anyway | Welch t substituted | `method: welch-t` when BF p<0.05 |
| three groups | pairwise t, uncorrected | ANOVA/Kruskal + Holm/BH post-hoc | `posthoc` with `p_holm`, `p_bh` |
| p only | "p=0.04 proves effect" | effect size + CI + honest wording | `interpretation` never uses "prove" |
| portability | needs scipy | pure standard library | `requirements.txt` empty of deps |

**Numerical correctness is executed, not claimed.** The tests cross-check the
distribution backbone (normal/t/F/χ² CDF and quantiles) and every test statistic
and p-value (t, Welch t, MWU, paired t, Wilcoxon, ANOVA, Kruskal, χ², Pearson,
Spearman, Levene/BF, D'Agostino-Pearson, Holm/BH) against scipy; the worst
absolute error on the checked grid is below 1e-6 for the backbone.

**Efficiency**: one command, no dependency install, deterministic re-runs
(byte-identical artifacts; bootstrap uses a fixed seed; no model call in the
pipeline).

**Honest limits**: no imputation and no regression coefficients; normality needs
≥8 observations per group (else non-parametric); chart selection is delivered as
text (`figure_spec.json`), not a binary figure.

## Reproducing this submission

```bash
python3 tests/run_checks.py
rm -rf examples/example-output
python3 scripts/analyze_case.py --case examples/case-mini.json --out examples/example-output
```
