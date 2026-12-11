"""
Render report figures as PNG bytes with matplotlib (non-interactive Agg backend).

Figures rely on line style, markers and labels rather than color alone, so they
remain legible when the report is printed in black and white.
"""

from io import BytesIO
from math import atan2, degrees, floor, hypot, log10

import matplotlib

matplotlib.use("Agg")

from matplotlib import pyplot
from matplotlib.patches import FancyArrow, Patch, PathPatch, Polygon, Rectangle
from matplotlib.path import Path
from matplotlib.ticker import FormatStrFormatter, NullFormatter
import numpy
from PIL import Image

from .geometry import site_extent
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


def edge_label_angle(start, end):
    """
    Text rotation along an edge, kept upright (between −90° and 90°).
    """

    angle = degrees(atan2(end[1] - start[1], end[0] - start[0]))

    if angle > 90: angle -= 180

    if angle < -90: angle += 180

    return angle


def label_position(start, end, outlet):
    """
    Edge midpoint, or a quarter of the way along the edge when the culvert marker sits on the midpoint.
    """

    point = lambda fraction: (start[0] + (end[0] - start[0]) * fraction, start[1] + (end[1] - start[1]) * fraction)
    midpoint = point(0.5)

    if not outlet: return midpoint

    length = hypot(end[0] - start[0], end[1] - start[1])

    if hypot(outlet[0] - midpoint[0], outlet[1] - midpoint[1]) > 0.15 * length: return midpoint

    return max((point(0.25), point(0.75)), key=lambda candidate: hypot(outlet[0] - candidate[0], outlet[1] - candidate[1]))


def draw_dimensions(axes, polygon, map_units_to_meters, unit_system, area_text, outlet=None):
    """
    Label each boundary edge with its length and the polygon with its area.
    """

    display_per_meter = 1 / METERS_PER_FOOT if unit_system == "US" else 1.0
    label_unit = "ft" if unit_system == "US" else "m"
    label_box = {"facecolor": "white", "edgecolor": "black", "linewidth": 0.4, "pad": 1.2, "alpha": 0.9}
    count = len(polygon)

    for index in range(count):

        start = polygon[index]
        end = polygon[(index + 1) % count]
        length_meters = hypot(end[0] - start[0], end[1] - start[1]) * map_units_to_meters
        midpoint = label_position(start, end, outlet)
        label = f"{length_meters * display_per_meter:,.0f} {label_unit}"
        axes.text(*midpoint, label, rotation=edge_label_angle(start, end), rotation_mode="anchor", ha="center", va="center", fontsize=6.5, zorder=8, bbox=label_box)

    for index, (x, y) in enumerate(polygon, start=1):

        axes.plot(x, y, marker="o", markersize=4, markerfacecolor="white", markeredgecolor="black", markeredgewidth=0.8, zorder=7)
        axes.annotate(str(index), (x, y), xytext=(4, 4), textcoords="offset points", fontsize=6, zorder=8)

    if area_text:

        centroid_x = sum(point[0] for point in polygon) / count
        centroid_y = sum(point[1] for point in polygon) / count
        axes.text(centroid_x, centroid_y, area_text, ha="center", va="center", fontsize=8.5, fontweight="bold", zorder=8, bbox={"facecolor": "white", "edgecolor": "black", "linewidth": 0.8, "pad": 3, "alpha": 0.92})


