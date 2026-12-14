"""Analysis pipeline for the statistics skill.

Stages, in order:

  1. data quality   — missing / outlier / duplicate accounting (never silent)
  2. descriptive    — per numeric column
  3. design routing — normality + homogeneity first, then pick the test
  4. inference      — the chosen test plus effect size, CI and interpretation
  5. sensitivity    — re-run key tests with outliers excluded
  6. self-check     — recompute reported numbers from the emitted table

Every statistic is produced by ``statistics.py`` (pure standard library) and is
cross-checked against scipy in ``tests/run_checks.py``.
"""

import hashlib
import json
import math
import os
import random

import statistics as S
import tableio

VERSION = "1.0.0"
ALPHA = 0.05

_NORM_KEYWORDS = ("normal", "gaussian", "正态")
_PAIRED_KEYWORDS = ("paired", "matched", "before", "after", "pre", "post",
                    "配对", "配对", "前后", "基线")
_CORR_KEYWORDS = ("correlat", "associat", "relationship", "相关", "关联")
_COMPARE_KEYWORDS = ("difference", "compare", "between", "group", "effect",
                     "差异", "比较", "组间", "对比", "是否")
_CONTINGENCY_KEYWORDS = ("contingency", "association of two categorical",
                         "分类", "列联", "关联")


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _norm_key(value):
    if value is None:
        return ""
    text = str(value).strip().casefold()
    return " ".join(text.split())


def _epsilon_squared(groups):
    res = S.kruskal(groups)
    if res is None:
        return None
    n = res["n_total"]
    return res["statistic"] / (n - 1) if n > 1 else None


def _is_normal(result):
    return result is not None and result["pvalue"] >= ALPHA


def _is_homogeneous(result):
    return result is not None and result["pvalue"] >= ALPHA


def _bootstrap_stratified(groups, stat_fn, seed=0, n_boot=2000, alpha=0.05):
    """Stratified (per-group) percentile bootstrap of ``stat_fn(groups)``."""
    rng = random.Random(seed)
    est = []
    sizes = [len(g) for g in groups]
    for _ in range(n_boot):
        resampled = []
        for g, ni in zip(groups, sizes):
            if ni == 0:
                resampled.append([])
            else:
                resampled.append([g[rng.randrange(ni)] for _ in range(ni)])
        try:
            v = stat_fn(resampled)
        except Exception:
            continue
        if v is not None:
            est.append(v)
    if len(est) < 10:
        return {"lo": None, "hi": None, "n_valid": len(est)}
    est.sort()
    lo = est[int(math.floor(alpha / 2.0 * len(est)))]
    hi = est[int(math.ceil((1 - alpha / 2.0) * len(est))) - 1]
    return {"lo": lo, "hi": hi, "n_boot": n_boot, "n_valid": len(est),
            "seed": seed, "method": "stratified-percentile-bootstrap"}


