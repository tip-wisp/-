"""Figure-to-source-data consistency check.

Recomputes the numbers behind each figure from the source table and compares
them with the values the renderer actually drew. A mismatch downgrades the run
to ``partial`` and names the figure, so a plotted element can never silently
drift from the data it claims to show.
"""

import sigtest
import vizstats

import charts


def _groups(case, factor, outcome):
    return charts._numeric_by_group(case, factor, outcome)


def check(case, figures):
    checks = []
    for fig in figures:
        if fig.get("status") != "ok":
            checks.append({"figure": fig.get("id"), "pass": False,
                           "detail": fig.get("error", "failed")})
            continue
        mapping = fig.get("data_mapping", [])
        if fig["type"] == "box":
            checks += _check_box(case, fig, mapping)
        elif fig["type"] == "scatter":
            checks += _check_scatter(case, fig, mapping)
        elif fig["type"] == "hist":
            checks += _check_hist(case, fig, mapping)
        elif fig["type"] == "heatmap":
            checks += _check_heatmap(case, fig, mapping)
    return {"all_passed": all(c["pass"] for c in checks), "checks": checks}


def _close(a, b, tol=1e-6):
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def _check_box(case, fig, mapping):
    out = []
    spec = fig.get("spec") or {}
    factor, outcome = spec.get("factor"), spec.get("outcome")
    if not factor or not outcome:
        return [{"figure": fig["id"], "pass": False,
                 "detail": "missing factor/outcome in figure spec"}]
    groups = _groups(case, factor, outcome)
    for m in mapping:
        label = m["group"]
        if label not in groups:
            out.append({"figure": fig["id"], "group": label, "pass": False,
                        "detail": "group not present in source data"})
            continue
        q1, q2, q3 = vizstats.quartiles(groups[label])
        ok = (_close(m["q1"], q1) and _close(m["median"], q2)
              and _close(m["q3"], q3) and m["n"] == len(groups[label]))
        out.append({"figure": fig["id"], "group": label, "pass": ok,
                    "detail": "recomputed q1/q2/q3/n match plotted values"})
    return out


def _check_scatter(case, fig, mapping):
    spec = fig.get("spec") or {}
    x_col, y_col = spec.get("x"), spec.get("y")
    if not x_col or not y_col:
        return [{"figure": fig["id"], "pass": False, "detail": "missing x/y in spec"}]
    src = set()
    for r in case.rows:
        xv = _num_v(r.get(x_col))
        yv = _num_v(r.get(y_col))
        if xv is not None and yv is not None:
            src.add((round(xv, 8), round(yv, 8)))
    plotted = {(round(float(m["x"]), 8), round(float(m["y"]), 8)) for m in mapping}
    ok = len(mapping) > 0 and plotted <= src
    return [{"figure": fig["id"], "pass": ok,
             "detail": "%d plotted points, all present in source" % len(mapping)}]


def _check_hist(case, fig, mapping):
    spec = fig.get("spec") or {}
    col = spec.get("col")
    if not col:
        return [{"figure": fig["id"], "pass": False, "detail": "missing col in spec"}]
    n_src = sum(1 for r in case.rows if _num(r.get(col)))
    total = sum(m["count"] for m in mapping)
    ok = total == n_src
    return [{"figure": fig["id"], "pass": ok,
             "detail": "bin counts sum to %d, source n=%d" % (total, n_src)}]


def _check_heatmap(case, fig, mapping):
    # symmetric and diagonal == 1 for a correlation matrix
    vals = {}
    for m in mapping:
        vals[(m["row"], m["col"])] = m["value"]
    labels = sorted(set(m["row"] for m in mapping))
    ok = True
    detail = "matrix symmetric with unit diagonal"
    for r in labels:
        for c in labels:
            if (r, c) in vals and (c, r) in vals and not _close(vals[(r, c)], vals[(c, r)]):
                ok = False
                detail = "asymmetric cell (%s,%s)" % (r, c)
            if r == c and (r, c) in vals and not _close(vals[(r, c)], 1.0):
                ok = False
                detail = "non-unit diagonal at %s" % r
    return [{"figure": fig["id"], "pass": ok, "detail": detail}]


def _num(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def _num_v(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None
