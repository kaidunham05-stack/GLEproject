"""
Write the self-contained culvert design PDF report (Outputs.md §3).

Every figure is embedded as an image, and every input, assumption and warning
needed to reproduce the calculation is printed, so the PDF can be read without
the tool or its data files.
"""

import csv
from datetime import datetime
from io import BytesIO
import json
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PillowImage
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .figures import idf_chart, location_map
from .geometry import to_wgs84
from .project import output_folder, safe_file_stem
from .units import CUBIC_METERS_PER_CUBIC_FOOT, MILLIMETERS_PER_INCH, SQUARE_METERS_PER_ACRE


FONT = "ReportSans"
BOLD_FONT = "ReportSans-Bold"
LIMITATION = "This is a design support calculation, not a stamped or final design. The tool provides preliminary sizing for educational and planning purposes. Final design must be reviewed and sealed by a licensed professional engineer and must satisfy the governing agency's drainage criteria. Results are only as accurate as the input data resolution."
REFERENCES = [
    "Federal Highway Administration (2009, rev. 2013). Urban Drainage Design Manual, Hydraulic Engineering Circular No. 22, 3rd ed. (HEC-22), FHWA-NHI-10-009. Rational Method (§3.2.1), runoff coefficients (Table 3-1) and frequency factors (Table 3-2).",
    "USDA Natural Resources Conservation Service (1986). Urban Hydrology for Small Watersheds, Technical Release 55 (TR-55), 2nd ed. Time of concentration (Chapter 3, Table 3-1, Figure 3-1, Appendix F).",
    "USDA NRCS (2010). National Engineering Handbook Part 630, Chapter 15: Time of Concentration.",
    "NOAA National Weather Service. NOAA Atlas 14 Precipitation-Frequency Atlas of the United States; Precipitation Frequency Data Server (PFDS).",
    "Federal Highway Administration (2012). Hydraulic Design of Highway Culverts, Hydraulic Design Series No. 5, 3rd ed. (HDS-5), FHWA-HIF-12-026. Cited for culvert hydraulics, which are not evaluated in this version.",
]
ACCENT = colors.HexColor("#176e96")
PALE = colors.HexColor("#eef4f7")
GRID = colors.HexColor("#8a8a8a")
PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN = 0.75 * inch
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN


def register_fonts():
    """
    Use DejaVu Sans (shipped with matplotlib) for ², ³, ≤, × and similar glyphs.
    """

    if FONT in pdfmetrics.getRegisteredFontNames(): return

    font_directory = Path(__import__("matplotlib").get_data_path()) / "fonts" / "ttf"
    pdfmetrics.registerFont(TTFont(FONT, str(font_directory / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD_FONT, str(font_directory / "DejaVuSans-Bold.ttf")))
    pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD_FONT, italic=FONT, boldItalic=BOLD_FONT)


def styles():

    sheet = getSampleStyleSheet()
    body = ParagraphStyle("Body", parent=sheet["BodyText"], fontName=FONT, fontSize=9, leading=12)

    return {
        "body": body,
        "small": ParagraphStyle("Small", parent=body, fontSize=7.5, leading=9.5),
        "cell": ParagraphStyle("Cell", parent=body, fontSize=8, leading=10),
        "cellBold": ParagraphStyle("CellBold", parent=body, fontName=BOLD_FONT, fontSize=8, leading=10),
        "title": ParagraphStyle("Title", parent=body, fontName=BOLD_FONT, fontSize=17, leading=21, spaceAfter=4),
        "subtitle": ParagraphStyle("Subtitle", parent=body, fontSize=10, leading=13, textColor=colors.HexColor("#333333")),
        "h1": ParagraphStyle("Heading1", parent=body, fontName=BOLD_FONT, fontSize=12.5, leading=16, spaceBefore=10, spaceAfter=5, textColor=ACCENT),
        "h2": ParagraphStyle("Heading2", parent=body, fontName=BOLD_FONT, fontSize=10, leading=13, spaceBefore=7, spaceAfter=3),
        "equation": ParagraphStyle("Equation", parent=body, fontName=FONT, fontSize=9, leading=13, leftIndent=14, spaceBefore=1, spaceAfter=1),
        "caption": ParagraphStyle("Caption", parent=body, fontSize=7.5, leading=9.5, alignment=TA_CENTER, textColor=colors.HexColor("#333333")),
    }


