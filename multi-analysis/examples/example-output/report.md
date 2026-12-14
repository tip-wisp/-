# 多步骤分析报告 — example-iris-multi

生成方式：`research-multistep`（纯标准库，可复跑）。本报告所有带 `[tN]` 的数字均可在 `traceability.json` 中回查来源与公式。

## 1. 数据导入与字段对齐

- 数据来源：list_of_records（key=records）
- 输入 SHA-256：e4140a545ed3d11adb945a037a3b05042a94039f4c828846bc22ad36f399195e

| 字段 | 规范化名 | 类型 | 单位 | 角色 |
|---|---|---|---|---|
| species | species | categorical |  | factor |
| sepal_length | sepal_length | numeric | cm | number |
| sepal_width | sepal_width | numeric | cm | number |
| petal_length | petal_length | numeric | cm | number |

## 2. 数据清洗

- 原始行数：19 [t1]（source: case 全部记录；formula: len(rows)）
- 重复记录删除：1 [t2]（规则：所有字段完全相同；formula: 去重前后行数差）
- 清洗后行数：18 [t3]（formula: rows_in - duplicates_removed）
- 缺失单元格：1 [t4]（规则：逐字段计数，不填补、不置 0）
- 异常值标记（保留）：2 [t5]（规则：Tukey 1.5×IQR，标记不删除）
- 变更：删除第 18 行重复记录（exact duplicate across all fields）

## 3. 统计分析

### sepal_length~species

- 设计：multi-group；方法：kruskal-wallis
- 统计量：10.19 [t6]（source: sepal_length；formula: kruskal-wallis）
- p 值：0.006142 [t7]（source: sepal_length；formula: kruskal-wallis）
- 解读：kruskal-wallis across 3 groups: statistic 10.1851, p=0.006142. epsilon^2 (rank-based) = 0.6366 (95% CI 0.6312..0.8099). At least one group differs (omnibus significant). Pairwise comparisons are corrected with Holm and Benjamini-Hochberg; report the corrected p-values.

### sepal_width~species

- 设计：multi-group；方法：kruskal-wallis
- 统计量：7.244 [t8]（source: sepal_width；formula: kruskal-wallis）
- p 值：0.02673 [t9]（source: sepal_width；formula: kruskal-wallis）
- 解读：kruskal-wallis across 3 groups: statistic 7.24371, p=0.02673. epsilon^2 (rank-based) = 0.4261 (95% CI 0.1636..0.7489). At least one group differs (omnibus significant). Pairwise comparisons are corrected with Holm and Benjamini-Hochberg; report the corrected p-values.

### petal_length~species

- 设计：multi-group；方法：kruskal-wallis
- 统计量：15.24 [t10]（source: petal_length；formula: kruskal-wallis）
- p 值：0.0004914 [t11]（source: petal_length；formula: kruskal-wallis）
- 解读：kruskal-wallis across 3 groups: statistic 15.2365, p=0.0004914. epsilon^2 (rank-based) = 0.8963 (95% CI 0.8972..0.9251). At least one group differs (omnibus significant). Pairwise comparisons are corrected with Holm and Benjamini-Hochberg; report the corrected p-values.

### sepal_length~sepal_width

- 设计：correlation；方法：pearson-r
- 统计量：-0.409 [t12]（source: sepal_length；formula: pearson-r）
- p 值：0.1031 [t13]（source: sepal_length；formula: pearson-r）
- 效应量：pearson-r = -0.409 [t14]（source: sepal_length；formula: pearson-r）
- 效应量 95% CI：-0.7435..0.08916
- 解读：pearson-r r = -0.409, p=0.1031 (moderate association). Correlation is not causation and the CI describes the estimate's precision, not the spread of individual observations.

### sepal_length~petal_length

- 设计：correlation；方法：pearson-r
- 统计量：0.5126 [t15]（source: sepal_length；formula: pearson-r）
- p 值：0.03537 [t16]（source: sepal_length；formula: pearson-r）
- 效应量：pearson-r = 0.5126 [t17]（source: sepal_length；formula: pearson-r）
- 效应量 95% CI：0.04242..0.7969
- 解读：pearson-r r = 0.5126, p=0.03537 (large association). Correlation is not causation and the CI describes the estimate's precision, not the spread of individual observations.

### sepal_width~petal_length

- 设计：correlation；方法：pearson-r
- 统计量：-0.3686 [t18]（source: sepal_width；formula: pearson-r）
- p 值：0.1323 [t19]（source: sepal_width；formula: pearson-r）
- 效应量：pearson-r = -0.3686 [t20]（source: sepal_width；formula: pearson-r）
- 效应量 95% CI：-0.7128..0.1187
- 解读：pearson-r r = -0.3686, p=0.1323 (moderate association). Correlation is not causation and the CI describes the estimate's precision, not the spread of individual observations.

## 4. 可视化

### a — figures/fig_a_sepal-length.svg

Box plot of sepal_length by species. Boxes show the median and interquartile range; whiskers extend to 1.5xIQR and points beyond are outliers. setosa n=5; versicolor n=6; virginica n=6. Significance: setosa vs versicolor **; setosa vs virginica *

### b — figures/fig_b_sepal-width.svg

Box plot of sepal_width by species. Boxes show the median and interquartile range; whiskers extend to 1.5xIQR and points beyond are outliers. setosa n=6; versicolor n=6; virginica n=6. Significance: setosa vs versicolor *; setosa vs virginica *

### c — figures/fig_c_petal-length.svg

Box plot of petal_length by species. Boxes show the median and interquartile range; whiskers extend to 1.5xIQR and points beyond are outliers. setosa n=6; versicolor n=6; virginica n=6. Significance: setosa vs versicolor ***; setosa vs virginica ***

### d — figures/fig_d_scatter.svg

Scatter plot of sepal_width against sepal_length (n=18 complete pairs). Points are encoded by position; series are distinguished by colour and shape. This shows the relationship, not a smoothed summary.

### e — figures/fig_e_heatmap.svg

Pearson correlation matrix of 3 numeric fields (sepal_length, sepal_width, petal_length). Cells show the pairwise Pearson r on a blue-white-red diverging scale from -1 to +1; values are rounded to two decimals.

### f — figures/fig_f_hist.svg

Histogram of sepal_length (n=18). Bar height is the count in each bin; the bin width is chosen by the square-root rule. The y-axis starts at zero so areas are not distorted.

一致性自检：通过

## 5. 局限与不确定性

- 1 duplicate records (identical across all fields) were removed so the sample size is not inflated.
- Missing values were counted per field and excluded analysis-wise (listwise per test), never replaced by 0 or imputed.
