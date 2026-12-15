#!/usr/bin/env python3
"""Self-check suite for research-visualization.

Cross-validates the statistical functions against scipy, checks the SVG output
and the nine failure-mode rules, and asserts the example runs end-to-end.
Exit 0 only when everything passes.
"""

import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import charts          # noqa: E402
import consistency     # noqa: E402
import palette         # noqa: E402
import sigtest         # noqa: E402
import svg             # noqa: E402
import tableio         # noqa: E402
import vizstats        # noqa: E402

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
# 1. statistical cross-validation against scipy
# ---------------------------------------------------------------------------
try:
    import numpy as np
    from scipy import stats
    HAVE_SCIPY = True
except Exception:
    HAVE_SCIPY = False

if HAVE_SCIPY:
    rng = np.random.default_rng(42)
    a = rng.normal(0, 1, 40).tolist()
    b = rng.normal(0.3, 1.2, 35).tolist()
    skewed = np.random.gamma(2.0, 1.0, 60).tolist()

    ok(approx(sigtest.welch_t(a, b),
              stats.ttest_ind(a, b, equal_var=False).pvalue),
       "welch t vs scipy")
    ok(approx(sigtest.mann_whitney(a, b),
              stats.mannwhitneyu(a, b, alternative="two-sided").pvalue),
       "mann-whitney vs scipy")
    ok(approx(sigtest.dagostino_pearson(a)["pvalue"],
              stats.normaltest(a).pvalue),
       "dagostino-pearson vs scipy")
    ok(approx(sigtest.dagostino_pearson(skewed)["pvalue"],
              stats.normaltest(skewed).pvalue),
       "dagostino-pearson (skewed) vs scipy")
    q1, q2, q3 = vizstats.quartiles(a)
    ok(approx(q1, float(np.percentile(a, 25))) and
       approx(q2, float(np.percentile(a, 50))) and
       approx(q3, float(np.percentile(a, 75))),
       "quartiles vs numpy")
    ok(approx(vizstats.ci(a),
              stats.t.ppf(0.975, len(a) - 1) * stats.sem(a)),
       "ci vs scipy")
    a2 = rng.normal(0, 1, 40).tolist()
    b2 = rng.normal(0, 1, 40).tolist()
    ok(approx(charts._pearson(a2, b2), stats.pearsonr(a2, b2)[0]),
       "pearson r vs scipy")
    # stars ordering
    ok(sigtest.stars(0.0001) == "***" and sigtest.stars(0.001) == "**"
       and sigtest.stars(0.03) == "*" and sigtest.stars(0.5) == "ns",
       "stars thresholds")

# ---------------------------------------------------------------------------
# 2. palette
# ---------------------------------------------------------------------------
p = palette.palette(8)
ok([c["color"] for c in p] == palette.OKABE_ITO, "Okabe-Ito palette")
ok(all(c["marker"] for c in p), "every series has a marker shape")

# ---------------------------------------------------------------------------
# 3. chart selection rules (no pie, no area/angle encoding)
# ---------------------------------------------------------------------------
case = tableio.Case(os.path.join(ROOT, "examples", "case-mini.json"))
plan = charts.plan(case)
types = [p["type"] for p in plan]
ok("pie" not in types, "no pie chart in plan")
ok("box" in types and "scatter" in types and "heatmap" in types
   and "hist" in types, "plan covers comparison/relationship/structure/distribution")

# ---------------------------------------------------------------------------
# 4. rendering + consistency end-to-end
# ---------------------------------------------------------------------------
import plot_case  # noqa: E402
dq, cleaned, changes = plot_case.data_quality(case)
case.cleaned_rows = cleaned
ok(dq["duplicates"]["removed"] == 1, "example duplicate detected and removed")
out = os.path.join(tempfile.mkdtemp(prefix="viz-check-"), "output")
figures = charts.render(case, out)
ok(len(figures) >= 4, "at least four figures rendered")
cons = consistency.check(case, figures)
ok(cons["all_passed"], "figure-to-source consistency all passed")

# determinism
figures2 = charts.render(case, out)
ok([f["path"] for f in figures] == [f["path"] for f in figures2],
   "figure list is deterministic")