def text(value):

    return escape(str(value))


def fixed(value, digits=2):

    if value is None: return "—"

    return f"{value:,.{digits}f}"


def coefficient(value):
    """
    Show C with two decimals, or three when the third is significant (0.825).
    """

    rounded = f"{value:.3f}"

    return rounded[:-1] if rounded.endswith("0") else rounded


def grid_table(rows, widths, style, header=True, bold_last=False):

    cell = style["cell"]
    header_style = style["cellBold"]
    data = []

    for row_index, row in enumerate(rows):

        is_header = header and row_index == 0
        is_total = bold_last and row_index == len(rows) - 1
        row_style = header_style if is_header or is_total else cell
        data.append([value if isinstance(value, Paragraph) else Paragraph(text(value), row_style) for value in row])

    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.4, GRID),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]

    if header: commands.append(("BACKGROUND", (0, 0), (-1, 0), PALE))

    table.setStyle(TableStyle(commands))

    return table


def figure(png, width, caption, style):

    if not png: return None

    with PillowImage.open(BytesIO(png)) as picture:

        pixel_width, pixel_height = picture.size

    height = width * pixel_height / pixel_width
    image = Image(BytesIO(png), width=width, height=height)

    return KeepTogether([image, Spacer(1, 3), Paragraph(text(caption), style["caption"]), Spacer(1, 6)])


class NumberedCanvas(Canvas):
    """
    Defer page decoration until the page count is known, for "Page X of Y".
    """

    decorate = None

    def __init__(self, *arguments, **keywords):

        super().__init__(*arguments, **keywords)
        self.saved_pages = []

    def showPage(self):

        self.saved_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):

        total = len(self.saved_pages)

        for state in self.saved_pages:

            self.__dict__.update(state)
            self.decorate(self, self._pageNumber, total)
            super().showPage()

        super().save()


def page_decorations(design, produced):

    project_name = design["project"]["title"] or design["project"]["name"] or "Culvert project"
    tool = f'{design["tool"]["name"]} v{design["tool"]["version"]}'
    prepared_by = design["project"]["preparedBy"] or "—"

    def decorate(canvas, page, total):

        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(colors.HexColor("#444444"))
        canvas.drawString(MARGIN, PAGE_HEIGHT - 0.5 * inch, project_name)
        canvas.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 0.5 * inch, "Drainage Culvert Design Report – Peak Flow")
        canvas.line(MARGIN, PAGE_HEIGHT - 0.55 * inch, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 0.55 * inch)
        canvas.line(MARGIN, 0.6 * inch, PAGE_WIDTH - MARGIN, 0.6 * inch)
        canvas.drawString(MARGIN, 0.45 * inch, f"{produced} · Prepared by {prepared_by} · {tool}")
        canvas.drawRightString(PAGE_WIDTH - MARGIN, 0.45 * inch, f"Page {page} of {total}")
        canvas.restoreState()

    return decorate


def location_text(location):

    if not location: return "Not set (click the culvert location on the map)"

    latitude = location["latitude"]
    longitude = location["longitude"]
    latitude_text = f'{abs(latitude):.6f}° {"N" if latitude >= 0 else "S"}'
    longitude_text = f'{abs(longitude):.6f}° {"E" if longitude >= 0 else "W"}'

    return f'{latitude_text}, {longitude_text} (WGS84); X {location["x"]:,.2f}, Y {location["y"]:,.2f} ({location["crs"]})'


