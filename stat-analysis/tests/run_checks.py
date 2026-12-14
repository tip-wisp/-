#!/usr/bin/env python3
"""Self-checks for the statistics skill.

Run:  python3 tests/run_checks.py

Two independent layers:

  1. Numerical cross-validation — the self-implemented engine and every test
     statistic / p-value are compared against scipy. scipy is an *optional*
     development dependency: if it is absent, these checks are skipped and the
     self-contained behavioural checks below still run.
  2. Behavioural checks — each of the nine failure modes in
     references/statistics-rules.md is exercised on a fixture with known faults,
     so the policy is executed rather than asserted.
"""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)

import contract        # noqa: E402
import engine          # noqa: E402
import pipeline        # noqa: E402
import statistics as S  # noqa: E402
import tableio         # noqa: E402

try:
    import numpy as np
    import scipy.stats as st
    from scipy import special
    HAVE_SCIPY = True
except Exception:
    HAVE_SCIPY = False

PASS, FAIL, SKIPPED = [], [], []


def check(name, condition, detail=""):
    if condition:
        PASS.append(name)
        print("  PASS  " + name)
    else:
        FAIL.append(name)
        print("  FAIL  " + name + (("  — " + str(detail)) if detail else ""))


def skip(name, reason):
    SKIPPED.append(name)
    print("  SKIP  " + name + "  — " + reason)