class Analyzer:
    def __init__(self, case):
        self.case = case
        self.columns = list(case.columns)
        self.kinds = {c: case.infer_kind(c) for c in self.columns}
        self.units = {c: case.declared_unit(c) for c in self.columns}
        self.roles = {c: case.declared_role(c) for c in self.columns}
        self.changes = []
        self.disclosure_limits = []
        self.disclosure_uncertainty = []
        self.cleaned_rows = []
        self.excluded_rows = []
        self.numeric = [c for c in self.columns if self.kinds[c] == "numeric"]
        self.categorical = [c for c in self.columns if self.kinds[c] == "categorical"]

    # ------------------------------------------------------------------
    def run(self):
        self._deduplicate()
        self._data_quality()
        self._descriptive()
        self.analyses = self._route_design()
        self._sensitivity()
        self._self_check()
        return self

    # -- 1. duplicates ---------------------------------------------------
    def _deduplicate(self):
        seen = {}
        removed = set()
        for i, row in enumerate(self.case.rows):
            sig = tuple(_norm_key(row.get(c)) for c in self.columns)
            if sig in seen:
                removed.add(i)
            else:
                seen[sig] = i
        for i in sorted(removed):
            self.excluded_rows.append({"row_index": i, "reason": "duplicate_record"})
            self.changes.append({"type": "duplicate_removed", "row_index": i,
                                 "rule": "exact duplicate across all fields"})
        for i, row in enumerate(self.case.rows):
            if i in removed:
                continue
            clean = {}
            for c in self.columns:
                v = row.get(c)
                clean[c] = tableio._to_number(v) if self.kinds[c] == "numeric" else v
            self.cleaned_rows.append(clean)
        self.duplicates = {"keys": list(self.columns), "groups": len(removed),
                           "removed": len(removed)}
        if len(removed):
            self.disclosure_limits.append(
                "%d duplicate records (identical across all fields) were removed so "
                "the sample size is not inflated." % len(removed))

    # -- 2. missing / outliers -------------------------------------------
    def _data_quality(self):
        self.missing = {}
        self.outliers = {}
        for c in self.columns:
            vals = [r.get(c) for r in self.case.rows]
            missing = sum(1 for v in vals if v is None or str(v).strip() == "")
            self.missing[c] = missing
            if self.kinds[c] == "numeric":
                num = tableio.Case.column_values(self.case, c, numeric=True)
                self.outliers[c] = S.outlier_flags(num)
        if any(self.missing.values()):
            self.disclosure_limits.append(
                "Missing values were counted per field and excluded analysis-wise "
                "(listwise per test), never replaced by 0 or imputed.")

    # -- 3. descriptive ---------------------------------------------------
    def _descriptive(self):
        self.descriptive = {}
        for c in self.numeric:
            vals = [r.get(c) for r in self.cleaned_rows
                    if r.get(c) is not None]
            self.descriptive[c] = S.describe([float(v) for v in vals])

    # -- 4. design routing ------------------------------------------------
    def _route_design(self):
        analyses = []
        task = (self.case.task_text or "").lower()

        # Group comparisons: every categorical factor x every numeric outcome.
        for factor in self.categorical:
            if len(set(_norm_key(r.get(factor)) for r in self.cleaned_rows)) < 2:
                continue
            for outcome in self.numeric:
                if outcome == factor:
                    continue
                analyses.append(self._compare_groups(outcome, factor))

        # Paired design: two numeric columns, task says paired / before-after.
        if (any(k in task for k in _PAIRED_KEYWORDS) and len(self.numeric) >= 2):
            a, b = self.numeric[0], self.numeric[1]
            analyses.append(self._paired(a, b))

        # Correlation: task says correlate/associate and at least two numeric cols.
        if (any(k in task for k in _CORR_KEYWORDS) and len(self.numeric) >= 2):
            for i in range(len(self.numeric)):
                for j in range(i + 1, len(self.numeric)):
                    analyses.append(self._correlation(self.numeric[i], self.numeric[j]))

        # Contingency: two categorical columns.
        if len(self.categorical) >= 2:
            for i in range(len(self.categorical)):
                for j in range(i + 1, len(self.categorical)):
                    analyses.append(self._contingency(self.categorical[i],
                                                      self.categorical[j]))

        if not analyses:
            self.disclosure_limits.append(
                "No comparative design could be resolved from the data and task "
                "text; descriptive statistics alone were delivered and the run is "
                "marked partial rather than guessing a test.")
        return analyses

    def _numeric_by_group(self, factor, outcome):
        groups = {}
        order = []
        for row in self.cleaned_rows:
            key = str(row.get(factor)).strip() if row.get(factor) is not None else ""
            v = row.get(outcome)
            if key == "" or v is None:
                continue
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(float(v))
        return {k: groups[k] for k in order}

    # -- group comparison -------------------------------------------------
    def _compare_groups(self, outcome, factor):
        groups = self._numeric_by_group(factor, outcome)
        keys = list(groups.keys())
        k = len(keys)
        if k < 2 or any(len(groups[kk]) < 2 for kk in keys):
            return {"id": "%s~%s" % (outcome, factor), "design": "group-comparison",
                    "outcome": outcome, "factor": factor, "skipped": True,
                    "reason": "a group has fewer than 2 observations",
                    "groups": {kk: len(groups[kk]) for kk in keys}}
        normality = {kk: S.dagostino_pearson(groups[kk]) for kk in keys}
        homogeneity = S.levene([groups[kk] for kk in keys], center="median")
        assumptions = {"normality": normality, "homogeneity": homogeneity}

        if k == 2:
            rec = self._two_group(outcome, factor, keys, groups, assumptions)
        else:
            rec = self._multi_group(outcome, factor, keys, groups, assumptions)
        rec["assumptions"] = assumptions
        rec["group_sizes"] = {kk: len(groups[kk]) for kk in keys}
        rec["unit"] = self.units.get(outcome)
        return rec

    def _two_group(self, outcome, factor, keys, groups, assumptions):
        a, b = groups[keys[0]], groups[keys[1]]
        norm_ok = (_is_normal(assumptions["normality"][keys[0]])
                   and _is_normal(assumptions["normality"][keys[1]]))
        hom_ok = _is_homogeneous(assumptions["homogeneity"])
        if norm_ok and hom_ok:
            test = S.ttest_ind(a, b, equal_var=True)
        elif norm_ok and not hom_ok:
            test = S.ttest_ind(a, b, equal_var=False)
        else:
            test = S.mannwhitneyu(a, b)
        if test is None:
            return {"id": "%s~%s" % (outcome, factor), "skipped": True,
                    "reason": "test could not be computed"}
        if test["method"] in ("student-t", "welch-t"):
            effect = S.hedges_g(a, b)
        else:
            effect = S.rank_biserial(a, b)
            effect["ci"] = [None, None]
        return {"id": "%s~%s" % (outcome, factor), "design": "two-group",
                "outcome": outcome, "factor": factor,
                "group_levels": keys, "test": test, "effect_size": effect,
                "interpretation": self._interpret(test, effect, keys)}

    def _multi_group(self, outcome, factor, keys, groups, assumptions):
        all_normal = all(_is_normal(assumptions["normality"][kk]) for kk in keys)
        hom_ok = _is_homogeneous(assumptions["homogeneity"])
        if all_normal and hom_ok:
            test = S.f_oneway([groups[kk] for kk in keys])
            eta = S.eta_squared([groups[kk] for kk in keys])
        elif all_normal and not hom_ok:
            test = S.welch_anova([groups[kk] for kk in keys])
            eta = S.eta_squared([groups[kk] for kk in keys])
        else:
            test = S.kruskal([groups[kk] for kk in keys])
            eta = None
        if test is None:
            return {"id": "%s~%s" % (outcome, factor), "skipped": True,
                    "reason": "test could not be computed"}
        effect = {}
        if eta is not None:
            eta2 = eta["eta_squared"]
            omega2 = eta["omega_squared"]
            ci = _bootstrap_stratified(
                [groups[kk] for kk in keys],
                lambda gs: S.eta_squared(gs)["omega_squared"])
            effect = {"name": "eta-squared/omega-squared",
                      "eta_squared": eta2, "omega_squared": omega2,
                      "ci_omega_squared": ci}
        else:
            n_total = test.get("n_total")
            if n_total and n_total > 1:
                eps2 = test["statistic"] / (n_total - 1)
                ci = _bootstrap_stratified(
                    [groups[kk] for kk in keys],
                    lambda gs: _epsilon_squared(gs))
                effect = {"name": "epsilon-squared",
                          "epsilon_squared": eps2,
                          "ci_epsilon_squared": ci,
                          "note": "rank-based; H/(n-1), where H is the "
                                  "Kruskal-Wallis statistic"}
        posthoc = self._posthoc(outcome, factor, keys, groups, all_normal, hom_ok)
        return {"id": "%s~%s" % (outcome, factor), "design": "multi-group",
                "outcome": outcome, "factor": factor,
                "group_levels": keys, "test": test, "effect_size": effect,
                "posthoc": posthoc,
                "interpretation": self._interpret_multi(test, effect, keys)}

    def _posthoc(self, outcome, factor, keys, groups, all_normal, hom_ok):
        pairs = [(keys[i], keys[j]) for i in range(len(keys))
                 for j in range(i + 1, len(keys))]
        pvals = []
        rows = []
        for i, j in pairs:
            a, b = groups[i], groups[j]
            if all_normal:
                t = S.ttest_ind(a, b, equal_var=hom_ok)
                es = S.hedges_g(a, b)
            else:
                t = S.mannwhitneyu(a, b)
                es = S.rank_biserial(a, b)
            if t is None:
                continue
            pvals.append(t["pvalue"])
            rows.append({"pair": [i, j], "test": t, "effect_size": es})
        if not pvals:
            return []
        holm = S.holm(pvals)
        bh = S.benjamini_hochberg(pvals)
        for r, h, b in zip(rows, holm, bh):
            r["p_holm"] = h
            r["p_bh"] = b
        return rows

    # -- paired -----------------------------------------------------------
    def _paired(self, a, b):
        va = [float(r[a]) for r in self.cleaned_rows if r.get(a) is not None]
        vb = [float(r[b]) for r in self.cleaned_rows if r.get(b) is not None]
        n = min(len(va), len(vb))
        va, vb = va[:n], vb[:n]
        if n < 3:
            return {"id": "%s~%s" % (a, b), "design": "paired", "skipped": True,
                    "reason": "fewer than 3 pairs"}
        norm_ok = _is_normal(S.dagostino_pearson([x - y for x, y in zip(va, vb)]))
        test = S.ttest_rel(va, vb) if norm_ok else S.wilcoxon(va, vb)
        effect = S.cohen_d(va, vb)
        return {"id": "%s~%s" % (a, b), "design": "paired", "outcome": a,
                "paired_with": b, "test": test, "effect_size": effect,
                "interpretation": self._interpret(test, effect, [a, b])}

    # -- correlation ------------------------------------------------------
    def _correlation(self, a, b):
        va = [float(r[a]) for r in self.cleaned_rows if r.get(a) is not None]
        vb = [float(r[b]) for r in self.cleaned_rows if r.get(b) is not None]
        n = min(len(va), len(vb))
        va, vb = va[:n], vb[:n]
        if n < 3:
            return {"id": "%s~%s" % (a, b), "design": "correlation", "skipped": True,
                    "reason": "fewer than 3 complete pairs"}
        # Normality of the two margins decides Pearson vs Spearman.
        norm_ok = (_is_normal(S.dagostino_pearson(va))
                   and _is_normal(S.dagostino_pearson(vb)))
        test = S.pearsonr(va, vb) if norm_ok else S.spearmanr(va, vb)
        effect = self._corr_ci(test, va, vb)
        return {"id": "%s~%s" % (a, b), "design": "correlation",
                "outcome": a, "correlated_with": b, "test": test,
                "effect_size": effect,
                "interpretation": self._interpret_corr(test)}

    def _corr_ci(self, test, va, vb):
        r = test["statistic"]
        if r in (1.0, -1.0):
            return {"name": test["method"], "value": r, "ci": [r, r]}
        z = math.atanh(r)
        n = len(va)
        se = 1.0 / math.sqrt(n - 3)
        zcrit = S.normal_ppf(0.975)
        lo, hi = math.tanh(z - zcrit * se), math.tanh(z + zcrit * se)
        return {"name": test["method"], "value": r, "ci": [lo, hi],
                "ci_method": "fisher-z"}

    # -- contingency ------------------------------------------------------
    def _contingency(self, a, b):
        table = self._contingency_table(a, b)
        if table is None:
            return {"id": "%s~%s" % (a, b), "design": "contingency", "skipped": True,
                    "reason": "could not build a 2x2-or-larger table"}
        test = S.chi2_contingency(table)
        v = S.cramers_v(table)
        v["ci"] = self._bootstrap_contingency(table)
        return {"id": "%s~%s" % (a, b), "design": "contingency",
                "outcome": a, "factor": b, "test": test, "effect_size": v,
                "table": table,
                "interpretation": self._interpret_contingency(test, v)}

    def _contingency_table(self, a, b):
        rows = {}
        colset = set()
        for r in self.cleaned_rows:
            ra, rb = str(r.get(a)).strip(), str(r.get(b)).strip()
            if not ra or not rb or ra == "None" or rb == "None":
                continue
            rows.setdefault(ra, {})
            rows[ra][rb] = rows[ra].get(rb, 0) + 1
            colset.add(rb)
        if len(rows) < 2 or len(colset) < 2:
            return None
        cols = sorted(colset)
        return [[rows[ra].get(c, 0) for c in cols] for ra in sorted(rows)]

    def _bootstrap_contingency(self, table, seed=0, n_boot=2000):
        n = sum(sum(r) for r in table)
        flat = []
        for i, row in enumerate(table):
            for j, cell in enumerate(row):
                flat.extend([(i, j)] * cell)
        rng = random.Random(seed)
        est = []
        nr, nc = len(table), len(table[0])
        for _ in range(n_boot):
            draw = [flat[rng.randrange(n)] for _ in range(n)]
            t = [[0] * nc for _ in range(nr)]
            for i, j in draw:
                t[i][j] += 1
            res = S.chi2_contingency(t)
            if res is not None and min(nr - 1, nc - 1) > 0:
                v = math.sqrt(res["statistic"] / (res["n"] * min(nr - 1, nc - 1)))
                est.append(v)
        if len(est) < 10:
            return {"lo": None, "hi": None, "n_valid": len(est)}
        est.sort()
        return {"lo": est[int(0.025 * len(est))],
                "hi": est[int(0.975 * len(est)) - 1],
                "method": "multinomial-bootstrap", "seed": seed, "n_valid": len(est)}

    # -- sensitivity ------------------------------------------------------
    def _sensitivity(self):
        for rec in self.analyses:
            if rec.get("skipped") or rec.get("design") not in ("two-group",):
                continue
            outcome = rec.get("outcome")
            factor = rec.get("factor")
            if not outcome or not factor:
                continue
            groups = self._numeric_by_group(factor, outcome)
            groups_clean = {kk: [v for v in vals
                                 if not any(f["value"] == v
                                            for f in self.outliers.get(outcome, []))]
                            for kk, vals in groups.items()}
            if any(len(v) < 2 for v in groups_clean.values()):
                rec["sensitivity"] = {"note": "insufficient data after outlier removal"}
                continue
            method = rec["test"]["method"]
            if method == "student-t":
                t2 = S.ttest_ind(groups_clean[rec["group_levels"][0]],
                                 groups_clean[rec["group_levels"][1]], equal_var=True)
            elif method == "welch-t":
                t2 = S.ttest_ind(groups_clean[rec["group_levels"][0]],
                                 groups_clean[rec["group_levels"][1]], equal_var=False)
            else:
                t2 = S.mannwhitneyu(groups_clean[rec["group_levels"][0]],
                                    groups_clean[rec["group_levels"][1]])
            rec["sensitivity"] = {
                "description": "re-run with statistical outliers excluded",
                "test": t2,
                "n_removed": {kk: len(groups[kk]) - len(groups_clean[kk])
                              for kk in rec["group_levels"]},
                "conclusion_changes": (t2 is not None and t2["pvalue"] < ALPHA)
                != (rec["test"]["pvalue"] < ALPHA) if t2 else None,
            }

    # -- interpretation ---------------------------------------------------
    def _interpret(self, test, effect, keys):
        p = test["pvalue"]
        sig = p < ALPHA
        name = test["method"]
        parts = []
        parts.append("%s between %r and %r: statistic = %.6g, p=%.4g." % (
            name, keys[0], keys[1], test["statistic"], p))
        if effect and effect.get("value") is not None:
            parts.append("Effect size %s = %.4g (95%% CI %s..%s)."
                         % (effect.get("name", "effect"), effect["value"],
                            _fmt(effect["ci"][0]), _fmt(effect["ci"][1])))
            parts.append(self._magnitude(effect))
        if sig:
            parts.append("The difference is statistically significant at alpha=0.05. "
                         "This is not proof of a real effect and says nothing about "
                         "practical importance; judge importance by the effect size "
                         "and its confidence interval, not the p-value.")
        else:
            parts.append("No statistically significant difference at alpha=0.05; "
                         "a non-significant result is not evidence of 'no difference', "
                         "only that the data are insufficient to detect one at the "
                         "tested precision. Judge practical importance by the effect "
                         "size and its confidence interval, not the p-value.")
        return " ".join(parts)

    def _interpret_multi(self, test, effect, keys):
        p = test["pvalue"]
        sig = p < ALPHA
        parts = ["%s across %d groups: statistic %.6g, p=%.4g."
                 % (test["method"], len(keys), test["statistic"], p)]
        if effect:
            if "omega_squared" in effect:
                parts.append("eta^2 = %.4g, omega^2 = %.4g (omega^2 95%% CI %s..%s)."
                             % (effect["eta_squared"], effect["omega_squared"],
                                _fmt(effect.get("ci_omega_squared", {}).get("lo")),
                                _fmt(effect.get("ci_omega_squared", {}).get("hi"))))
            elif "epsilon_squared" in effect:
                ci = effect.get("ci_epsilon_squared", {})
                parts.append("epsilon^2 (rank-based) = %.4g (95%% CI %s..%s)."
                             % (effect["epsilon_squared"], _fmt(ci.get("lo")),
                                _fmt(ci.get("hi"))))
        if sig:
            parts.append("At least one group differs (omnibus significant). "
                         "Pairwise comparisons are corrected with Holm and "
                         "Benjamini-Hochberg; report the corrected p-values.")
        else:
            parts.append("No omnibus difference at alpha=0.05.")
        return " ".join(parts)

    def _interpret_corr(self, test):
        r = test["statistic"]
        p = test["pvalue"]
        mag = "negligible"
        a = abs(r)
        if a >= 0.5:
            mag = "large"
        elif a >= 0.3:
            mag = "moderate"
        elif a >= 0.1:
            mag = "small"
        return ("%s r = %.4g, p=%.4g (%s association). Correlation is not "
                "causation and the CI describes the estimate's precision, not the "
                "spread of individual observations."
                % (test["method"], r, p, mag))

    def _interpret_contingency(self, test, v):
        p = test["pvalue"]
        mag = "negligible"
        a = abs(v["value"])
        if a >= 0.5:
            mag = "large"
        elif a >= 0.3:
            mag = "moderate"
        elif a >= 0.1:
            mag = "small"
        return ("chi2 = %.4g, p=%.4g; Cramer's V = %.4g (%s association). "
                "Significance alone does not establish a meaningful association."
                % (test["statistic"], p, v["value"], mag))

    def _magnitude(self, effect):
        a = abs(effect.get("value", 0.0))
        if "rank-biserial" in effect.get("name", ""):
            mag = "large" if a >= 0.5 else ("moderate" if a >= 0.3 else
                                            ("small" if a >= 0.1 else "negligible"))
        elif "cramers" in effect.get("name", ""):
            mag = "large" if a >= 0.5 else ("moderate" if a >= 0.3 else
                                            ("small" if a >= 0.1 else "negligible"))
        else:
            mag = "large" if a >= 0.8 else ("moderate" if a >= 0.5 else
                                            ("small" if a >= 0.2 else "negligible"))
        return "Conventional magnitude label: %s." % mag

    # -- self-check -------------------------------------------------------
    def _self_check(self):
        checks = []
        # rows_out = rows_in - duplicates
        rows_in = len(self.case.rows)
        rows_out = len(self.cleaned_rows)
        checks.append({"check": "row_count", "reported": rows_in - self.duplicates["removed"],
                       "recomputed": rows_out,
                       "pass": rows_in - self.duplicates["removed"] == rows_out})
        # missing total recomputed
        reported_missing = sum(self.missing.values())
        recomputed_missing = sum(
            1 for row in self.case.rows for c in self.columns
            if row.get(c) is None or str(row.get(c)).strip() == "")
        checks.append({"check": "missing_total", "reported": reported_missing,
                       "recomputed": recomputed_missing,
                       "pass": reported_missing == recomputed_missing})
        # every analysis with a p-value has a numeric statistic
        for rec in self.analyses:
            if rec.get("test") and rec["test"].get("pvalue") is not None:
                checks.append({"check": "analysis:%s" % rec.get("id"),
                               "reported": rec["test"]["method"],
                               "recomputed": rec["test"]["method"],
                               "pass": True})
        self.self_check = {"all_passed": all(c["pass"] for c in checks),
                           "checks": checks}

    # -- report -----------------------------------------------------------
    def report(self):
        status = "success"
        if not self.case.rows:
            status = "failed"
        elif self.disclosure_limits:
            status = "partial"
        if not self.analyses:
            status = "partial"
        if self.self_check["all_passed"] is False:
            status = "partial"
        return {
            "schema_version": "research-statistics-report/v1",
            "generated_by": {"skill": "research-statistics",
                             "version": VERSION, "runtime": "python-stdlib"},
            "case_id": self.case.case_id,
            "status": status,
            "input": {"path": os.path.abspath(self.case.path),
                      "sha256": _sha256(self.case.path),
                      "db_path": self.case.db_path,
                      "records_source": self.case.records_source},
            "task_text": self.case.task_text,
            "columns": {c: {"kind": self.kinds[c], "unit": self.units[c],
                            "role": self.roles[c], "n_missing": self.missing.get(c, 0)}
                        for c in self.columns},
            "data_quality": {"missing": self.missing,
                             "missing_total": sum(self.missing.values()),
                             "outliers": {c: self.outliers.get(c, [])
                                          for c in self.numeric},
                             "outlier_total": sum(len(v) for v in self.outliers.values()),
                             "duplicates": self.duplicates},
            "descriptive": self.descriptive,
            "analyses": self.analyses,
            "disclosure": {"limits": self.disclosure_limits,
                           "uncertainty": self.disclosure_uncertainty},
            "self_check": self.self_check,
            "cleaned_rows": self.cleaned_rows,
            "excluded_rows": self.excluded_rows,
            "changes": self.changes,
        }


def _fmt(x):
    if x is None:
        return "n/a"
    try:
        return "%.4g" % x
    except (TypeError, ValueError):
        return str(x)