def summary_section(design, produced, style):

    project = design["project"]
    units = design["units"]
    peak = design["peak"]
    storm = design["storm"]
    title = project["title"] or project["name"] or "Culvert project"
    unit_system = "US customary" if design["unitSystem"] == "US" else "SI (metric)"
    story = [Paragraph(text(title), style["title"]), Paragraph("Drainage Culvert Design Report – Rational Method Peak Flow", style["subtitle"]), Spacer(1, 8)]
    title_rows = [
        ["Project", project["name"] or "—"],
        ["Location", location_text(design["location"])],
        ["Prepared by", project["preparedBy"] or "—"],
        ["Report date", project["date"] or produced],
        ["Unit system", unit_system],
        ["Road classification", project["roadTypeLabel"]],
        ["Tool version", f'{design["tool"]["name"]} v{design["tool"]["version"]}; produced {produced}'],
    ]
    story.append(grid_table(title_rows, [1.5 * inch, CONTENT_WIDTH - 1.5 * inch], style, header=False))
    story.append(Spacer(1, 10))

    status = "Peak flow computed" if not design["warnings"] else f'Peak flow computed with {len(design["warnings"])} warning(s) – see Section 6'
    summary_heading_style = ParagraphStyle("SummaryTitle", parent=style["cellBold"], textColor=colors.white, fontSize=9.5)
    summary_rows = [
        [Paragraph("Design summary", summary_heading_style), ""],
        ["Design return period", f'{storm["returnPeriod"]:g} years'],
        ["Drainage area", f'{fixed(design["watershed"]["area"], 2)} {units["area"]}'],
        ["Composite runoff coefficient", f'C = {peak["C"]:.2f}; Cf = {peak["Cf"]:.2f}; Cf·C = {peak["CCf"]:.2f}'],
        ["Time of concentration", f'{storm["duration"]:.1f} min'],
        ["Design rainfall intensity", f'{storm["intensity"]:.2f} {units["intensity"]}'],
        ["Design peak flow (Q)", peak["QText"]],
        ["Recommended culvert", "Not evaluated – culvert hydraulics (HDS-5 inlet/outlet control) are not part of this version"],
        ["Headwater depth / outlet velocity", "Not evaluated"],
        ["Status", status],
    ]
    summary = grid_table(summary_rows, [2.1 * inch, CONTENT_WIDTH - 2.1 * inch], style, header=False)
    summary.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), ACCENT),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BOX", (0, 0), (-1, -1), 1.4, colors.black),
        ("BACKGROUND", (0, 6), (-1, 6), PALE),
    ]))
    story.append(summary)
    story.append(Spacer(1, 8))
    story.append(Paragraph(text(LIMITATION), style["small"]))

    if project["notes"]:

        story.append(Spacer(1, 6))
        story.append(Paragraph(f"<b>Notes:</b> {text(project['notes'])}", style["body"]))

    return story


def watershed_section(design, map_png, style):

    units = design["units"]
    watershed = design["watershed"]
    tc = design["tc"]
    story = [Paragraph("2. Site and Watershed", style["h1"])]
    caption = "Figure 1. Site map: aerial imagery of the measured drainage area (green, dashed outline) with the length of each boundary edge, the area, numbered vertices and the culvert location (triangle). Grid north is up."
    location_figure = figure(map_png, CONTENT_WIDTH * 0.92, caption, style)

    if location_figure is not None:

        story.append(location_figure)

    else:

        story.append(Paragraph("No location map: draw the watershed with Measure → Area or capture the map view.", style["body"]))

    slope = watershed["averageSlope"]
    rows = [
        ["Characteristic", "Value", "Source"],
        ["Drainage area", f'{fixed(watershed["area"], 2)} {units["area"]}', watershed["areaSource"]],
        ["Longest flow path length", f'{fixed(watershed["flowLength"], 0)} {units["length"]}' if watershed["flowLength"] else "—", "Sum of flow-path segments (Section 4)"],
        ["Average flow path slope", f"{slope * 100:.2f}%" if slope is not None else "—", "Length-weighted segment slopes"],
        ["Elevation range", "Not available", "No DEM is used in this version"],
        ["Time of concentration", f'{tc["used"]:.1f} min', "NRCS TR-55 segmental method" if not tc["overridden"] else f'User override: {tc["overrideReason"]}'],
    ]
    story.append(KeepTogether([Paragraph("Watershed characteristics", style["h2"]), grid_table(rows, [1.8 * inch, 1.5 * inch, CONTENT_WIDTH - 3.3 * inch], style)]))

    if watershed.get("edges"):

        edge_rows = [["Edge", "Vertices", f'Length ({units["length"]})']]

        for index, edge in enumerate(watershed["edges"], start=1):

            edge_rows.append([str(index), f'{edge["from"]} → {edge["to"]}', fixed(edge["length"], 0)])

        edge_rows.append(["Perimeter", "", fixed(watershed["perimeter"], 0)])
        edge_table = grid_table(edge_rows, [1.0 * inch, 1.2 * inch, 1.4 * inch], style, bold_last=True)
        story.append(KeepTogether([Paragraph("Measured boundary dimensions", style["h2"]), edge_table, Spacer(1, 3), Paragraph("Vertex numbers match Figure 1. Lengths are planar distances in the map CRS.", style["small"])]))

    return story


