"""Chart selection and orchestration for the visualization skill.

Chooses figure types from the data types and analysis purpose, renders each to
a deterministic SVG, computes significance annotations where a comparison is
made, and produces a standalone caption plus a per-element data mapping so the
figure can be checked against the source data.
"""

import os

import preview
import sigtest
import svg
import vizstats


def _pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    sx, sy = vizstats.sd(x), vizstats.sd(y)
    if not sx or not sy:
        return None
    mx, my = vizstats.mean(x), vizstats.mean(y)
    r = sum((a - mx) * (b - my) for a, b in zip(x, y)) / ((n - 1) * sx * sy)
    return max(-1.0, min(1.0, r))


def _corr_matrix(columns):
    m = []
    for a in columns:
        row = []
        for b in columns:
            if a == b:
                row.append(1.0)
            else:
                r = _pearson(a, b)
                row.append(r if r is not None else 0.0)
        m.append(row)
    return m


def _numeric_by_group(case, factor, outcome):
    groups, order = {}, []
    for row in case.cleaned_rows if hasattr(case, "cleaned_rows") else case.rows:
        key = str(row.get(factor)).strip() if row.get(factor) is not None else ""
        v = row.get(outcome)
        if key == "" or v is None:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(v)
    return {k: groups[k] for k in order}


def _significance(groups):
    """Pairwise significance vs the first group; returns bracket annotations."""
    keys = list(groups.keys())
    if len(keys) < 2:
        return []
    ref = keys[0]
    pvals, pairs = [], []
    for k in keys[1:]:
        t = sigtest.two_group_test(groups[ref], groups[k])
        if t and t["pvalue"] is not None:
            pvals.append(t["pvalue"])
            pairs.append((0, keys.index(k)))
    if not pvals:
        return []
    if len(pvals) > 1:
        pvals = sigtest.holm(pvals)
    return [{"i": i, "j": j, "label": sigtest.stars(p)}
            for p, (i, j) in zip(pvals, pairs)]


def _units(case, col):
    return case.declared_unit(col)


def plan(case):
    """Return a list of figure specifications, bounded to a focused set."""
    kinds = {c: case.infer_kind(c) for c in case.columns}
    numeric = [c for c in case.columns if kinds[c] == "numeric"]
    categorical = [c for c in case.columns if kinds[c] == "categorical"]
    plans = []
    # 1. group comparison: primary factor x up to 4 numeric outcomes
    if categorical and numeric:
        for num in numeric[:4]:
            plans.append({"type": "box", "factor": categorical[0], "outcome": num})
    # 2. relationship: first two numeric, coloured by the first factor
    if len(numeric) >= 2:
        plans.append({"type": "scatter", "x": numeric[0], "y": numeric[1],
                      "color": categorical[0] if categorical else None})
    # 3. correlation heatmap over up to 8 numeric fields
    if len(numeric) >= 3:
        plans.append({"type": "heatmap", "cols": numeric[:8]})
    # 4. distribution of the first numeric field
    if numeric:
        plans.append({"type": "hist", "col": numeric[0]})
    return plans


def _panel_label(i):
    return chr(ord("a") + i)


