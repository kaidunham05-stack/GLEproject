"""
Render report figures as PNG bytes with matplotlib (non-interactive Agg backend).

Figures rely on line style, markers and labels rather than color alone, so they
remain legible when the report is printed in black and white.
"""

from io import BytesIO
from math import floor, log10

import matplotlib

matplotlib.use("Agg")

from matplotlib import pyplot
from matplotlib.patches import FancyArrow, Polygon, Rectangle
from matplotlib.ticker import FormatStrFormatter, NullFormatter
import numpy
from PIL import Image

from .units import METERS_PER_FOOT, crs_units_to_meters


LINE_STYLES = ["-", "--", "-.", ":", (0, (5, 1, 1, 1, 1, 1)), (0, (1, 1))]
MARKERS = ["o", "s", "^", "D", "v", "x"]
FIGURE_DPI = 200


def figure_png(figure):

    buffer = BytesIO()

    try:

        figure.savefig(buffer, format="png", dpi=FIGURE_DPI, bbox_inches="tight")

    finally:

        pyplot.close(figure)

    return buffer.getvalue()


def nice_length(target):
    """
    Round a scale-bar length down to 1, 2 or 5 × 10^k.
    """

    if target <= 0: return 1.0

    exponent = floor(log10(target))
    base = 10 ** exponent

    for multiple in (5, 2, 1):

        if multiple * base <= target: return multiple * base

    return base


def draw_scale_bar(axes, extent, map_units_to_meters, unit_system):

    west, south, east, north = extent
    width_meters = (east - west) * map_units_to_meters
    display_per_meter = 1 / METERS_PER_FOOT if unit_system == "US" else 1.0
    label_unit = "ft" if unit_system == "US" else "m"
    bar_display = nice_length(width_meters * display_per_meter / 4)
    bar_map_units = bar_display / display_per_meter / map_units_to_meters
    height = north - south
    left = west + (east - west) * 0.05
    bottom = south + height * 0.05
    bar_height = height * 0.012
    half = bar_map_units / 2
    axes.add_patch(Rectangle((left - (east - west) * 0.015, bottom - height * 0.02), bar_map_units + (east - west) * 0.03, height * 0.075, facecolor="white", edgecolor="black", linewidth=0.6, alpha=0.85, zorder=5))
    axes.add_patch(Rectangle((left, bottom), half, bar_height, facecolor="black", edgecolor="black", zorder=6))
    axes.add_patch(Rectangle((left + half, bottom), half, bar_height, facecolor="white", edgecolor="black", zorder=6))
    label_y = bottom + bar_height * 1.6
    axes.text(left, label_y, "0", ha="left", va="bottom", fontsize=7, zorder=7)
    axes.text(left + bar_map_units, label_y, f"{bar_display:g} {label_unit}", ha="right", va="bottom", fontsize=7, zorder=7)


def draw_north_arrow(axes, extent):

    west, south, east, north = extent
    width = east - west
    height = north - south
    x = east - width * 0.07
    y = north - height * 0.22
    arrow_length = height * 0.12
    axes.add_patch(FancyArrow(x, y, 0, arrow_length, width=width * 0.012, head_width=width * 0.04, head_length=height * 0.05, length_includes_head=True, facecolor="black", edgecolor="white", linewidth=0.8, zorder=7))
    axes.text(x, y + arrow_length + height * 0.015, "N", ha="center", va="bottom", fontsize=10, fontweight="bold", zorder=7, bbox={"facecolor": "white", "edgecolor": "none", "pad": 1, "alpha": 0.85})


def polygon_extent(polygon, outlet):

    xs = [point[0] for point in polygon]
    ys = [point[1] for point in polygon]

    if outlet:

        xs.append(outlet[0])
        ys.append(outlet[1])

    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    padding = span * 0.3

    return [min(xs) - padding, min(ys) - padding, max(xs) + padding, max(ys) + padding]