def location_map(polygon, outlet, map_image, map_extent, crs_units, unit_system, crs_text, area_text=None, breakdown_text=None, flow_paths=None, flow_path_label="Flow path", culvert_text=None):
    """
    Imagery of the measured area with the watershed boundary, edge lengths, area,
    culvert marker, scale bar, north arrow and legend.

    ``polygon``/``outlet``/``map_extent`` are in the projected map CRS. ``map_image``
    is a PNG covering ``map_extent``: imagery rendered for the site, or the
    browser's view when no catalog image covers it.
    """

    has_polygon = bool(polygon and len(polygon) >= 3)
    image_extent = list(map_extent) if map_extent else None
    # Frame the watershed when there is one; a browser view may be much larger.
    extent = site_extent(polygon, outlet) if has_polygon else image_extent

    if extent is None: return None

    figure, axes = pyplot.subplots(figsize=(7.0, 6.0))
    west, south, east, north = extent

    if map_image and image_extent:

        with Image.open(BytesIO(map_image)) as picture:

            pixels = numpy.asarray(picture.convert("RGB"))

        image_west, image_south, image_east, image_north = image_extent
        axes.imshow(pixels, extent=[image_west, image_east, image_south, image_north], origin="upper", interpolation="bilinear", zorder=1)

    else:

        axes.set_facecolor("#f2f2f2")
        axes.text(0.5, 0.97, "No imagery covers this area", transform=axes.transAxes, ha="center", va="top", fontsize=8, color="#444444")

    try:

        map_units_to_meters = crs_units_to_meters(crs_units)

    except ValueError:

        map_units_to_meters = None

    handles = []

    if has_polygon:

        # Same light green as the Measure → Area tool, so the report matches the screen.
        highlight = Polygon(polygon, closed=True, facecolor=(155 / 255, 220 / 255, 135 / 255, 0.38), edgecolor="none", zorder=2)
        halo = Polygon(polygon, closed=True, fill=False, edgecolor="white", linewidth=4.0, zorder=3)
        axes.add_patch(highlight)
        boundary = Polygon(polygon, closed=True, fill=False, edgecolor="black", linewidth=1.8, linestyle="--", zorder=4, label="Measured drainage area")
        axes.add_patch(halo)
        axes.add_patch(boundary)
        handles.append(boundary)

        if map_units_to_meters: draw_dimensions(axes, polygon, map_units_to_meters, unit_system, area_text, outlet)

    for index, line in enumerate(flow_paths or []):

        xs = [point[0] for point in line["path"]]
        ys = [point[1] for point in line["path"]]
        axes.plot(xs, ys, color="white", linewidth=4.2, solid_capstyle="round", zorder=5)
        drawn = axes.plot(xs, ys, color="#1f4e9c", linewidth=2.0, solid_capstyle="round", zorder=6, label=flow_path_label)[0]
        axes.annotate("", xy=(xs[-1], ys[-1]), xytext=(xs[-2], ys[-2]), arrowprops={"arrowstyle": "-|>", "color": "#1f4e9c", "linewidth": 2.0, "mutation_scale": 14}, zorder=6)

        if index == 0: handles.append(drawn)

    if outlet:

        marker = axes.plot(outlet[0], outlet[1], marker="^", markersize=11, markerfacecolor="white", markeredgecolor="black", markeredgewidth=1.6, linestyle="none", zorder=9, label="Culvert / outlet")[0]
        handles.append(marker)

        if culvert_text: axes.annotate(culvert_text, (outlet[0], outlet[1]), xytext=(14, -14), textcoords="offset points", ha="left", va="top", fontsize=7.5, fontweight="bold", zorder=11, bbox={"facecolor": "white", "edgecolor": "black", "linewidth": 0.8, "pad": 2.5, "alpha": 0.95}, arrowprops={"arrowstyle": "-", "linewidth": 0.8, "color": "black"})

    axes.set_xlim(west, east)
    axes.set_ylim(south, north)
    axes.set_aspect("equal")
    axes.tick_params(labelsize=6)
    axes.ticklabel_format(useOffset=False, style="plain")
    axes.set_xlabel(f"X ({crs_text})", fontsize=7)
    axes.set_ylabel(f"Y ({crs_text})", fontsize=7)

    if map_units_to_meters: draw_scale_bar(axes, extent, map_units_to_meters, unit_system)

    draw_north_arrow(axes, extent)

    if handles: axes.legend(handles=handles, loc="upper left", fontsize=7, framealpha=0.9, edgecolor="black")

    if breakdown_text:

        axes.text(0.985, 0.015, breakdown_text, transform=axes.transAxes, ha="right", va="bottom", multialignment="left", fontsize=6.5, family="monospace", zorder=10, bbox={"facecolor": "white", "edgecolor": "black", "linewidth": 0.6, "pad": 3, "alpha": 0.92})

    return figure_png(figure)


