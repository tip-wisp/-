# Chart selection, encoding and publication rules

The skill's full rule set. Every rule is enforced by `scripts/charts.py` or
`scripts/svg.py`, or asserted in `tests/run_checks.py`; nothing here is a claim
the code does not execute.

## 1. The failure modes this skill prevents

| # | Failure mode | Rule enforced | Where |
|---|---|---|---|
| 1 | Pie chart for unordered categories | unordered categorical comparison uses bar/box, never pie | `charts.plan`, `chart-rules.md` §2 |
| 2 | Time series drawn as side-by-side bars | ordered/time data uses a line chart | `svg.line_chart` |
| 3 | Truncated (non-zero) baseline | bar/box y-axis starts at zero; log axis only when declared and data > 0 | `svg.bar_chart`, `Figure.set_scales` |
| 4 | Log axis used as linear | log scale only when requested and every value > 0; otherwise linear | `_Scale` |
| 5 | Colour that fails under colour-blindness / greyscale | Okabe-Ito palette + greyscale lightness + marker shapes | `palette.py` |
| 6 | Too many categories crammed into one panel | a factor is compared as categories only up to a bounded set; panels are labelled | `charts.plan` |
| 7 | Missing units / legend / error-bar definition | every axis carries its unit; captions state the error-bar kind (SD/SEM/CI) | `charts._box_caption`, `Figure.draw_axes` |
| 8 | Resolution / font / size not publication-ready | vector SVG at single-column 89 mm; generic embedded font; no bitmap | `Figure.render` |
| 9 | Unreproducible across machines | pure standard library, deterministic SVG, input SHA-256 recorded | `plot_case`, `engine` |

## 2. Chart selection decision table

| Data | Purpose | Use | Avoid |
|---|---|---|---|
| 1 continuous | distribution | histogram | pie chart, 3D |
| continuous × categorical (2..k) | comparison | box plot (median + quartiles + outliers) or bar with error bars | pie chart |
| 2 continuous | relationship | scatter plot (points, not smoothed line) | connected line unless ordered |
| ordered / time series | trend | line chart | side-by-side bars |
| many continuous | correlation structure | correlation heatmap (diverging scale) | overplotted scatter matrix without care |
| 2 categorical | composition / association | stacked or grouped bar | pie chart (angle is hard to read) |

The plan is data-driven: categorical factors drive box plots, two continuous
fields drive a scatter, three or more drive a correlation heatmap, and a
histogram shows the first continuous field's distribution.

## 3. Encoding rules

- Position and length carry the primary comparison; colour and shape are used
  only to distinguish series, never to carry a lone dimension.
- Never encode magnitude with angle (pie) or area (bubble without a legend).
- Distinct series are separated by colour **and** marker shape so greyscale and
  colour-blind readers can still tell them apart (`palette.py`).
- The x-axis is categorical for box/bar charts: category labels, no numeric
  ticks. The y-axis starts at zero unless a log scale is declared.

## 4. Annotation and caption rules

- Axis labels always carry the unit when the dictionary declares one.
- Error bars state their definition: SD (variability), SEM (precision of the
  mean) or CI (inference); the caption repeats it.
- Significance markers use *, **, ***, ns computed by an actual test (Welch t,
  with a Mann-Whitney fallback for non-normal groups), Holm-corrected for
  multiple pairs — never a hand-placed asterisk.
- A caption is standalone: what is plotted, the sample sizes, the units, the
  error-bar definition and the statistical method.

## 5. Publication export rules

- Output is vector SVG (lossless), declared at single-column width 89 mm.
- Fonts are referenced generically (Helvetica/Arial/sans-serif), so no font
  file is required and text cannot be replaced by a missing-font fallback.
- Minimum font size 11 pt, gridlines light, panel labels a, b, c… in order.

## 6. Reproducibility and verification

- Rendering is deterministic: no randomness anywhere; the input SHA-256 is
  recorded in `result.json`.
- `figure_manifest.json` maps every plotted element (box quartiles, scatter
  points, bin counts, matrix cells) back to its source value.
- `consistency.py` recomputes those numbers from the source table and compares;
  a mismatch downgrades the run to `partial` and names the figure.