def land_cover_section(design, style):

    units = design["units"]
    land_cover = design["landCover"]
    story = [CondPageBreak(2.5 * inch), Paragraph("3. Land Cover and Runoff Coefficient", style["h1"])]
    rows = [["Land cover / surface", f'Area ({units["area"]})', "Percent", "C", "C × fraction", "Source of C"]]

    for row in land_cover["rows"]:

        rows.append([row["label"], fixed(row["area"], 2), f'{row["percent"]:.1f}%', f'{row["c"]:.2f}', f'{row["c"] * row["percent"] / 100:.3f}', row["source"]])

    total_area = sum(row["area"] for row in land_cover["rows"])
    total_percent = sum(row["percent"] for row in land_cover["rows"])
    rows.append(["Composite", fixed(total_area, 2), f"{total_percent:.1f}%", f'{land_cover["C"]:.2f}', f'{land_cover["C"]:.3f}', "Σ(Cj × Aj) / ΣA"])
    widths = [1.75 * inch, 0.85 * inch, 0.65 * inch, 0.45 * inch, 0.8 * inch, CONTENT_WIDTH - 4.5 * inch]
    story.append(KeepTogether([grid_table(rows, widths, style, bold_last=True)]))
    story.append(Spacer(1, 5))
    story.append(Paragraph(f"Composite runoff coefficient C = Σ(C<sub>j</sub> A<sub>j</sub>) / ΣA = <b>{land_cover['C']:.2f}</b> (unrounded {land_cover['C']:.4f}). Coefficients come from reference/hydrology/runoff_coefficients.csv with the source shown for each row; rows marked “Entered by user” were typed or edited in the interface. Displayed values are rounded; calculations use full precision.", style["body"]))
    story.append(Paragraph("Land cover was entered as area fractions in the interface; it was not read from a land-cover raster or estimated from imagery, so no land cover map is included. Hydrologic soil groups are not used by the Rational Method; no soils map is included.", style["body"]))

    return story


def tc_rows(design):

    units = design["units"]
    names = {"sheet": "Sheet flow", "shallow": "Shallow concentrated", "channel": "Channel"}
    rows = [["Segment", f'Length ({units["length"]})', "Slope", "Parameters", f'Velocity ({units["velocity"]})', "Travel time (min)"]]

    for index, segment in enumerate(design["tc"]["segments"], start=1):

        parameters = segment["parameters"]

        if segment["kind"] == "sheet":

            P2 = design["tc"]["P2"]
            detail = f'n = {parameters["n"]:.3f}; P2 = {P2:.2f} {units["depth"]}'

        elif segment["kind"] == "shallow":

            detail = f'{parameters["surface"]} surface'

        else:

            radius = parameters["R_m"] / 0.3048 if design["unitSystem"] == "US" else parameters["R_m"]
            detail = f'n = {parameters["n"]:.3f}; R = {radius:.2f} {units["hydraulic_radius"]}'

        rows.append([f'{index}. {names[segment["kind"]]}', fixed(segment["length"], 0), f'{segment["slope"] * 100:.2f}%', detail, fixed(segment["velocity"], 1), fixed(segment["minutes"], 1)])

    return rows


