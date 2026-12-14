# Statistics rules and decision tables

The skill's entire rule set. Every rule here is either enforced by
`scripts/pipeline.py` or asserted in `tests/run_checks.py`; nothing in this file
is a claim that the code does not execute.

## 1. The nine failure modes this skill is built to prevent

| # | Failure mode | Rule this skill enforces | Where |
|---|---|---|---|
| 1 | Missing values silently treated as 0 | Missing cells are counted and excluded analysis-wise; never replaced by 0, a mean or a model | `pipeline._data_quality`, `SKILL.md` |
| 2 | Rows dropped without reporting how many | Every exclusion is counted and disclosed in `data_quality` and `change_log.jsonl` | `pipeline._deduplicate` |
| 3 | Outliers enter the mean unflagged | Outliers are flagged (Tukey 1.5×IQR and 3.5 MAD) and kept; a sensitivity run recomputes key tests without them | `statistics.outlier_flags`, `pipeline._sensitivity` |
| 4 | Duplicates inflate the sample size | Exact duplicate rows are removed and the count is reported | `pipeline._deduplicate` |
| 5 | Three groups forced into a two-sample t | k>2 groups route to ANOVA (or Welch ANOVA, or Kruskal-Wallis), never pairwise t | `pipeline._multi_group` |
| 6 | Normality and homogeneity never checked | D'Agostino-Pearson normality and Levene/Brown-Forsythe homogeneity are computed first and drive the test choice | `statistics.dagostino_pearson`, `statistics.levene` |
| 7 | Only p reported, no effect size or CI | Every test carries an effect size and, where a formula exists, a confidence interval | `statistics.cohen_d/hedges_g/eta_squared/cramers_v/rank_biserial` |
| 8 | p=0.04 written as "proven" | Interpretation distinguishes statistical significance from practical importance and never uses "prove" | `pipeline._interpret` |
| 9 | Multiple comparisons not corrected | Pairwise post-hoc p-values are adjusted with Holm and Benjamini-Hochberg | `statistics.holm`, `statistics.benjamini_hochberg` |
| 10 | Runs only on the author's machine | Pure standard library; distributions implemented locally and cross-checked against scipy to 1e-6 | `engine`, `tests/run_checks.py` |
| 11 | Units and field types never stated | Every field's kind and declared unit are reported; unit-unknown fields are flagged, not assumed | `tableio.declared_unit`, `pipeline.columns` |

## 2. Test selection: assumptions first

| Design | Normality | Homogeneity | Test chosen |
|---|---|---|---|
| 2 groups | both normal | yes | Student's t (pooled) |
| 2 groups | both normal | no | Welch's t |
| 2 groups | not both normal | — | Mann-Whitney U |
| ≥3 groups | all normal | yes | one-way ANOVA |
| ≥3 groups | all normal | no | Welch ANOVA |
| ≥3 groups | not all normal | — | Kruskal-Wallis |
| paired | normal differences | — | paired t |
| paired | non-normal differences | — | Wilcoxon signed-rank |
| 2 continuous | both normal | — | Pearson r |
| 2 continuous | not both normal | — | Spearman ρ |
| 2 categorical | — | — | χ² + Cramér's V |

Normality uses the D'Agostino-Pearson omnibus K² test (needs n ≥ 8 per group);
below that the test is reported as unavailable and a non-parametric test is
used rather than manufacturing a p-value.

## 3. Effect sizes and their conventions

| Effect size | Design | Small | Medium | Large |
|---|---|---|---|---|
| Cohen's d / Hedges' g | two groups, parametric | 0.2 | 0.5 | 0.8 |
| η² / ω² | ≥3 groups | 0.01 | 0.06 | 0.14 |
| Cramér's V | two categorical | 0.1 | 0.3 | 0.5 |
| rank-biserial | two groups, non-parametric | 0.1 | 0.3 | 0.5 |

Hedges' g is Cohen's d with the small-sample correction J = 1 − 3/(4df−1).
ω² is preferred to η² because η² is upward-biased in small samples. Confidence
intervals: Hedges-Olkin large-sample CI for d/g, Fisher z-transform for
correlations, percentile bootstrap (fixed seed) for ω² and Cramér's V.

## 4. Confidence intervals: what they do and do not mean

- A 95% CI describes the precision of the estimate: the interval that would
  cover the true parameter in ~95% of repeated samples.
- It is **not** the range containing 95% of individual observations.
- A CI crossing the null (0 for d/g/r, 0 for η²) is consistent with "no
  detectable effect" even when the point estimate is large; report both.

## 5. Multiple comparison

- Holm (step-down Bonferroni) controls the family-wise error rate.
- Benjamini-Hochberg controls the false-discovery rate.
- Post-hoc pairwise tests are run only after an omnibus test, and their
  p-values are reported both raw and corrected.

## 6. Chart selection

| Analysis | Recommended | Avoid |
|---|---|---|
| group comparison (continuous) | box plot, violin plot, strip plot | bar chart with error bars hiding the distribution |
| paired | paired scatter, slope chart | side-by-side box plots that hide pairing |
| correlation | scatter plot, binned scatter | bar chart of two numbers |
| contingency | stacked bar, mosaic plot | pie chart |

Chart recommendations are emitted in `figure_spec.json`; the submission itself
is text-only, so no binary figure is bundled.

## 7. Disclosure rules

- Missing, outlier and duplicate counts are always reported.
- A partial result is labelled `partial` with its limits; never rounded up.
- When the design cannot be resolved, the skill reports descriptive statistics
  and says so, rather than guessing a test.
- Units and field kinds are declared where known and flagged where unknown.