svg_a = open(os.path.join(out, figures[0]["path"]), encoding="utf-8").read()
svg_a2 = open(os.path.join(out, figures2[0]["path"]), encoding="utf-8").read()
ok(svg_a == svg_a2, "SVG bytes are deterministic")

# ---------------------------------------------------------------------------
# 4b. PNG previews (optional matplotlib bridge)
# ---------------------------------------------------------------------------
import preview  # noqa: E402
ok_ok = [f for f in figures if f.get("status") == "ok"]
if preview.available():
    ok(len([f for f in ok_ok if f.get("preview")]) == len(ok_ok),
       "every rendered figure has a PNG preview path")
    png_path = os.path.join(out, ok_ok[0]["preview"])
    ok(os.path.isfile(png_path) and os.path.getsize(png_path) > 0,
       "PNG preview file exists and is non-empty")
    ok(open(png_path, "rb").read(8) == b"\x89PNG\r\n\x1a\n", "PNG magic bytes")
else:
    ok(all(f.get("preview") is None for f in ok_ok),
       "no preview recorded when matplotlib is unavailable")

# ---------------------------------------------------------------------------
# 5. SVG validity and categorical-axis correctness
# ---------------------------------------------------------------------------
for f in figures:
    if f.get("status") != "ok":
        continue
    path = os.path.join(out, f["path"])
    text = open(path, encoding="utf-8").read()
    ok(text.lstrip().startswith("<?xml"), "%s is an XML document" % f["id"])
    root = ET.fromstring(text)
    ok(root.tag == "{http://www.w3.org/2000/svg}svg", "%s is an <svg>" % f["id"])
    ok("viewBox" in root.attrib and root.attrib.get("width", "").endswith("mm"),
       "%s declares physical mm width + viewBox" % f["id"])

box_svg = next(f for f in figures if f["type"] == "box" and f["status"] == "ok")
box_text = open(os.path.join(out, box_svg["path"]), encoding="utf-8").read()
ok("setosa" in box_text and "versicolor" in box_text, "category labels on x axis")
ok("sepal_length (cm)" in box_text, "unit appears on the axis label")
ok("-0.5" not in box_text, "no numeric x ticks on a categorical axis")

# ---------------------------------------------------------------------------
# 6. core modules stay stdlib-only; preview.py is the sole, conditional
#    matplotlib bridge (so the SVG pipeline never hard-depends on it)
# ---------------------------------------------------------------------------
for mod in ("svg.py", "charts.py", "palette.py", "vizstats.py", "sigtest.py",
            "consistency.py", "contract.py", "plot_case.py", "tableio.py",
            "engine.py"):
    src = open(os.path.join(ROOT, "scripts", mod), encoding="utf-8").read()
    ok("import matplotlib" not in src and "from matplotlib" not in src,
       "%s has no matplotlib import" % mod)
    ok("import scipy" not in src and "from scipy" not in src,
       "%s has no scipy import" % mod)

pv_src = open(os.path.join(ROOT, "scripts", "preview.py"), encoding="utf-8").read()
ok("import matplotlib" in pv_src, "preview.py is the matplotlib bridge")
ok("try:" in pv_src and "except Exception" in pv_src,
   "preview.py imports matplotlib conditionally (try/except)")

# ---------------------------------------------------------------------------
# 7. CLI dry-run reports self_check_passed
# ---------------------------------------------------------------------------
env = dict(os.environ)
env["PYTHONDONTWRITEBYTECODE"] = "1"
env["PYTHONIOENCODING"] = "utf-8"
proc = subprocess.run(
    [sys.executable, "-B", os.path.join(ROOT, "scripts", "plot_case.py"),
     "--case", os.path.join(ROOT, "examples", "case-mini.json"), "--dry-run"],
    capture_output=True, text=True, env=env)
ok(proc.returncode == 0, "dry-run exits 0")
payload = json.loads(proc.stdout)
ok(payload.get("self_check_passed") is True, "dry-run self_check_passed is true")
ok(payload.get("totals", {}).get("rows_in") == 19, "dry-run reports rows_in")

print("PASS: %d checks" % checks)