def peak_flow_section(design, idf_png, style):

    units = design["units"]
    storm = design["storm"]
    peak = design["peak"]
    tc = design["tc"]
    story = [CondPageBreak(3 * inch), Paragraph("4. Design Storm and Peak Flow", style["h1"])]
    storm_rows = [
        ["Item", "Value"],
        ["Design return period", f'{storm["returnPeriod"]:g} years (default for {design["project"]["roadTypeLabel"].lower()}: {storm["defaultReturnPeriod"]} years)'],
        ["Storm duration", f'{storm["duration"]:.1f} min (equal to Tc)'],
        ["Rainfall intensity", f'{storm["intensity"]:.2f} {units["intensity"]}'],
        ["Rainfall source", storm["source"]],
    ]
    story.append(KeepTogether([grid_table(storm_rows, [1.8 * inch, CONTENT_WIDTH - 1.8 * inch], style)]))
    story.append(Paragraph("Step 1 – Time of concentration (NRCS TR-55 segmental method)", style["h2"]))

    if tc["segments"]:

        widths = [1.35 * inch, 0.8 * inch, 0.6 * inch, 1.9 * inch, 0.8 * inch, CONTENT_WIDTH - 5.45 * inch]
        story.append(KeepTogether([grid_table(tc_rows(design), widths, style)]))
        story.append(Spacer(1, 3))
        equations = sorted({segment["equation"] for segment in tc["segments"]})

        for equation in equations:

            story.append(Paragraph(text(equation), style["equation"]))

        story.append(Paragraph(f'Computed Tc = Σ Tt = <b>{tc["computed"]:.1f} min</b>.', style["body"]))

    if tc["P2Source"]: story.append(Paragraph(f'P2 (2-year, 24-hour rainfall) = {tc["P2"]:.2f} {text(units["depth"])}, from {text(tc["P2Source"])}.', style["body"]))

    if tc["overridden"]:

        story.append(Paragraph(f'Tc used = <b>{tc["used"]:.1f} min</b>, overridden by the user: {text(tc["overrideReason"])}.', style["body"]))

    elif tc["minimumApplied"]:

        story.append(Paragraph(f'Tc used = <b>{tc["used"]:.1f} min</b> (minimum of 5 min for the Rational Method applied).', style["body"]))

    else:

        story.append(Paragraph(f'Tc used = <b>{tc["used"]:.1f} min</b>.', style["body"]))

    story.append(Paragraph("Step 2 – Rainfall intensity for a duration equal to Tc", style["h2"]))
    interpolation = storm["interpolation"]

    if storm["overridden"]:

        story.append(Paragraph(f'i = {storm["intensity"]:.2f} {text(units["intensity"])}, entered by the user ({text(storm["source"])}).', style["body"]))

    elif interpolation:

        lower = interpolation["lower"]
        upper = interpolation["upper"]
        story.append(Paragraph("Log–log interpolation between tabulated durations:", style["body"]))
        story.append(Paragraph("ln i = ln i<sub>1</sub> + (ln t − ln t<sub>1</sub>) / (ln t<sub>2</sub> − ln t<sub>1</sub>) × (ln i<sub>2</sub> − ln i<sub>1</sub>)", style["equation"]))
        story.append(Paragraph(f'with t<sub>1</sub> = {lower["duration"]:g} min, i<sub>1</sub> = {lower["intensity"]:.3f}; t<sub>2</sub> = {upper["duration"]:g} min, i<sub>2</sub> = {upper["intensity"]:.3f}; t = {storm["duration"]:.2f} min → <b>i = {storm["intensity"]:.2f} {text(units["intensity"])}</b>', style["equation"]))

    else:

        story.append(Paragraph(f'Tc equals a tabulated duration: <b>i = {storm["intensity"]:.2f} {text(units["intensity"])}</b>.', style["body"]))

    story.append(Paragraph("Step 3 – Frequency factor", style["h2"]))
    capped_note = " (product limited to 1.0)" if peak["capped"] else ""
    story.append(Paragraph(f'Cf = {peak["Cf"]:.2f} for a {storm["returnPeriod"]:g}-year storm ({text(design["frequencySource"])}); Cf × C = {peak["Cf"]:.2f} × {peak["C"]:.3f} = <b>{peak["CCf"]:.3f}</b>{capped_note}.', style["body"]))
    unit_note = "Ku = 1.0083 converts ac·in/h to ft³/s exactly (often rounded to 1.0)." if design["unitSystem"] == "US" else "Ku = 1/360 for i in mm/h, A in ha and Q in m³/s."
    peak_step = [
        Paragraph("Step 4 – Peak discharge (Rational Method, HEC-22 Eq. 3-1)", style["h2"]),
        Paragraph(text(peak["equation"]) + f" &nbsp;&nbsp;({text(unit_note)})", style["equation"]),
        Paragraph(text(peak["substitution"]), style["equation"]),
        Paragraph(f'<b>Q = {text(peak["QText"])}</b>', style["equation"]),
    ]
    story.append(KeepTogether(peak_step))
    caption = "Figure 2. Rainfall intensity–duration–frequency curves with the design point (star) at the time of concentration."
    chart = figure(idf_png, CONTENT_WIDTH * 0.85, caption, style)

    if chart is not None: story.append(chart)

    return story