def render(case, out_dir, with_preview=True):
    """Render all planned figures. Returns a list of figure records.

    ``with_preview=False`` skips the matplotlib PNG pass (used to produce a
    text-only example bundle); the runtime keeps it enabled so reviewers get a
    rendered preview beside each editable SVG.
    """
    os.makedirs(os.path.join(out_dir, "figures"), exist_ok=True)
    specs = plan(case)
    figures = []
    for idx, spec in enumerate(specs):
        label = _panel_label(idx)
        fname = "fig_%s_%s.svg" % (label, _slug(spec.get("outcome") or spec.get("type")))
        png_name = fname[:-4] + ".png"
        preview_rel = None
        try:
            if spec["type"] == "box":
                groups = _numeric_by_group(case, spec["factor"], spec["outcome"])
                keys = list(groups.keys())
                sig = _significance(groups) if len(keys) <= 4 else []
                unit = _units(case, spec["outcome"])
                ylabel = spec["outcome"] + ((" (%s)" % unit) if unit else "")
                svg_text, mapping = svg.box_chart(
                    keys, [groups[k] for k in keys],
                    title="%s by %s" % (spec["outcome"], spec["factor"]),
                    xlabel=spec["factor"], ylabel=ylabel, sig=sig)
                if with_preview and preview.box_preview(
                        keys, [groups[k] for k in keys],
                        os.path.join(out_dir, "figures", png_name),
                        title="%s by %s" % (spec["outcome"], spec["factor"]),
                        xlabel=spec["factor"], ylabel=ylabel, sig=sig):
                    preview_rel = "figures/%s" % png_name
                caption = _box_caption(spec, keys, groups, sig)
            elif spec["type"] == "scatter":
                xs = [float(r[spec["x"]]) for r in case.rows
                      if _num(r.get(spec["x"]))]
                ys = [float(r[spec["y"]]) for r in case.rows
                      if _num(r.get(spec["y"]))]
                n = min(len(xs), len(ys))
                xs, ys = xs[:n], ys[:n]
                color = None
                if spec["color"]:
                    color = [str(r.get(spec["color"])).strip()
                             for r in case.rows if _num(r.get(spec["x"]))
                             and _num(r.get(spec["y"]))][:n]
                ux = _units(case, spec["x"])
                uy = _units(case, spec["y"])
                svg_text, mapping = svg.scatter_chart(
                    xs, ys, color, title="%s vs %s" % (spec["y"], spec["x"]),
                    xlabel=spec["x"] + ((" (%s)" % ux) if ux else ""),
                    ylabel=spec["y"] + ((" (%s)" % uy) if uy else ""))
                if with_preview and preview.scatter_preview(
                        xs, ys, color,
                        os.path.join(out_dir, "figures", png_name),
                        title="%s vs %s" % (spec["y"], spec["x"]),
                        xlabel=spec["x"] + ((" (%s)" % ux) if ux else ""),
                        ylabel=spec["y"] + ((" (%s)" % uy) if uy else "")):
                    preview_rel = "figures/%s" % png_name
                caption = _scatter_caption(spec, n)
            elif spec["type"] == "heatmap":
                cols = spec["cols"]
                matrix = _corr_matrix([_col_values(case, c) for c in cols])
                short = [c if len(c) <= 12 else c[:11] + "…" for c in cols]
                svg_text, mapping = svg.heatmap_chart(
                    matrix, short, short, title="Pearson correlation matrix")
                if with_preview and preview.heatmap_preview(
                        matrix, short, short,
                        os.path.join(out_dir, "figures", png_name),
                        title="Pearson correlation matrix"):
                    preview_rel = "figures/%s" % png_name
                caption = _heatmap_caption(spec, cols)
            elif spec["type"] == "hist":
                vals = [_num_v(r.get(spec["col"])) for r in case.rows]
                vals = [v for v in vals if v is not None]
                unit = _units(case, spec["col"])
                svg_text, mapping = svg.hist_chart(
                    vals, title="Distribution of %s" % spec["col"],
                    xlabel=spec["col"] + ((" (%s)" % unit) if unit else ""),
                    ylabel="count")
                if with_preview and preview.hist_preview(
                        vals, os.path.join(out_dir, "figures", png_name),
                        title="Distribution of %s" % spec["col"],
                        xlabel=spec["col"] + ((" (%s)" % unit) if unit else ""),
                        ylabel="count"):
                    preview_rel = "figures/%s" % png_name
                caption = _hist_caption(spec, len(vals))
            else:
                continue
        except Exception as exc:
            figures.append({"id": "fig-%s" % label, "type": spec["type"],
                            "status": "failed", "error": str(exc), "spec": spec,
                            "caption": "Figure could not be rendered: %s" % exc})
            continue
        with open(os.path.join(out_dir, "figures", fname), "w", encoding="utf-8") as fh:
            fh.write(svg_text)
        figures.append({"id": "fig-%s" % label, "type": spec["type"],
                        "panel": label, "path": "figures/%s" % fname,
                        "preview": preview_rel,
                        "caption": caption, "status": "ok",
                        "data_mapping": mapping, "spec": spec})
    return figures


# -- caption helpers ------------------------------------------------------
def _box_caption(spec, keys, groups, sig):
    n_str = "; ".join("%s n=%d" % (k, len(groups[k])) for k in keys)
    sig_str = ""
    if sig:
        sig_str = " Significance: " + "; ".join(
            "%s vs %s %s" % (keys[a["i"]], keys[a["j"]], a["label"]) for a in sig)
    return ("Box plot of %s by %s. Boxes show the median and interquartile "
            "range; whiskers extend to 1.5xIQR and points beyond are outliers. "
            "%s.%s" % (spec["outcome"], spec["factor"], n_str, sig_str))


def _scatter_caption(spec, n):
    return ("Scatter plot of %s against %s (n=%d complete pairs). Points are "
            "encoded by position; series are distinguished by colour and shape. "
            "This shows the relationship, not a smoothed summary."
            % (spec["y"], spec["x"], n))


def _heatmap_caption(spec, cols):
    return ("Pearson correlation matrix of %d numeric fields (%s). Cells show "
            "the pairwise Pearson r on a blue-white-red diverging scale from "
            "-1 to +1; values are rounded to two decimals."
            % (len(cols), ", ".join(cols)))


def _hist_caption(spec, n):
    return ("Histogram of %s (n=%d). Bar height is the count in each bin; the "
            "bin width is chosen by the square-root rule. The y-axis starts at "
            "zero so areas are not distorted." % (spec["col"], n))


# -- small helpers --------------------------------------------------------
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


def _col_values(case, col):
    out = []
    for r in case.rows:
        v = _num_v(r.get(col))
        if v is not None:
            out.append(v)
    return out


def _slug(s):
    return "".join(c if c.isalnum() else "-" for c in str(s))
