"""A small, deterministic SVG figure renderer for scientific plots.

Pure standard library, no matplotlib and no font files: text is written in a
generic font-family so the figure is byte-for-byte reproducible on any machine
and scales losslessly (vector). Publication size is declared in millimetres
(single column 89 mm by default) so the exported SVG lands in a journal column
without re-flow.

Every plotted mark is recorded by ``charts.py`` into a data-mapping list so a
reviewer can verify that each visual element corresponds to a source value.
"""

import math

_SVG_NS = "http://www.w3.org/2000/svg"
_FONT = "Helvetica, Arial, sans-serif"


def escape(text):
    return (str(text).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;"))


def fmt(v, digits=4):
    if v is None:
        return "n/a"
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return "n/a"
        return ("%%.%dg" % digits) % v
    return str(v)


def _nice_ticks(vmin, vmax, n=6):
    """Return 'nice' tick values covering [vmin, vmax]."""
    if vmin == vmax:
        return [vmin]
    if vmin > vmax:
        vmin, vmax = vmax, vmin
    span = vmax - vmin
    step0 = span / max(n, 1)
    mag = 10 ** math.floor(math.log10(step0))
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if step0 <= step:
            break
    start = math.ceil(vmin / step) * step
    ticks = []
    v = start
    while v <= vmax + 1e-9 * span:
        ticks.append(v)
        v += step
    return ticks


class _Scale:
    def __init__(self, dmin, dmax, pmin, pmax, log=False):
        self.log = log and dmin > 0
        if self.log:
            dmin = math.log10(dmin)
            dmax = math.log10(dmax)
        if dmin == dmax:
            dmax = dmin + 1.0
        self.dmin, self.dmax = float(dmin), float(dmax)
        self.pmin, self.pmax = float(pmin), float(pmax)

    def map(self, value):
        if self.log:
            value = math.log10(value) if value > 0 else self.dmin
        return self.pmin + (value - self.dmin) / (self.dmax - self.dmin) * (self.pmax - self.pmin)

    def ticks(self, n=6):
        if self.log:
            lo = math.ceil(self.dmin)
            hi = math.floor(self.dmax)
            return [10 ** k for k in range(int(lo), int(hi) + 1)]
        return _nice_ticks(self.dmin, self.dmax, n)


class Figure:
    def __init__(self, width_mm=89.0, title=None):
        self.width_mm = width_mm
        self.view_w = 700
        self.view_h = 520
        self.height_mm = width_mm * self.view_h / self.view_w
        self.margin = {"left": 78, "right": 24, "top": 56, "bottom": 74}
        self.plot = {
            "x": self.margin["left"],
            "y": self.margin["top"],
            "w": self.view_w - self.margin["left"] - self.margin["right"],
            "h": self.view_h - self.margin["top"] - self.margin["bottom"],
        }
        self.elements = []
        self.title = title
        self.x_scale = None
        self.y_scale = None

    # -- geometry ---------------------------------------------------------
    def set_scales(self, xmin, xmax, ymin, ymax, xlog=False, ylog=False):
        p = self.plot
        self.x_scale = _Scale(xmin, xmax, p["x"], p["x"] + p["w"], log=xlog)
        self.y_scale = _Scale(ymin, ymax, p["y"] + p["h"], p["y"], log=ylog)

    def x(self, v):
        return self.x_scale.map(v)

    def y(self, v):
        return self.y_scale.map(v)

    # -- primitives -------------------------------------------------------
    def _push(self, s):
        self.elements.append(s)

    def text(self, x, y, s, size=12, anchor="start", fill="#000000",
             weight="normal", style=None):
        extra = ""
        if style:
            extra = " style=\"%s\"" % escape(style)
        self._push('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                   'text-anchor="%s" fill="%s" font-weight="%s"%s>%s</text>'
                   % (fmt(x), fmt(y), _FONT, fmt(size), anchor, fill, weight,
                      extra, escape(s)))

    def rotated_text(self, x, y, s, size=14, angle=-90):
        self._push('<text x="%s" y="%s" font-family="%s" font-size="%s" '
                   'text-anchor="middle" fill="#000000" transform="rotate(%s %s %s)">%s</text>'
                   % (fmt(x), fmt(y), _FONT, fmt(size), fmt(angle), fmt(x),
                      fmt(y), escape(s)))

    def line(self, x1, y1, x2, y2, stroke="#000000", width=1.0, dash=None):
        d = ' stroke-dasharray="%s"' % dash if dash else ""
        self._push('<line x1="%s" y1="%s" x2="%s" y2="%s" stroke="%s" '
                   'stroke-width="%s"%s/>' % (fmt(x1), fmt(y1), fmt(x2), fmt(y2),
                                              stroke, fmt(width), d))

    def rect(self, x, y, w, h, fill="#000000", stroke="none", width=1.0, rx=0):
        self._push('<rect x="%s" y="%s" width="%s" height="%s" fill="%s" '
                   'stroke="%s" stroke-width="%s" rx="%s"/>'
                   % (fmt(x), fmt(y), fmt(w), fmt(h), fill, stroke, fmt(width), fmt(rx)))

    def circle(self, cx, cy, r, fill="#000000", stroke="none", width=1.0):
        self._push('<circle cx="%s" cy="%s" r="%s" fill="%s" stroke="%s" '
                   'stroke-width="%s"/>' % (fmt(cx), fmt(cy), fmt(r), fill,
                                            stroke, fmt(width)))

    def path(self, d, fill="none", stroke="#000000", width=1.5):
        self._push('<path d="%s" fill="%s" stroke="%s" stroke-width="%s"/>'
                   % (d, fill, stroke, fmt(width)))

    def marker(self, cx, cy, shape, size, fill):
        r = size
        if shape == "circle":
            self.circle(cx, cy, r * 0.6, fill=fill)
        elif shape == "square":
            self.rect(cx - r * 0.6, cy - r * 0.6, r * 1.2, r * 1.2, fill=fill)
        elif shape == "diamond":
            self.path("M %s %s L %s %s L %s %s L %s %s Z"
                      % (fmt(cx), fmt(cy - r), fmt(cx + r), fmt(cy),
                         fmt(cx), fmt(cy + r), fmt(cx - r), fmt(cy)), fill=fill)
        elif shape == "triangle":
            self.path("M %s %s L %s %s L %s %s Z"
                      % (fmt(cx), fmt(cy - r), fmt(cx + r), fmt(cy + r),
                         fmt(cx - r), fmt(cy + r)), fill=fill)
        elif shape == "inverted-triangle":
            self.path("M %s %s L %s %s L %s %s Z"
                      % (fmt(cx), fmt(cy + r), fmt(cx + r), fmt(cy - r),
                         fmt(cx - r), fmt(cy - r)), fill=fill)
        elif shape == "cross":
            self.line(cx - r, cy, cx + r, cy, stroke=fill, width=1.6)
            self.line(cx, cy - r, cx, cy + r, stroke=fill, width=1.6)
        elif shape == "plus":
            self.line(cx - r, cy - r, cx + r, cy + r, stroke=fill, width=1.6)
            self.line(cx - r, cy + r, cx + r, cy - r, stroke=fill, width=1.6)
        else:  # star fallback
            self.circle(cx, cy, r * 0.7, fill=fill)

    # -- axes -------------------------------------------------------------
    def draw_axes(self, xlabel=None, ylabel=None, xtick_labels=None,
                  ytick_labels=None, grid=True, xlog=False, ylog=False):
        p = self.plot
        xt = self.x_scale.ticks(6)
        yt = self.y_scale.ticks(6)
        # frame
        self.line(p["x"], p["y"], p["x"] + p["w"], p["y"], width=1.0)
        self.line(p["x"], p["y"] + p["h"], p["x"] + p["w"], p["y"] + p["h"], width=1.0)
        self.line(p["x"], p["y"], p["x"], p["y"] + p["h"], width=1.0)
        self.line(p["x"] + p["w"], p["y"], p["x"] + p["w"], p["y"] + p["h"], width=1.0)
        # x ticks
        for v in xt:
            px = self.x(v)
            self.line(px, p["y"] + p["h"], px, p["y"] + p["h"] + 5, width=1.0)
            if grid:
                self.line(px, p["y"], px, p["y"] + p["h"], stroke="#e0e0e0", width=0.7)
            label = xtick_labels.get(v, fmt(v)) if xtick_labels else fmt(v)
            self.text(px, p["y"] + p["h"] + 20, label, size=12, anchor="middle")
        # y ticks
        for v in yt:
            py = self.y(v)
            self.line(p["x"] - 5, py, p["x"], py, width=1.0)
            if grid:
                self.line(p["x"], py, p["x"] + p["w"], py, stroke="#e0e0e0", width=0.7)
            label = ytick_labels.get(v, fmt(v)) if ytick_labels else fmt(v)
            self.text(p["x"] - 8, py + 4, label, size=12, anchor="end")
        if xlabel:
            self.text(p["x"] + p["w"] / 2, self.view_h - 24, xlabel, size=14,
                      anchor="middle")
        if ylabel:
            self.rotated_text(16, p["y"] + p["h"] / 2, ylabel, size=14)

    def draw_axes_categorical(self, labels, xlabel=None, ylabel=None, grid=True,
                              ylog=False):
        """Frame + y ticks + category labels (no numeric x ticks)."""
        p = self.plot
        self.line(p["x"], p["y"], p["x"] + p["w"], p["y"], width=1.0)
        self.line(p["x"], p["y"] + p["h"], p["x"] + p["w"], p["y"] + p["h"], width=1.0)
        self.line(p["x"], p["y"], p["x"], p["y"] + p["h"], width=1.0)
        self.line(p["x"] + p["w"], p["y"], p["x"] + p["w"], p["y"] + p["h"], width=1.0)
        for v in self.y_scale.ticks(6):
            py = self.y(v)
            self.line(p["x"] - 5, py, p["x"], py, width=1.0)
            if grid:
                self.line(p["x"], py, p["x"] + p["w"], py, stroke="#e0e0e0", width=0.7)
            self.text(p["x"] - 8, py + 4, fmt(v), size=12, anchor="end")
        for i, lab in enumerate(labels):
            px = self.x(i)
            self.text(px, p["y"] + p["h"] + 20, str(lab), size=12, anchor="middle")
        if xlabel:
            self.text(p["x"] + p["w"] / 2, self.view_h - 24, xlabel, size=14,
                      anchor="middle")
        if ylabel:
            self.rotated_text(16, p["y"] + p["h"] / 2, ylabel, size=14)

    def draw_legend(self, entries, x=None, y=None):
        """entries: list of (label, color, marker_or_none)."""
        x = self.view_w - self.margin["right"] - 4 if x is None else x
        y = self.margin["top"] + 6 if y is None else y
        # right-align the legend block
        maxlen = max((len(str(e[0])) for e in entries), default=0)
        block_w = 18 + maxlen * 6.6
        bx = x - block_w
        self.rect(bx - 8, y - 6, block_w + 10, len(entries) * 22 + 8,
                  fill="#ffffff", stroke="#cccccc", width=0.8, rx=3)
        for i, (label, color, marker) in enumerate(entries):
            ly = y + i * 22
            if marker:
                self.marker(bx + 6, ly - 4, marker, 6, color)
            else:
                self.line(bx, ly - 4, bx + 12, ly - 4, stroke=color, width=3)
            self.text(bx + 20, ly, label, size=12, anchor="start")

    # -- render -----------------------------------------------------------
    def render(self):
        title_block = ""
        if self.title:
            title_block = ('<text x="%s" y="%s" font-family="%s" font-size="15" '
                           'text-anchor="middle" font-weight="bold">%s</text>'
                           % (fmt(self.view_w / 2), fmt(28), _FONT, escape(self.title)))
        body = "\n".join("  " + e for e in self.elements)
        return ('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<svg xmlns="%s" width="%smm" height="%smm" '
                'viewBox="0 0 %s %s">\n%s\n%s\n</svg>\n'
                % (_SVG_NS, fmt(self.width_mm, 6), fmt(self.height_mm, 6),
                   fmt(self.view_w), fmt(self.view_h), title_block, body))


# ---------------------------------------------------------------------------
# High-level chart builders
# ---------------------------------------------------------------------------
def bar_chart(categories, values, errors=None, error_kind="sd", title=None,
              xlabel=None, ylabel=None, color="#0072B2", ylog=False):
    """Categorical bar chart with optional error bars. Returns (svg, mapping)."""
    fig = Figure(title=title)
    vmin = min(values + [0])
    vmax = max(values)
    if errors:
        vmin = min(vmin, min(v - e for v, e in zip(values, errors)))
        vmax = max(vmax, max(v + e for v, e in zip(values, errors)))
    pad = (vmax - vmin) * 0.08 or 1.0
    if not ylog:
        vmin -= pad
        vmax += pad
    else:
        vmin = max(vmin, 1e-12)
    fig.set_scales(-0.5, len(categories) - 0.5, vmin, vmax, ylog=ylog)
    fig.draw_axes_categorical(categories, xlabel=xlabel, ylabel=ylabel,
                              grid=True, ylog=ylog)
    bw = fig.plot["w"] / len(categories) * 0.6
    mapping = []
    for i, (cat, v) in enumerate(zip(categories, values)):
        px = fig.x(i)
        py = fig.y(v)
        base = fig.y(0 if not ylog else vmin)
        h = abs(base - py)
        y_top = min(py, base)
        fig.rect(px - bw / 2, y_top, bw, h, fill=color)
        mapping.append({"category": cat, "value": v, "bar_height_px": round(h, 2)})
        if errors and errors[i] is not None:
            e = errors[i]
            top = fig.y(v + e)
            bot = fig.y(v - e)
            fig.line(px, top, px, bot, stroke="#000000", width=1.2)
            fig.line(px - bw * 0.25, top, px + bw * 0.25, top, width=1.2)
            fig.line(px - bw * 0.25, bot, px + bw * 0.25, bot, width=1.2)
            mapping[-1]["error_bar"] = {"kind": error_kind, "half_width": e}
    return fig.render(), mapping


def box_chart(groups, values, title=None, xlabel=None, ylabel=None, ylog=False,
              sig=None):
    """Box-and-whisker plot. groups[i] is the label, values[i] a list.

    ``sig`` optionally lists significance annotations as {"i": int, "j": int,
    "label": str} (e.g. "*"); a bracket and the label are drawn above the pair.
    """
    from vizstats import quartiles, iqr
    fig = Figure(title=title)
    flat = [v for g in values for v in g]
    vmin, vmax = min(flat), max(flat)
    pad = (vmax - vmin) * 0.08 or 1.0
    if not ylog:
        vmin -= pad
        vmax += pad
    else:
        vmin = max(vmin, 1e-12)
    fig.set_scales(-0.5, len(groups) - 0.5, vmin, vmax, ylog=ylog)
    fig.draw_axes_categorical(groups, xlabel=xlabel, ylabel=ylabel,
                              grid=True, ylog=ylog)
    bw = fig.plot["w"] / len(groups) * 0.4
    mapping = []
    for i, (label, g) in enumerate(zip(groups, values)):
        q1, q2, q3 = quartiles(g)
        iqr_ = q3 - q1
        lo_fence = q1 - 1.5 * iqr_
        hi_fence = q3 + 1.5 * iqr_
        whisker_lo = min([v for v in g if v >= lo_fence], default=q1)
        whisker_hi = max([v for v in g if v <= hi_fence], default=q3)
        outliers = [v for v in g if v < lo_fence or v > hi_fence]
        px = fig.x(i)
        # box
        fig.rect(px - bw / 2, fig.y(q3), bw, abs(fig.y(q1) - fig.y(q3)),
                 fill="#ffffff", stroke="#000000", width=1.2)
        # median line
        fig.line(px - bw / 2, fig.y(q2), px + bw / 2, fig.y(q2), width=2.0)
        # whiskers
        fig.line(px, fig.y(q3), px, fig.y(whisker_hi), width=1.2)
        fig.line(px, fig.y(q1), px, fig.y(whisker_lo), width=1.2)
        fig.line(px - bw / 4, fig.y(whisker_hi), px + bw / 4, fig.y(whisker_hi), width=1.2)
        fig.line(px - bw / 4, fig.y(whisker_lo), px + bw / 4, fig.y(whisker_lo), width=1.2)
        for o in outliers:
            fig.circle(px, fig.y(o), 3.2, fill="none", stroke="#000000", width=1.0)
        mapping.append({"group": label, "n": len(g), "median": q2, "q1": q1,
                        "q3": q3, "whisker_lo": whisker_lo, "whisker_hi": whisker_hi,
                        "outliers": outliers})
    if sig:
        # draw brackets above the data, stacking multiple brackets upwards
        levels = {}
        for ann in sig:
            i, j = ann["i"], ann["j"]
            key = tuple(sorted((i, j)))
            level = levels.get(key, 0)
            levels[key] = level + 1
            x1, x2 = fig.x(i), fig.x(j)
            top = fig.y(vmax) - (level + 1) * 18
            fig.line(x1, top, x1, top + 7, width=1.0)
            fig.line(x2, top, x2, top + 7, width=1.0)
            fig.line(x1, top, x2, top, width=1.0)
            fig.text((x1 + x2) / 2, top - 5, ann["label"], size=13, anchor="middle")
    return fig.render(), mapping


def scatter_chart(x, y, groups=None, title=None, xlabel=None, ylabel=None,
                  xlog=False, ylog=False):
    """Scatter plot; groups (optional) colours and shape-codes each series."""
    import palette
    fig = Figure(title=title)
    xmin, xmax = min(x), max(x)
    ymin, ymax = min(y), max(y)
    xpad = (xmax - xmin) * 0.05 or 1.0
    ypad = (ymax - ymin) * 0.05 or 1.0
    if not xlog:
        xmin -= xpad
        xmax += xpad
    if not ylog:
        ymin -= ypad
        ymax += ypad
    if xlog:
        xmin = max(xmin, 1e-12)
    if ylog:
        ymin = max(ymin, 1e-12)
    fig.set_scales(xmin, xmax, ymin, ymax, xlog=xlog, ylog=ylog)
    fig.draw_axes(xlabel=xlabel, ylabel=ylabel, grid=True, xlog=xlog, ylog=ylog)
    mapping = []
    if groups is None:
        cols = palette.palette(1)
        for xi, yi in zip(x, y):
            fig.marker(fig.x(xi), fig.y(yi), "circle", 5.5, cols[0]["color"])
            mapping.append({"x": xi, "y": yi, "series": None})
    else:
        uniq = sorted(set(groups), key=str)
        cols = palette.palette(len(uniq))
        lut = {g: cols[i] for i, g in enumerate(uniq)}
        for xi, yi, gi in zip(x, y, groups):
            c = lut[gi]
            fig.marker(fig.x(xi), fig.y(yi), c["marker"], 5.5, c["color"])
            mapping.append({"x": xi, "y": yi, "series": gi})
        fig.draw_legend([(str(g), lut[g]["color"], lut[g]["marker"]) for g in uniq])
    return fig.render(), mapping


def hist_chart(values, bins=None, title=None, xlabel=None, ylabel="count",
               color="#0072B2"):
    """Histogram of one continuous variable."""
    fig = Figure(title=title)
    if bins is None:
        bins = int(max(6, min(30, round(math.sqrt(len(values))))))
    vmin, vmax = min(values), max(values)
    span = vmax - vmin
    if span == 0:
        span = 1.0
    width = span / bins
    edges = [vmin + width * i for i in range(bins + 1)]
    counts = [0] * bins
    for v in values:
        idx = int((v - vmin) / width)
        if idx == bins:
            idx -= 1
        idx = max(0, min(bins - 1, idx))
        counts[idx] += 1
    fig.set_scales(vmin, vmax + width, 0, max(counts) * 1.1)
    fig.draw_axes(xlabel=xlabel, ylabel=ylabel, grid=False)
    mapping = []
    for i in range(bins):
        x0 = fig.x(edges[i])
        x1 = fig.x(edges[i + 1])
        h = fig.y(0) - fig.y(counts[i])
        fig.rect(x0, fig.y(counts[i]), x1 - x0, h, fill=color)
        mapping.append({"bin_start": edges[i], "bin_end": edges[i + 1],
                        "count": counts[i]})
    return fig.render(), mapping


def heatmap_chart(matrix, row_labels, col_labels, title=None, xlabel=None,
                  ylabel=None, vmin=-1.0, vmax=1.0):
    """Correlation-style heatmap with a diverging colour scale and colorbar."""
    fig = Figure(width_mm=120.0, title=title)
    n = len(matrix)
    p = fig.plot
    cell = min(p["w"], p["h"]) / n
    # centre the grid
    gx = p["x"] + (p["w"] - cell * n) / 2
    gy = p["y"] + (p["h"] - cell * n) / 2
    mapping = []
    for i in range(n):
        for j in range(n):
            v = matrix[i][j]
            t = (v - vmin) / (vmax - vmin) if vmax != vmin else 0.5
            t = max(0.0, min(1.0, t))
            color = _diverging(t)
            fig.rect(gx + j * cell, gy + i * cell, cell, cell, fill=color)
            fig.text(gx + j * cell + cell / 2, gy + i * cell + cell / 2 + 4,
                     fmt(v, 2), size=11, anchor="middle",
                     fill="#000000" if 0.25 < t < 0.75 else "#ffffff")
            mapping.append({"row": row_labels[i], "col": col_labels[j], "value": v})
    for i, lab in enumerate(row_labels):
        fig.text(gx - 6, gy + i * cell + cell / 2 + 4, str(lab), size=11,
                 anchor="end")
        fig.text(gx + n * cell + 6, gy + i * cell + cell / 2 + 4, str(lab),
                 size=11, anchor="start")
    for j, lab in enumerate(col_labels):
        fig.text(gx + j * cell + cell / 2, gy - 8, str(lab), size=11,
                 anchor="middle")
    # colorbar
    cb_x = fig.view_w - fig.margin["right"] + 4
    cb_y = gy
    cb_h = cell * n
    cb_w = 10
    for k in range(60):
        t = k / 59.0
        c = _diverging(t)
        yy = cb_y + cb_h - (k + 1) * cb_h / 60
        fig.rect(cb_x, yy, cb_w, cb_h / 60 + 1, fill=c)
    fig.text(cb_x + cb_w / 2, cb_y - 8, fmt(vmax, 2), size=11, anchor="middle")
    fig.text(cb_x + cb_w / 2, cb_y + cb_h + 14, fmt(vmin, 2), size=11, anchor="middle")
    return fig.render(), mapping


def line_chart(x, y, title=None, xlabel=None, ylabel=None, color="#0072B2",
               ylog=False):
    """Line chart for time series / ordered trend (points connected in order)."""
    fig = Figure(title=title)
    xmin, xmax = min(x), max(x)
    ymin, ymax = min(y), max(y)
    xpad = (xmax - xmin) * 0.05 or 1.0
    ypad = (ymax - ymin) * 0.08 or 1.0
    xmin -= xpad
    xmax += xpad
    if not ylog:
        ymin -= ypad
        ymax += ypad
    else:
        ymin = max(ymin, 1e-12)
    fig.set_scales(xmin, xmax, ymin, ymax, ylog=ylog)
    fig.draw_axes(xlabel=xlabel, ylabel=ylabel, grid=True, ylog=ylog)
    pts = [(fig.x(xi), fig.y(yi)) for xi, yi in zip(x, y)]
    d = "M " + " L ".join("%s %s" % (fmt(px), fmt(py)) for px, py in pts)
    fig.path(d, fill="none", stroke=color, width=1.8)
    for xi, yi in zip(x, y):
        fig.circle(fig.x(xi), fig.y(yi), 2.8, fill=color)
    return fig.render(), [{"x": xi, "y": yi} for xi, yi in zip(x, y)]


def _diverging(t):
    """Blue -> white -> red diverging map (colour-blind-safe end points)."""
    if t < 0.5:
        f = t / 0.5
        return _lerp_color((36, 85, 165), (255, 255, 255), f)
    f = (t - 0.5) / 0.5
    return _lerp_color((255, 255, 255), (196, 78, 82), f)


def _lerp_color(a, b, f):
    f = max(0.0, min(1.0, f))
    r = int(a[0] + (b[0] - a[0]) * f)
    g = int(a[1] + (b[1] - a[1]) * f)
    bl = int(a[2] + (b[2] - a[2]) * f)
    return "#%02x%02x%02x" % (r, g, bl)