def location_map(polygon, outlet, map_image, map_extent, crs_units, unit_system, crs_text):
    """
    Aerial imagery with the watershed boundary, culvert marker, scale bar, north arrow and legend.

    ``polygon``/``outlet``/``map_extent`` are in the projected map CRS. ``map_image``
    is the PNG of the on-screen map (or None), covering ``map_extent``.
    """

    has_polygon = bool(polygon and len(polygon) >= 3)
    image_extent = list(map_extent) if map_extent else None
    # Frame the watershed when there is one; the browser view may be much larger.
    extent = polygon_extent(polygon, outlet) if has_polygon else image_extent

    if extent is None: return None

    figure, axes = pyplot.subplots(figsize=(7.0, 5.2))
    west, south, east, north = extent

    if map_image and image_extent:

        with Image.open(BytesIO(map_image)) as picture:

            pixels = numpy.asarray(picture.convert("RGB"))

        image_west, image_south, image_east, image_north = image_extent
        axes.imshow(pixels, extent=[image_west, image_east, image_south, image_north], origin="upper", interpolation="bilinear", zorder=1)

    else:

        axes.set_facecolor("#f2f2f2")
        axes.text(0.5, 0.97, "No imagery captured", transform=axes.transAxes, ha="center", va="top", fontsize=8, color="#444444")

    handles = []

    if has_polygon:

        halo = Polygon(polygon, closed=True, fill=False, edgecolor="white", linewidth=4.0, zorder=3)
        boundary = Polygon(polygon, closed=True, fill=False, edgecolor="black", linewidth=1.8, linestyle="--", zorder=4, label="Watershed boundary")
        axes.add_patch(halo)
        axes.add_patch(boundary)
        handles.append(boundary)

    if outlet:

        marker = axes.plot(outlet[0], outlet[1], marker="^", markersize=11, markerfacecolor="white", markeredgecolor="black", markeredgewidth=1.6, linestyle="none", zorder=6, label="Culvert / outlet")[0]
        handles.append(marker)

    axes.set_xlim(west, east)
    axes.set_ylim(south, north)
    axes.set_aspect("equal")
    axes.tick_params(labelsize=6)
    axes.ticklabel_format(useOffset=False, style="plain")
    axes.set_xlabel(f"X ({crs_text})", fontsize=7)
    axes.set_ylabel(f"Y ({crs_text})", fontsize=7)

    try:

        map_units_to_meters = crs_units_to_meters(crs_units)

    except ValueError:

        map_units_to_meters = None

    if map_units_to_meters: draw_scale_bar(axes, extent, map_units_to_meters, unit_system)

    draw_north_arrow(axes, extent)

    if handles: axes.legend(handles=handles, loc="upper left", fontsize=7, framealpha=0.9, edgecolor="black")

    return figure_png(figure)


def idf_chart(idf, design_duration, design_intensity, design_period, intensity_units):
    """
    Log–log IDF curves with the design point (Tc, i) marked.
    """

    figure, axes = pyplot.subplots(figsize=(6.5, 4.0))

    if idf:

        for index, curve in enumerate(idf["curves"]):

            durations = [point[0] for point in curve["points"]]
            intensities = [point[1] for point in curve["points"]]
            selected = abs(curve["returnPeriod"] - design_period) < 1e-9
            style = LINE_STYLES[index % len(LINE_STYLES)]
            marker = MARKERS[index % len(MARKERS)]
            line_width = 2.2 if selected else 1.0
            label = f"{curve['returnPeriod']:g}-yr" + (" (design)" if selected else "")
            axes.plot(durations, intensities, linestyle=style, marker=marker, markersize=3, linewidth=line_width, color="black", label=label)

    axes.plot([design_duration], [design_intensity], marker="*", markersize=14, markerfacecolor="white", markeredgecolor="black", linestyle="none", zorder=5, label="Design point")
    annotation = f"Tc = {design_duration:.1f} min\ni = {design_intensity:.2f} {intensity_units}"
    axes.annotate(annotation, (design_duration, design_intensity), xytext=(12, 12), textcoords="offset points", fontsize=8, bbox={"facecolor": "white", "edgecolor": "black", "linewidth": 0.6}, arrowprops={"arrowstyle": "-", "linewidth": 0.6})
    axes.set_xscale("log")
    axes.set_yscale("log")
    axes.set_xlabel("Duration (min)", fontsize=8)
    axes.set_ylabel(f"Rainfall intensity ({intensity_units})", fontsize=8)
    plain_numbers = FormatStrFormatter("%g")

    for axis in (axes.xaxis, axes.yaxis):

        axis.set_major_formatter(plain_numbers)
        axis.set_minor_formatter(NullFormatter())

    axes.grid(True, which="both", linewidth=0.3, color="#999999")
    axes.tick_params(labelsize=7)
    axes.legend(fontsize=7, ncol=2, framealpha=0.95, edgecolor="black")
    title = "Intensity–duration–frequency curves" if idf else "Design rainfall (entered manually)"
    axes.set_title(title, fontsize=9)

    return figure_png(figure)