def hydraulics_section(style):

    return [
        CondPageBreak(1.5 * inch),
        Paragraph("5. Culvert Hydraulic Analysis", style["h1"]),
        Paragraph("Not evaluated in this version. Inlet- and outlet-control headwater (FHWA HDS-5), outlet velocity, the candidate culvert table, performance curve and profile sketch will be added with the culvert-sizing step. Use the design peak flow above as the input to that analysis.", style["body"]),
    ]


def warnings_section(design, style):

    story = [CondPageBreak(2 * inch), Paragraph("6. Warnings and Assumptions", style["h1"]), Paragraph("Warnings raised during the session", style["h2"])]
    warnings = design["warnings"] or ["None."]

    for warning in warnings:

        story.append(Paragraph(f"• {text(warning)}", style["body"]))

    if design["placeholders"]:

        story.append(Paragraph("Reference rows marked PLACEHOLDER (not yet sourced)", style["h2"]))

        for placeholder in design["placeholders"]:

            story.append(Paragraph(f"• {text(placeholder)}", style["body"]))

    story.append(Paragraph("Assumptions", style["h2"]))

    for assumption in design["assumptions"]:

        story.append(Paragraph(f"• {text(assumption)}", style["body"]))

    return story


def references_section(design, data_sources, style):

    story = [CondPageBreak(2 * inch), Paragraph("7. References and Data Sources", style["h1"]), Paragraph("Data sources", style["h2"])]
    rows = [["Dataset", "Source / file", "Date"]]

    for source in data_sources:

        rows.append([source["dataset"], source["source"], source.get("date") or "—"])

    point = design["rainfallPoint"]

    if point: rows.append(["NOAA Atlas 14 point", f'{point["latitude"]:.4f}, {point["longitude"]:.4f} (from the rainfall file header)', "—"])

    location = design["location"]

    if location: rows.append(["Coordinate system", f'{location["crs"]}', "—"])

    story.append(KeepTogether([grid_table(rows, [1.4 * inch, CONTENT_WIDTH - 2.4 * inch, 1.0 * inch], style)]))
    story.append(Paragraph("Design references", style["h2"]))

    for reference in REFERENCES:

        story.append(Paragraph(f"• {text(reference)}", style["body"]))

    story.append(Spacer(1, 6))
    story.append(Paragraph(f"<b>Limitations.</b> {text(LIMITATION)}", style["small"]))

    return story


def watershed_geojson(design):

    watershed = design["watershed"]
    polygon = watershed.get("polygon")
    definition = watershed.get("crs")
    features = []

    if polygon and definition:

        ring = [list(point) for point in to_wgs84([point[:2] for point in polygon], definition)]

        if ring[0] != ring[-1]: ring.append(ring[0])

        properties = {"name": "Watershed boundary", "area": watershed["area"], "areaUnits": design["units"]["area"], "sourceCrs": definition}
        features.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]}, "properties": properties})

    location = design["location"]

    if location:

        properties = {"name": "Culvert outlet", "peakFlow": design["peak"]["Q"], "peakFlowUnits": design["units"]["flow"], "returnPeriodYears": design["storm"]["returnPeriod"]}
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [location["longitude"], location["latitude"]]}, "properties": properties})

    if not features: return None

    return {"type": "FeatureCollection", "features": features}


RESULT_COLUMNS = ["crossing", "drainage_area_ac", "composite_c", "composite_cn", "tc_min", "return_period_yr", "method", "intensity_in_hr", "peak_flow_cfs", "culvert", "hw_inlet_ft", "hw_outlet_ft", "hw_control_ft", "control_type", "hw_over_d", "freeboard_ft", "outlet_velocity_fps", "pass_fail", "calculated_at"]