def ring_path(rings):
    """
    One matplotlib path for a polygon with holes (even–odd fill).
    """

    vertices = []
    codes = []

    for ring in rings:

        if len(ring) < 3: continue

        vertices.extend([*ring, ring[0]])
        codes.extend([Path.MOVETO, *[Path.LINETO] * (len(ring) - 1), Path.CLOSEPOLY])

    return Path(vertices, codes) if vertices else None


def land_cover_map(polygon, land_cover, map_image, map_extent, crs_text):
    """
    Imagery with the land cover polygons in their fixed colors, the drainage area outline and a legend.

    Hatching is added per land cover so the map stays readable in black and white.
    """

    if not polygon or not land_cover or not land_cover.get("polygons"): return None

    extent = site_extent(polygon, None, padding=0.08)
    west, south, east, north = extent
    figure, axes = pyplot.subplots(figsize=(7.0, 6.0))

    if map_image and map_extent:

        with Image.open(BytesIO(map_image)) as picture:

            pixels = numpy.asarray(picture.convert("L"))

        image_west, image_south, image_east, image_north = map_extent
        axes.imshow(pixels, cmap="gray", extent=[image_west, image_east, image_south, image_north], origin="upper", interpolation="bilinear", zorder=1, alpha=0.7)

    names = list(dict.fromkeys(item["landCover"] for item in land_cover["polygons"]))
    hatches = ["", "///", "...", "xx", "\\\\", "++", "oo", "--"]
    legend = []

    for index, name in enumerate(names):

        color = next(item["color"] for item in land_cover["polygons"] if item["landCover"] == name)
        hatch = hatches[index % len(hatches)]

        for item in land_cover["polygons"]:

            if item["landCover"] != name: continue

            path = ring_path(item["rings"])

            if path is None: continue

            axes.add_patch(PathPatch(path, facecolor=color, edgecolor="white", linewidth=0.3, alpha=0.8, hatch=hatch, zorder=2))

        legend.append(Patch(facecolor=color, edgecolor="black", hatch=hatch, label=name or "Unassigned"))

    boundary = Polygon(polygon, closed=True, fill=False, edgecolor="black", linewidth=1.6, linestyle="--", zorder=4)
    axes.add_patch(boundary)
    legend.append(Patch(facecolor="none", edgecolor="black", linestyle="--", label="Drainage area"))
    axes.set_xlim(west, east)
    axes.set_ylim(south, north)
    axes.set_aspect("equal")
    axes.tick_params(labelsize=6)
    axes.ticklabel_format(useOffset=False, style="plain")
    axes.set_xlabel(f"X ({crs_text})", fontsize=7)
    axes.set_ylabel(f"Y ({crs_text})", fontsize=7)
    draw_north_arrow(axes, extent)
    axes.legend(handles=legend, loc="upper center", bbox_to_anchor=(0.5, -0.1), ncol=2, fontsize=7, framealpha=1, edgecolor="black")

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


def rating_curve(culvert, design_flow, units):
    """
    Headwater elevation against total flow, with the road and design point marked.
    """

    figure, axes = pyplot.subplots(figsize=(6.5, 3.8))
    flows = [point["Q"] for point in culvert["curve"]]
    inlet = [point["inlet"] for point in culvert["curve"]]
    outlet = [point["outlet"] for point in culvert["curve"]]
    axes.plot(flows, inlet, color="black", linewidth=1.2, linestyle="--", label="Inlet control")
    axes.plot(flows, outlet, color="black", linewidth=1.2, linestyle=":", label="Outlet control")
    axes.plot(flows, [max(pair) for pair in zip(inlet, outlet)], color="black", linewidth=2.2, alpha=0.45, label="Controlling headwater")
    axes.axhline(culvert["roadElevation"], color="black", linewidth=1.0, linestyle="-.", label="Road low point")

    if culvert["shoulderElevation"] is not None: axes.axhline(culvert["shoulderElevation"], color="black", linewidth=0.8, linestyle=(0, (8, 3)), label="Subgrade shoulder")

    axes.plot([design_flow], [culvert["selected"]["hwElevation"]], marker="*", markersize=14, markerfacecolor="white", markeredgecolor="black", linestyle="none", zorder=5, label="Design storm")
    known_checks = [check for check in culvert["checks"] if check["Q"] is not None]

    for marker, check in zip(MARKERS, known_checks):

        axes.plot([check["Q"]], [check["hwElevation"]], marker=marker, markersize=6, markerfacecolor="white", markeredgecolor="black", linestyle="none", zorder=5, label=f'{check["returnPeriod"]:g}-yr check storm')

    axes.set_xlim(left=0)
    axes.set_xlabel(f'Total flow ({units["flow"]})', fontsize=8)
    axes.set_ylabel(f'Headwater elevation ({units["length"]})', fontsize=8)
    axes.ticklabel_format(useOffset=False, style="plain")
    axes.grid(True, linewidth=0.3, color="#999999")
    axes.tick_params(labelsize=7)
    axes.legend(fontsize=7, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.16), framealpha=0.95, edgecolor="black")
    axes.set_title(f'Rating curve – {culvert["label"]}', fontsize=9)

    return figure_png(figure)


