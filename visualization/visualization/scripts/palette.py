"""Colour-blind-safe and greyscale-distinguishable palettes.

The default palette is Okabe-Ito (Tol's colour-blind-safe scheme); every colour
is also assigned a greyscale lightness and, for scatter plots, a marker shape so
the figure stays readable when printed in black and white.
"""

# Okabe-Ito colour-blind-safe palette (RGB hex).
OKABE_ITO = [
    "#0072B2",  # blue
    "#E69F00",  # orange
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#D55E00",  # vermilion
    "#56B4E9",  # sky blue
    "#F0E442",  # yellow
    "#000000",  # black
]

# Distinct greyscale lightness values, one per Okabe-Ito colour, ordered so
# that neighbouring categories differ by at least ~10 lightness units when the
# figure is converted to greyscale (perceived luma, Rec. 709 weights).
_GRAY_LEVELS = [90, 155, 115, 180, 140, 205, 60, 30]

# Marker shapes for scatter plots: shape is a second channel so colour-blind
# and greyscale readers can separate series without colour alone.
MARKERS = ["circle", "square", "diamond", "triangle", "inverted-triangle",
           "cross", "plus", "star"]


def palette(n):
    """Return n (colour, greyscale_hex, marker) triples, cycling if n > 8."""
    out = []
    for i in range(n):
        c = OKABE_ITO[i % len(OKABE_ITO)]
        g = _GRAY_LEVELS[i % len(_GRAY_LEVELS)]
        gray = "#%02x%02x%02x" % (g, g, g)
        marker = MARKERS[i % len(MARKERS)]
        out.append({"color": c, "gray": gray, "marker": marker})
    return out
