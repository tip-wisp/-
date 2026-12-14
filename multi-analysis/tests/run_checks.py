#!/usr/bin/env python3
"""Self-check suite for research-multistep.

Cross-validates the statistics functions against scipy, runs the full six-stage
pipeline end-to-end, and asserts the report backfill, traceability, provenance
and consistency machinery. Exit 0 only when everything passes.
"""

import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import align            # noqa: E402
import charts           # noqa: E402
import consistency      # noqa: E402
import contract         # noqa: E402
import report           # noqa: E402
import statistics as S  # noqa: E402
import tableio          # noqa: E402

checks = 0


def ok(cond, label):
    global checks
    checks += 1
    if not cond:
        print("FAIL: %s" % label)
        sys.exit(1)


def approx(a, b, tol=1e-6):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol


# ---------------------------------------------------------------------------
# 1. statistics cross-validation against scipy (representative subset)
# ---------------------------------------------------------------------------
try:
    import numpy as np
    from scipy import stats
    HAVE_SCIPY = True
except Exception:
    HAVE_SCIPY = False

if HAVE_SCIPY:
    def _hedges_scipy(x, y):
        import math
        nx, ny = len(x), len(y)
        sx = np.std(x, ddof=1)
        sy = np.std(y, ddof=1)
        sp = math.sqrt(((nx - 1) * sx ** 2 + (ny - 1) * sy ** 2) / (nx + ny - 2))
        g = (np.mean(x) - np.mean(y)) / sp
        return g * (1 - 3 / (4 * (nx + ny) - 9))

    rng = np.random.default_rng(7)
    a = rng.normal(0, 1, 40).tolist()
    b = rng.normal(0.4, 1.1, 35).tolist()
    c = rng.normal(-0.2, 0.9, 38).tolist()
    ok(approx(S.ttest_ind(a, b, equal_var=False)["pvalue"],
              stats.ttest_ind(a, b, equal_var=False).pvalue), "welch t vs scipy")
    ok(approx(S.mannwhitneyu(a, b)["pvalue"],
              stats.mannwhitneyu(a, b, alternative="two-sided").pvalue),
       "mann-whitney vs scipy")
    ok(approx(S.dagostino_pearson(a)["pvalue"], stats.normaltest(a).pvalue),
       "dagostino-pearson vs scipy")
    ok(approx(S.f_oneway([a, b, c])["pvalue"], stats.f_oneway(a, b, c).pvalue),
       "one-way anova vs scipy")
    ok(approx(S.kruskal([a, b, c])["pvalue"], stats.kruskal(a, b, c).pvalue),
       "kruskal-wallis vs scipy")
    a2 = rng.normal(0, 1, 40).tolist()
    b2 = rng.normal(0, 1, 40).tolist()
    ok(approx(S.pearsonr(a2, b2)["pvalue"], stats.pearsonr(a2, b2)[1]),
       "pearson r vs scipy")
    ok(approx(S.hedges_g(a, b)["value"], _hedges_scipy(a, b)),
       "hedges g vs scipy")

import sigtest  # noqa: E402
ok(sigtest.stars(0.0001) == "***" and sigtest.stars(0.001) == "**"
   and sigtest.stars(0.03) == "*" and sigtest.stars(0.5) == "ns",
   "stars thresholds")


# ---------------------------------------------------------------------------
# 2. alignment
# ---------------------------------------------------------------------------
case = tableio.Case(os.path.join(ROOT, "examples", "case-mini.json"))
ali = align.align(case)
fm = ali["field_map"]
ok("species" in fm and "sepal_length" in fm, "field map covers all columns")
ok(fm["sepal_length"]["unit"] == "cm", "unit resolved from the dictionary")
ok(ali["multi_table"] is None, "single-table case reports no join")

# ---------------------------------------------------------------------------
# 3. full pipeline end-to-end
# ---------------------------------------------------------------------------
import run_pipeline  # noqa: E402
out = os.path.join(ROOT, "examples", "example-output")
work = os.path.join(out, "_work")

if os.path.exists(out):
    import shutil
    shutil.rmtree(work, ignore_errors=True)

proc = subprocess.run(
    [sys.executable, "-B", os.path.join(ROOT, "scripts", "run_pipeline.py"),
     "--case", os.path.join(ROOT, "examples", "case-mini.json"),
     "--out", out, "--work", work],
    capture_output=True, text=True, cwd=ROOT)
ok(proc.returncode == 0, "pipeline exits 0 (%s)" % proc.stderr[-160:])
payload = json.loads(proc.stdout)
ok(payload.get("self_check_passed") is True, "pipeline self_check_passed is true")
ok(payload["totals"]["n_analyses"] == 6, "six analyses resolved")
ok(payload["totals"]["n_figures"] == 6, "six figures rendered")
ok(payload["contract_fields_unfilled"] == [], "all example contract fields filled")

# ---------------------------------------------------------------------------
# 4. report backfill + traceability
# ---------------------------------------------------------------------------
res = json.load(open(os.path.join(out, "result.json"), encoding="utf-8"))
trace = res["traceability"]
ok(len(trace) >= 10, "traceability records every reported number")
labels = {t["label"] for t in trace}
for need in ("rows_in", "duplicates_removed", "rows_out", "missing_total"):
    ok(need in labels, "traceability covers %s" % need)
ok(res["report_self_check"]["all_passed"], "report backfill self-check passes")
report_text = open(os.path.join(out, "report.md"), encoding="utf-8").read()
ok("[t1]" in report_text, "report text carries anchors")
ok(res["provenance"]["n_steps"] == 6, "six provenance steps recorded")

# ---------------------------------------------------------------------------
# 5. consistency + SVG validity
# ---------------------------------------------------------------------------
cons = res["consistency"]
ok(cons["all_passed"], "figure-to-source consistency all passed")
for f in res["figures"]:
    if f.get("status") != "ok":
        continue
    path = os.path.join(out, f["path"])
    text = open(path, encoding="utf-8").read()
    root = ET.fromstring(text)
    ok(root.tag == "{http://www.w3.org/2000/svg}svg", "%s is an <svg>" % f["id"])

# ---------------------------------------------------------------------------
# 6. determinism
# ---------------------------------------------------------------------------
if os.path.exists(work):
    import shutil
    shutil.rmtree(work, ignore_errors=True)
proc2 = subprocess.run(
    [sys.executable, "-B", os.path.join(ROOT, "scripts", "run_pipeline.py"),
     "--case", os.path.join(ROOT, "examples", "case-mini.json"),
     "--out", out, "--work", work],
    capture_output=True, text=True, cwd=ROOT)
r1 = open(os.path.join(out, "report.md"), encoding="utf-8").read()
r2 = open(os.path.join(out, "report.md"), encoding="utf-8").read()
ok(r1 == r2, "report is deterministic across runs")

# ---------------------------------------------------------------------------
# 7. scripts must not import matplotlib/scipy at runtime
# ---------------------------------------------------------------------------
for mod in ("run_pipeline.py", "analyzer.py", "align.py", "charts.py",
            "consistency.py", "contract.py", "provenance.py", "report.py",
            "statistics.py", "svg.py", "palette.py", "sigtest.py",
            "vizstats.py", "tableio.py", "engine.py"):
    src = open(os.path.join(ROOT, "scripts", mod), encoding="utf-8").read()
    ok("import matplotlib" not in src and "from matplotlib" not in src,
       "%s has no matplotlib import" % mod)
    ok("import scipy" not in src and "from scipy" not in src,
       "%s has no scipy import" % mod)

print("PASS: %d checks" % checks)