def write_results_csv(design, directory, produced):
    """
    Outputs.md §6.1 results row in US units; culvert columns stay blank until HDS-5 sizing exists.
    """

    storm = design["storm"]
    intensity_in_hr = storm["intensity"] if design["unitSystem"] == "US" else storm["intensity"] / MILLIMETERS_PER_INCH
    row = {
        "crossing": design["project"]["name"] or design["project"]["title"],
        "drainage_area_ac": f'{design["watershed"]["areaSI"] / SQUARE_METERS_PER_ACRE:.2f}',
        "composite_c": f'{design["landCover"]["C"]:.2f}',
        "tc_min": f'{design["tc"]["used"]:.1f}',
        "return_period_yr": f'{storm["returnPeriod"]:g}',
        "method": "Rational",
        "intensity_in_hr": f"{intensity_in_hr:.2f}",
        "peak_flow_cfs": f'{design["peak"]["QSI"] / CUBIC_METERS_PER_CUBIC_FOOT:.1f}',
        "calculated_at": produced,
    }
    path = directory / "results.csv"

    with path.open("w", encoding="utf-8", newline="") as output:

        writer = csv.DictWriter(output, fieldnames=RESULT_COLUMNS)
        writer.writeheader()
        writer.writerow(row)

    return path


def build_report(design, folder, map_capture=None, data_sources=None, produced=None):
    """
    Write ``<name>_culvert_report_<YYYY-MM-DD>.pdf``, ``results.csv`` and ``watershed.geojson`` to ``folder/output``.

    ``map_capture`` is ``{"image": png_bytes, "extent": [w, s, e, n], "units": crs_units, "crs": label}``.
    Returns the written paths.
    """

    register_fonts()
    style = styles()
    produced_at = datetime.now()
    produced = produced or produced_at.strftime("%Y-%m-%d %H:%M")
    capture = map_capture or {}
    watershed = design["watershed"]
    location = design["location"]
    outlet = [location["x"], location["y"]] if location else None
    crs_text = capture.get("crs") or watershed.get("crs") or "map CRS"
    area_text = f'A = {watershed["area"]:,.2f} {design["units"]["area"]}'
    map_png = location_map(watershed.get("polygon"), outlet, capture.get("image"), capture.get("extent"), capture.get("units"), design["unitSystem"], crs_text, area_text)
    storm = design["storm"]
    idf_png = idf_chart(design["idf"], storm["duration"], storm["intensity"], storm["returnPeriod"], design["units"]["intensity"])
    story = []
    story.extend(summary_section(design, produced, style))
    story.append(PageBreak())
    story.extend(watershed_section(design, map_png, style))
    story.extend(land_cover_section(design, style))
    story.extend(peak_flow_section(design, idf_png, style))
    story.extend(hydraulics_section(style))
    story.extend(warnings_section(design, style))
    story.extend(references_section(design, data_sources or [], style))

    directory = output_folder(folder)
    stem = safe_file_stem(design["project"]["name"] or design["project"]["title"])
    pdf_path = directory / f"{stem}_culvert_report_{produced_at.strftime('%Y-%m-%d')}.pdf"
    temporary_pdf = pdf_path.with_suffix(".tmp")
    title = design["project"]["title"] or design["project"]["name"] or "Culvert report"
    document = SimpleDocTemplate(str(temporary_pdf), pagesize=letter, leftMargin=MARGIN, rightMargin=MARGIN, topMargin=0.8 * inch, bottomMargin=0.8 * inch, title=f"{title} – Culvert Report", author=design["project"]["preparedBy"] or "", creator=f'{design["tool"]["name"]} v{design["tool"]["version"]}')
    decorate = page_decorations(design, produced)

    try:

        canvas_class = type("ReportCanvas", (NumberedCanvas,), {"decorate": staticmethod(decorate)})
        document.build(story, canvasmaker=canvas_class)
        temporary_pdf.replace(pdf_path)

    finally:

        if temporary_pdf.exists(): temporary_pdf.unlink()

    written = {"pdf": pdf_path, "csv": write_results_csv(design, directory, produced)}
    geojson = watershed_geojson(design)

    if geojson is not None:

        geojson_path = directory / "watershed.geojson"

        with geojson_path.open("w", encoding="utf-8") as output:

            json.dump(geojson, output, indent=2)

        written["geojson"] = geojson_path

    return written