def culvert_profile(culvert, units):
    """
    Side view of the barrel, road and design headwater (vertical scale exaggerated).
    """

    figure, axes = pyplot.subplots(figsize=(6.5, 3.2))
    selected = culvert["selected"]
    length = culvert["length"]
    rise = selected["rise"]
    inlet = culvert["inletInvert"]
    outlet = culvert["outletInvert"]
    road = culvert["roadElevation"]
    headwater = selected["hwElevation"]
    tailwater = outlet + culvert["tailwater"]
    margin = length * 0.35

    def label(x, y, text, offset, **alignment):

        axes.annotate(text, (x, y), xytext=(0, offset), textcoords="offset points", fontsize=7, **alignment)

    embankment = [(0, inlet), (0, inlet + rise), (length * 0.3, road), (length * 0.7, road), (length, outlet + rise), (length, outlet)]
    axes.add_patch(Polygon(embankment, closed=True, facecolor="#e6e6e6", edgecolor="black", linewidth=1.0, zorder=1))
    axes.add_patch(Polygon([(0, inlet), (0, inlet + rise), (length, outlet + rise), (length, outlet)], closed=True, facecolor="white", edgecolor="black", linewidth=1.6, zorder=2))
    axes.plot([-margin, 0], [inlet, inlet], color="black", linewidth=1.2)
    axes.plot([length, length + margin], [outlet, outlet], color="black", linewidth=1.2)
    axes.plot([-margin, 0], [headwater, headwater], color="black", linewidth=1.4, linestyle="--")
    label(-margin * 0.97, headwater, f"Headwater {headwater:,.2f}", 4, va="bottom")
    label(-margin * 0.97, inlet, f"Inlet invert {inlet:,.2f}", -4, va="top")
    label(length + margin * 0.97, outlet, f"Outlet invert {outlet:,.2f}", -4, va="top", ha="right")
    label(length / 2, road, f"Road low point {road:,.2f}", 4, va="bottom", ha="center")
    axes.text(length / 2, (inlet + outlet + rise) / 2, f'{culvert["label"]}, {length:,.0f} {units["length"]} at {culvert["slope"] * 100:.2f}%', fontsize=7, va="center", ha="center", zorder=3)

    if culvert["tailwater"] > 0:

        axes.plot([length, length + margin], [tailwater, tailwater], color="black", linewidth=1.4, linestyle=":")
        label(length + margin * 0.97, tailwater, f"Tailwater {tailwater:,.2f}", 4, va="bottom", ha="right")

    lowest = min(inlet, outlet)
    highest = max(road, headwater, tailwater)
    padding = (highest - lowest) * 0.18
    axes.set_xlim(-margin, length + margin)
    axes.set_ylim(lowest - padding, highest + padding)
    axes.ticklabel_format(useOffset=False, style="plain")
    axes.tick_params(labelsize=7)
    axes.set_xlabel(f'Distance from inlet ({units["length"]})', fontsize=8)
    axes.set_ylabel(f'Elevation ({units["length"]})', fontsize=8)
    axes.set_title("Culvert profile (not to scale)", fontsize=9)

    return figure_png(figure)
