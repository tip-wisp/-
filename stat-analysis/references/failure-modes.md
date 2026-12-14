# Failure modes and handling

The skill never fabricates a result to paper over a problem. Each situation is
recognized, reported and routed to the most honest available answer.

| Situation | Behaviour |
|---|---|
| `case.json` missing | exit 1 with a message; nothing is invented |
| unreadable / corrupt JSON | exit 1 with the decode error |
| no tabular records found | `status: failed`; empty artifacts written, limits explain it |
| no tabular records, but a SQLite file exists | tables read via `file:…?mode=ro`; first data table used and recorded |
| SQLite open fails (locked / missing) | `status: failed` with the exact failure; no partial rows guessed |
| a numeric field is missing values | counted, excluded analysis-wise (listwise), never set to 0 or imputed |
| a group has fewer than 2 observations | that comparison is skipped with a stated reason |
| a group has zero variance | normality/homogeneity return unavailable; a non-parametric test is used if possible |
| sample too small for normality test (n < 8) | normality reported unavailable; non-parametric route chosen |
| normality violated | non-parametric test substituted (MWU / Kruskal-Wallis / Spearman) |
| variance unequal | Welch t / Welch ANOVA substituted |
| multiple groups | ANOVA-family test, never pairwise t; post-hoc corrected with Holm and BH |
| outliers | flagged and kept; a sensitivity run recomputes without them |
| duplicate records | exact duplicates removed and counted |
| field unit unknown | flagged in `columns`; the value is not silently converted |
| design cannot be resolved from data + task | descriptive statistics only, `status: partial`, explicit limit |
| contract field with no mapping | listed in `contract_fields_unfilled`, never invented |
| self-check mismatch | `status: partial`, failing check named |
| bootstrap CI with too few valid resamples | CI reported as `null` with the valid count, not guessed |
