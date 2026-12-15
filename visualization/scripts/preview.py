"""Matplotlib PNG previews for the visualization skill.

The primary deliverable stays the deterministic, dependency-free SVG (editable
vector, byte-reproducible). This module renders the SAME computed data a second
time with matplotlib and writes a 300 dpi PNG beside each SVG, so a reviewer
who inspects ``/app/output`` can see the figure without an SVG renderer.

Matplotlib is provided by the runtime "scientific-python" image but is not
guaranteed on every machine: every entry point degrades gracefully and returns
False when matplotlib is missing or a render fails, so the SVG pipeline never
breaks because of the preview.
"""

import os

try:
    import matplotlib
    matplotlib.use("Agg")  # headless; no display required
    import matplotlib.pyplot as plt
    MATPLOTLIB_OK = True
except Exception:  # pragma: no cover - depends on the runtime image
    plt = None
    MATPLOTLIB_OK = False

import palette
import vizstats

# matplotlib marker codes for the palette's semantic marker names.
_MARKER_CODES = {
    "circle": "o", "square": "s", "diamond": "D", "triangle": "^",
    "inverted-triangle": "v", "cross": "x", "plus": "+", "star": "*",
}

# Single-column journal width in millimetres, kept in line with svg.py.
_SINGLE_COL_MM = 89.0


def available():
    return MATPLOTLIB_OK


def _new_fig(title, aspect=520.0 / 700.0):
    width_in = _SINGLE_COL_MM / 25.4
    fig, ax = plt.subplots(figsize=(width_in * 1.35, width_in * 1.35 * aspect))
    if title:
        ax.set_title(title, fontsize=10, pad=8)
    return fig, ax


def _save(fig, out_path):
    fig.tight_layout()
    fig.savefig(out_path, dpi=300, format="png", bbox_inches="tight")
    plt.close(fig)
    return True


def _box_stats(g):
    q1, q2, q3 = vizstats.quartiles(g)
    iqr_ = q3 - q1
    lo_fence = q1 - 1.5 * iqr_
    hi_fence = q3 + 1.5 * iqr_
    whisker_lo = min([v for v in g if v >= lo_fence], default=q1)
    whisker_hi = max([v for v in g if v <= hi_fence], default=q3)
    outliers = [v for v in g if v < lo_fence or v > hi_fence]
    return {"med": q2, "q1": q1, "q3": q3,
            "whislo": whisker_lo, "whishi": whisker_hi, "fliers": outliers}


def box_preview(groups, values, out_path, title=None, xlabel=None, ylabel=None,
                sig=None):
    """Render a box plot to PNG. groups[i] label, values[i] list of floats."""
    if not MATPLOTLIB_OK:
        return False
    try:
        stats = [_box_stats(g) for g in values]
        fig, ax = _new_fig(title)
        ax.bxp(stats, positions=list(range(len(groups))), showfliers=True,
               widths=0.55, patch_artist=True,
               boxprops={"facecolor": "#ffffff", "edgecolor": "#000000",
                         "linewidth": 1.2},
               medianprops={"color": "#000000", "linewidth": 2.0},
               whiskerprops={"color": "#000000", "linewidth": 1.2},
               capprops={"color": "#000000", "linewidth": 1.2},
               flierprops={"marker": "o", "markerfacecolor": "none",
                           "markeredgecolor": "#000000", "markersize": 4})
        ax.set_xticks(list(range(len(groups))))
        ax.set_xticklabels([str(g) for g in groups])
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", linestyle=":", linewidth=0.5, alpha=0.6)
        ax.set_axisbelow(True)

        if sig:
            ylim = ax.get_ylim()
            top = ylim[1]
            levels = {}
            for ann in sig:
                i, j, label = ann["i"], ann["j"], ann["label"]
                key = tuple(sorted((i, j)))
                level = levels.get(key, 0)
                levels[key] = level + 1
                y = top + (level + 1) * 0.06 * (top - ylim[0])
                ax.plot([i, i, j, j], [top + level * 0.03 * (top - ylim[0]),
                                       y, y, top + level * 0.03 * (top - ylim[0])],
                        color="#000000", linewidth=1.0)
                ax.text((i + j) / 2.0, y, label, ha="center", va="bottom",
                        fontsize=10)
            ax.set_ylim(ylim[0], top + (len(levels) + 1) * 0.12 * (top - ylim[0]))
        return _save(fig, out_path)
    except Exception:
        return False


def scatter_preview(x, y, groups, out_path, title=None, xlabel=None,
                    ylabel=None):
    """Render a scatter plot to PNG, colour/shape-coded by group."""
    if not MATPLOTLIB_OK:
        return False
    try:
        fig, ax = _new_fig(title)
        if groups is None:
            c = palette.palette(1)[0]
            ax.scatter(x, y, s=14, color=c["color"], marker="o",
                       edgecolors="none")
        else:
            uniq = sorted(set(groups), key=str)
            cols = palette.palette(len(uniq))
            lut = {g: cols[i] for i, g in enumerate(uniq)}
            for g in uniq:
                c = lut[g]
                xs = [xi for xi, gi in zip(x, groups) if gi == g]
                ys = [yi for yi, gi in zip(y, groups) if gi == g]
                ax.scatter(xs, ys, s=14, color=c["color"],
                           marker=_MARKER_CODES.get(c["marker"], "o"),
                           edgecolors="none", label=str(g))
            ax.legend(frameon=False, fontsize=8, ncol=1)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.grid(linestyle=":", linewidth=0.5, alpha=0.6)
        return _save(fig, out_path)
    except Exception:
        return False


def hist_preview(values, out_path, title=None, xlabel=None, ylabel="count"):
    """Render a histogram to PNG with the same sqrt-rule bins as svg.py."""
    if not MATPLOTLIB_OK:
        return False
    try:
        bins = int(max(6, min(30, round(len(values) ** 0.5))))
        vmin, vmax = min(values), max(values)
        span = (vmax - vmin) or 1.0
        width = span / bins
        edges = [vmin + width * i for i in range(bins + 1)]
        fig, ax = _new_fig(title)
        ax.hist(values, bins=edges, color="#0072B2", edgecolor="#ffffff",
                linewidth=0.5)
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.set_ylim(bottom=0)
        return _save(fig, out_path)
    except Exception:
        return False


def heatmap_preview(matrix, row_labels, col_labels, out_path, title=None,
                    vmin=-1.0, vmax=1.0):
    """Render a correlation heatmap to PNG with a diverging colour scale."""
    if not MATPLOTLIB_OK:
        return False
    try:
        fig, ax = _new_fig(title, aspect=1.0)
        im = ax.imshow(matrix, cmap="RdBu_r", vmin=vmin, vmax=vmax,
                       aspect="equal", interpolation="nearest")
        ax.set_xticks(list(range(len(col_labels))))
        ax.set_yticks(list(range(len(row_labels))))
        ax.set_xticklabels([str(c) for c in col_labels], rotation=45, ha="right",
                           fontsize=8)
        ax.set_yticklabels([str(r) for r in row_labels], fontsize=8)
        for i in range(len(row_labels)):
            for j in range(len(col_labels)):
                v = matrix[i][j]
                ax.text(j, i, vizstats.fmt(v, 2), ha="center", va="center",
                        fontsize=8, color="#000000" if 0.25 < (v - vmin) / (vmax - vmin) < 0.75 else "#ffffff")
        cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
        cbar.set_label("r")
        return _save(fig, out_path)
    except Exception:
        return False