def run_case(payload, name="case"):
    tmp = tempfile.mkdtemp(prefix="stat-%s-" % name)
    path = os.path.join(tmp, "case.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False)
    case = tableio.Case(path)
    analyzer = pipeline.Analyzer(case).run()
    return case, analyzer, analyzer.report()


# ---------------------------------------------------------------------------
# 1. Engine cross-validation against scipy
# ---------------------------------------------------------------------------
def test_engine():
    print("\n[1] distribution backbone vs scipy")
    if not HAVE_SCIPY:
        skip("engine vs scipy", "scipy not installed")
        return
    worst = 0.0
    for p in [1e-10, 1e-6, 1e-3, 0.01, 0.1, 0.5, 0.9, 0.99, 0.999, 0.99999999]:
        worst = max(worst, abs(engine.normal_ppf(p) - st.norm.ppf(p)))
        worst = max(worst, abs(engine.normal_cdf(engine.normal_ppf(p)) - p))
    for df in [1, 2, 5, 30, 1000]:
        for p in [0.001, 0.05, 0.5, 0.95, 0.999]:
            worst = max(worst, abs(engine.t_ppf(p, df) - st.t.ppf(p, df)))
            worst = max(worst, abs(engine.t_cdf(engine.t_ppf(p, df), df) - p))
    for df1, df2 in [(1, 5), (5, 5), (10, 2), (20, 100)]:
        for p in [0.01, 0.05, 0.5, 0.95, 0.99]:
            worst = max(worst, abs(engine.f_ppf(p, df1, df2) - st.f.ppf(p, df1, df2)))
    for df in [1, 2, 5, 30]:
        for p in [0.001, 0.05, 0.5, 0.95, 0.999]:
            worst = max(worst, abs(engine.chi2_ppf(p, df) - st.chi2.ppf(p, df)))
    for a in [0.5, 1.5, 5.0, 50.0]:
        for x in [0.01, 1.0, 5.0, 100.0]:
            worst = max(worst, abs(engine.gammainc(a, x) - special.gammainc(a, x)))
    for a, b in [(0.5, 0.5), (2, 5), (10, 10)]:
        for x in [0.01, 0.3, 0.5, 0.9, 0.99]:
            worst = max(worst, abs(engine.betainc(a, b, x) - special.betainc(a, b, x)))
    check("backbone worst error < 1e-6 (actual %.3e)" % worst, worst < 1e-6, worst)


# ---------------------------------------------------------------------------
# 2. Test statistics cross-validation against scipy
# ---------------------------------------------------------------------------
def test_statistics():
    print("\n[2] test statistics vs scipy")
    if not HAVE_SCIPY:
        skip("statistics vs scipy", "scipy not installed")
        return
    rng = np.random.default_rng(11)
    a = list(rng.normal(0, 1, 40))
    b = list(rng.normal(0.6, 1, 40))
    m = S.ttest_ind(a, b, equal_var=True)
    r = st.ttest_ind(a, b, equal_var=True)
    check("student t", abs(m["statistic"] - r.statistic) < 1e-8
          and abs(m["pvalue"] - r.pvalue) < 1e-8)
    m = S.ttest_ind(a, b, equal_var=False)
    r = st.ttest_ind(a, b, equal_var=False)
    check("welch t", abs(m["statistic"] - r.statistic) < 1e-8
          and abs(m["pvalue"] - r.pvalue) < 1e-8)
    m = S.mannwhitneyu(a, b)
    r = st.mannwhitneyu(a, b)
    check("mann-whitney u", abs(m["statistic"] - r.statistic) < 1e-6
          and abs(m["pvalue"] - r.pvalue) < 1e-3)
    p1 = list(rng.normal(0, 1, 30))
    p2 = [x + rng.normal(0.5, 1) for x in p1]
    m = S.ttest_rel(p1, p2)
    r = st.ttest_rel(p1, p2)
    check("paired t", abs(m["statistic"] - r.statistic) < 1e-8)
    m = S.wilcoxon(p1, p2)
    r = st.wilcoxon(p1, p2)
    check("wilcoxon", abs(m["statistic"] - r.statistic) < 1e-6
          and abs(m["pvalue"] - r.pvalue) < 1e-3)
    g = [list(rng.normal(0, 1, 30)), list(rng.normal(0.5, 1, 30)),
         list(rng.normal(1.2, 1, 30))]
    m = S.f_oneway(g)
    r = st.f_oneway(*g)
    check("anova", abs(m["statistic"] - r.statistic) < 1e-8)
    g2 = [list(rng.exponential(1, 30)), list(rng.exponential(1.5, 30)),
          list(rng.exponential(2, 30))]
    m = S.kruskal(g2)
    r = st.kruskal(*g2)
    check("kruskal-wallis", abs(m["statistic"] - r.statistic) < 1e-8)
    table = [[20, 30, 50], [45, 25, 15]]
    m = S.chi2_contingency(table)
    r = st.chi2_contingency(table)
    check("chi2", abs(m["statistic"] - r.statistic) < 1e-8)
    x = list(rng.normal(0, 1, 60))
    y = [0.6 * v + rng.normal(0, 1) for v in x]
    m = S.pearsonr(x, y)
    r = st.pearsonr(x, y)
    check("pearson", abs(m["statistic"] - r.statistic) < 1e-8)
    for center, sc in [("median", "median"), ("mean", "mean")]:
        g1 = list(rng.normal(0, 1, 40))
        g2 = list(rng.normal(0, 3, 40))
        m = S.levene([g1, g2], center=center)
        r = st.levene(g1, g2, center=sc)
        check("levene %s" % center, abs(m["statistic"] - r.statistic) < 1e-8)
    for n in (12, 60, 300):
        d = list(rng.normal(0, 1, n))
        m = S.dagostino_pearson(d)
        r = st.normaltest(d)
        check("dagostino-pearson n=%d" % n,
              abs(m["statistic"] - r.statistic) < 1e-6
              and abs(m["pvalue"] - r.pvalue) < 1e-6)


# ---------------------------------------------------------------------------
# 3. Behavioural: the nine failure modes
# ---------------------------------------------------------------------------
def test_anti_patterns():
    print("\n[3] nine failure modes exercised")
    # three groups (k>2 must route to ANOVA/Kruskal, never pairwise t)
    rng3 = __import__("random")
    rng3.seed(5)
    rows = []
    for grp, base in (("A", 0.0), ("B", 1.0), ("C", 2.0)):
        for i in range(10):
            rows.append({"group": grp, "value": base + rng3.gauss(0, 1)})
    rows.append({"group": "A", "value": 0.0})   # duplicate of A's first? no; extra
    payload = {
        "case_id": "fixture-three-group",
        "task": "compare value across the three groups A, B and C",
        "data_dictionary": {"group": {"type": "categorical"},
                            "value": {"type": "number", "unit": "u"}},
        "records": rows,
        "output_contract": {"test_results": "inference", "effect_size": "es",
                            "status": "s"},
    }
    _, _, report = run_case(payload, "three")
    analyses = {a["id"]: a for a in report["analyses"]}
    a = analyses.get("value~group")
    check("three groups routed to multi-group, not two-sample t",
          a is not None and a.get("design") == "multi-group", a and a.get("test", {}).get("method"))
    check("omnibus method is anova-family (not student-t)",
          a is not None and a["test"]["method"] in ("one-way-anova", "welch-anova", "kruskal-wallis"),
          a and a["test"]["method"])
    check("normality computed per group",
          a is not None and all(g in a["assumptions"]["normality"] for g in ("A", "B", "C")))
    check("homogeneity computed",
          a is not None and a["assumptions"]["homogeneity"] is not None)
    check("effect size eta/omega or epsilon present",
          a is not None and a["effect_size"]
          and ("omega_squared" in a["effect_size"]
               or "epsilon_squared" in a["effect_size"]),
          a and a["effect_size"])
    check("post-hoc p-values corrected with Holm and BH",
          a is not None and all("p_holm" in p and "p_bh" in p for p in a.get("posthoc", [])))

    # two groups with a missing value and a duplicate
    rows2 = [
        {"group": "control", "score": 10.0}, {"group": "control", "score": 10.5},
        {"group": "control", "score": 9.8}, {"group": "control", "score": ""},
        {"group": "treat", "score": 13.0}, {"group": "treat", "score": 13.5},
        {"group": "treat", "score": 12.8}, {"group": "treat", "score": 13.2},
        {"group": "control", "score": 10.0},
    ]
    payload2 = {
        "case_id": "fixture-two-group",
        "task": "compare score between control and treat",
        "data_dictionary": {"group": {"type": "categorical"},
                            "score": {"type": "number", "unit": "u"}},
        "records": rows2,
        "output_contract": {"test_results": "x", "cleaned_table": "x", "status": "s"},
    }
    _, _, r2 = run_case(payload2, "two")
    check("missing counted, not zeroed", r2["data_quality"]["missing_total"] == 1,
          r2["data_quality"]["missing_total"])
    check("duplicate removed and counted", r2["data_quality"]["duplicates"]["removed"] == 1,
          r2["data_quality"]["duplicates"])
    a2 = {x["id"]: x for x in r2["analyses"]}.get("score~group")
    check("effect size with CI present",
          a2 is not None and a2["effect_size"] is not None
          and a2["effect_size"].get("ci") is not None)
    interp = (a2 or {}).get("interpretation", "")
    check("interpretation never writes 'prove'",
          "prove" not in interp and "proved" not in interp)
    check("interpretation distinguishes significance from practical importance",
          "practical importance" in interp or "practical significance" in interp)
    check("sensitivity run recorded", a2 is not None and "sensitivity" in a2)
    check("field kind and unit reported",
          r2["columns"]["score"]["kind"] == "numeric"
          and r2["columns"]["score"]["unit"] == "u")

    # portability: scripts never import scipy/numpy/pandas
    bad = []
    for fn in os.listdir(SCRIPTS):
        if not fn.endswith(".py"):
            continue
        with open(os.path.join(SCRIPTS, fn), encoding="utf-8") as fh:
            text = fh.read()
        for dep in ("import scipy", "import numpy", "import pandas", "import matplotlib"):
            if dep in text:
                bad.append(fn + ":" + dep)
    check("scripts import no external scientific package", not bad, bad)


# ---------------------------------------------------------------------------
# 4. paired / correlation / contingency
# ---------------------------------------------------------------------------
def test_designs():
    print("\n[4] paired, correlation and contingency designs")
    rows = []
    for i in range(12):
        rows.append({"id": i, "before": 10 + i * 0.3, "after": 11 + i * 0.3})
    payload = {
        "case_id": "fixture-paired",
        "task": "test the paired before-after change",
        "data_dictionary": {"before": {"type": "number"}, "after": {"type": "number"}},
        "records": rows,
    }
    _, _, r = run_case(payload, "paired")
    paired = [a for a in r["analyses"] if a.get("design") == "paired"]
    check("paired design detected", bool(paired), [a.get("id") for a in r["analyses"]])
    if paired:
        check("paired test is paired-t or wilcoxon",
              paired[0]["test"]["method"] in ("paired-t", "wilcoxon-signed-rank"))

    corr_rows = [{"x": i, "y": 2 * i + 1} for i in range(30)]
    payload = {"case_id": "fixture-corr", "task": "measure the correlation between x and y",
               "data_dictionary": {"x": {"type": "number"}, "y": {"type": "number"}},
               "records": corr_rows}
    _, _, r = run_case(payload, "corr")
    corr = [a for a in r["analyses"] if a.get("design") == "correlation"]
    check("correlation design detected", bool(corr))
    if corr:
        check("correlation coefficient with CI", corr[0]["effect_size"].get("ci") is not None)

    ct_rows = [{"sex": "M", "outcome": "recover"} for _ in range(20)]
    ct_rows += [{"sex": "M", "outcome": "not"} for _ in range(5)]
    ct_rows += [{"sex": "F", "outcome": "recover"} for _ in range(12)]
    ct_rows += [{"sex": "F", "outcome": "not"} for _ in range(13)]
    payload = {"case_id": "fixture-contingency",
               "task": "assess the association between sex and outcome",
               "data_dictionary": {"sex": {"type": "categorical"},
                                   "outcome": {"type": "categorical"}},
               "records": ct_rows}
    _, _, r = run_case(payload, "cont")
    ct = [a for a in r["analyses"] if a.get("design") == "contingency"]
    check("contingency design detected", bool(ct))
    if ct:
        check("cramers V reported", ct[0]["effect_size"]["name"] == "cramers-v")


# ---------------------------------------------------------------------------
# 5. SQLite read-only
# ---------------------------------------------------------------------------
def test_sqlite():
    print("\n[5] SQLite read-only")
    tmp = tempfile.mkdtemp(prefix="stat-db-")
    db = os.path.join(tmp, "data.db")
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE data (grp TEXT, val REAL)")
    for i in range(10):
        conn.execute("INSERT INTO data VALUES (?, ?)", ("A", i))
    for i in range(10):
        conn.execute("INSERT INTO data VALUES (?, ?)", ("B", i + 5.0))
    conn.commit()
    conn.close()
    payload = {"case_id": "fixture-sqlite", "task": "compare val across grp",
               "database": db,
               "data_dictionary": {"grp": {"type": "categorical"},
                                   "val": {"type": "number", "unit": "u"}},
               "output_contract": {"test_results": "x", "status": "s"}}
    _, _, r = run_case(payload, "sqlite")
    check("SQLite table read", r["data_quality"]["missing_total"] >= 0
          and len(r["cleaned_rows"]) == 20, len(r["cleaned_rows"]))
    check("SQLite source recorded", r["input"]["db_path"] == db, r["input"].get("db_path"))


# ---------------------------------------------------------------------------
# 6. contract-adaptive output and failure modes
# ---------------------------------------------------------------------------
def test_contract_and_failures():
    print("\n[6] contract-adaptive output and failure modes")
    payload = {
        "case_id": "fixture-contract",
        "task": "compare score across group",
        "data_dictionary": {"group": {"type": "categorical"},
                            "score": {"type": "number"}},
        "records": [{"group": "A", "score": 1.0}, {"group": "B", "score": 2.0},
                    {"group": "A", "score": 1.5}, {"group": "B", "score": 2.5},
                    {"group": "A", "score": 1.2}, {"group": "B", "score": 2.2},
                    {"group": "A", "score": 1.8}, {"group": "B", "score": 2.8}],
        "output_contract": {"test_results": "x", "unmappable_field_xyz": "y",
                            "status": "s"},
    }
    case, _, report = run_case(payload, "contract")
    result = contract.build_result(case, report)
    check("mappable contract field filled", "test_results" in result)
    check("unmappable field listed, not invented",
          any(u["field"] == "unmappable_field_xyz"
              for u in result.get("contract_fields_unfilled", [])),
          result.get("contract_fields_unfilled"))
    check("case_id present", result["case_id"] == "fixture-contract")

    # unreadable case -> raises, not fabricates
    tmp = tempfile.mkdtemp(prefix="stat-broken-")
    bad = os.path.join(tmp, "case.json")
    with open(bad, "wb") as fh:
        fh.write(b"\x00\x01 not json")
    raised = False
    try:
        tableio.Case(bad)
    except Exception:
        raised = True
    check("corrupt case raises instead of fabricating", raised)

    missing = subprocess.run(
        [sys.executable, "-B", os.path.join(SCRIPTS, "analyze_case.py"),
         "--case", os.path.join(tmp, "nope.json"), "--out", tmp],
        capture_output=True, text=True)
    check("missing case exits nonzero with a message",
          missing.returncode != 0 and "not found" in (missing.stderr or ""))


def main():
    test_engine()
    test_statistics()
    test_anti_patterns()
    test_designs()
    test_sqlite()
    test_contract_and_failures()
    total = len(PASS) + len(FAIL) + len(SKIPPED)
    print("\n%d passed, %d failed, %d skipped (of %d checks)"
          % (len(PASS), len(FAIL), len(SKIPPED), total))
    if FAIL:
        print("failed: " + ", ".join(FAIL))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
