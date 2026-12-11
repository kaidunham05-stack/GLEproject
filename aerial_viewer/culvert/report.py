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

from .figures import culvert_profile, idf_chart, land_cover_map, location_map, rating_curve
from .geometry import to_wgs84
from .project import output_folder, safe_file_stem
from .units import CUBIC_METERS_PER_CUBIC_FOOT, METERS_PER_FOOT, MILLIMETERS_PER_INCH, SQUARE_METERS_PER_ACRE


FONT = "ReportSans"
BOLD_FONT = "ReportSans-Bold"
LIMITATION = "This is a design support calculation, not a stamped or final design. The tool provides preliminary sizing for educational and planning purposes. Final design must be reviewed and sealed by a licensed professional engineer and must satisfy the governing agency's drainage criteria. Results are only as accurate as the input data resolution."
REFERENCES = [
    "Federal Highway Administration (2009, rev. 2013). Urban Drainage Design Manual, Hydraulic Engineering Circular No. 22, 3rd ed. (HEC-22), FHWA-NHI-10-009. Rational Method (§3.2.1), runoff coefficients (Table 3-1) and frequency factors (Table 3-2).",
    "USDA Natural Resources Conservation Service (1986). Urban Hydrology for Small Watersheds, Technical Release 55 (TR-55), 2nd ed. Time of concentration (Chapter 3, Table 3-1, Figure 3-1, Appendix F).",
    "USDA NRCS (2010). National Engineering Handbook Part 630, Chapter 15: Time of Concentration.",
    "NOAA National Weather Service. NOAA Atlas 14 Precipitation-Frequency Atlas of the United States; Precipitation Frequency Data Server (PFDS).",
    "Federal Highway Administration (2012). Hydraulic Design of Highway Culverts, Hydraulic Design Series No. 5, 3rd ed. (HDS-5), FHWA-HIF-12-026. Inlet and outlet control (Chapter 3, Appendix A, Table A.1).",
    "Wisconsin Department of Transportation. Facilities Development Manual, Section 13-10 Hydrology (2026), Table 1.2 design frequency, and Section 13-15 Hydraulic Design of Culverts (1997), allowable headwater and Attachment 5.1 entrance loss coefficients.",
    "Chow, V. T. (1959). Open-Channel Hydraulics. McGraw-Hill. Manning's n for concrete culverts.",
]
ACCENT = colors.HexColor("#176e96")
PALE = colors.HexColor("#eef4f7")
GRID = colors.HexColor("#8a8a8a")
PAGE_WIDTH, PAGE_HEIGHT = letter
MARGIN = 0.75 * inch
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN
# ReportLab insets text by 6 pt inside the frame; removing it lines text up with tables.
FRAME_PADDING = 6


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
        "equation": ParagraphStyle("Equation", parent=body, fontName=FONT, fontSize=9, leading=16, leftIndent=14, spaceBefore=1, spaceAfter=1),
        "tableCaption": ParagraphStyle("TableCaption", parent=body, fontSize=7.5, leading=9.5, spaceBefore=5, spaceAfter=3, keepWithNext=1, textColor=colors.HexColor("#333333")),
        "counts": {"Table": 0, "Figure": 0},
        "caption": ParagraphStyle("Caption", parent=body, fontSize=7.5, leading=9.5, alignment=TA_CENTER, textColor=colors.HexColor("#333333")),
    }


def numbered(kind, caption, style):
    """
    Number tables and figures in the order they are added to the report.
    """

    style["counts"][kind] += 1

    return f'{kind} {style["counts"][kind]}. {caption}'


def table_caption(caption, style):

    return Paragraph(text(numbered("Table", caption, style)), style["tableCaption"])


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

    return KeepTogether([image, Spacer(1, 3), Paragraph(text(numbered("Figure", caption, style)), style["caption"]), Spacer(1, 6)])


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


def fit_text(text, room, width):
    """
    Shorten ``text`` with an ellipsis until ``width(text)`` fits in ``room`` points.
    """

    if width(text) <= room: return text

    while text and width(text + "…") > room: text = text[:-1]

    return text.rstrip() + "…"


def page_decorations(design, produced):

    project_name = design["project"]["title"] or design["project"]["name"] or "Culvert project"
    tool = f'{design["tool"]["name"]} v{design["tool"]["version"]}'
    prepared_by = design["project"]["preparedBy"] or "—"

    def decorate(canvas, page, total):

        canvas.saveState()
        canvas.setFont(FONT, 7.5)
        canvas.setFillColor(colors.HexColor("#444444"))
        heading = "Drainage Culvert Design Report"
        page_text = f"Page {page} of {total}"
        width = lambda text: canvas.stringWidth(text, FONT, 7.5)
        canvas.drawString(MARGIN, PAGE_HEIGHT - 0.5 * inch, fit_text(project_name, PAGE_WIDTH - 2 * MARGIN - width(heading) - 18, width))
        canvas.drawRightString(PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 0.5 * inch, heading)
        canvas.line(MARGIN, PAGE_HEIGHT - 0.55 * inch, PAGE_WIDTH - MARGIN, PAGE_HEIGHT - 0.55 * inch)
        canvas.line(MARGIN, 0.6 * inch, PAGE_WIDTH - MARGIN, 0.6 * inch)
        room = PAGE_WIDTH - 2 * MARGIN - width(page_text) - 18
        footer = f"{produced} · Prepared by {prepared_by} · {tool}"

        if width(footer) <= room:

            canvas.drawString(MARGIN, 0.45 * inch, footer)

        else:

            # Long author lists push the tool name onto a second line instead of under the page number.
            canvas.drawString(MARGIN, 0.45 * inch, fit_text(f"{produced} · Prepared by {prepared_by}", room, width))
            canvas.drawString(MARGIN, 0.32 * inch, fit_text(tool, room, width))

        canvas.drawRightString(PAGE_WIDTH - MARGIN, 0.45 * inch, page_text)
        canvas.restoreState()

    return decorate


def location_text(location):

    if not location: return "Not set (click the culvert location on the map)"

    latitude = location["latitude"]
    longitude = location["longitude"]
    latitude_text = f'{abs(latitude):.6f}° {"N" if latitude >= 0 else "S"}'
    longitude_text = f'{abs(longitude):.6f}° {"E" if longitude >= 0 else "W"}'

    return f'{latitude_text}, {longitude_text} (WGS84); X {location["x"]:,.2f}, Y {location["y"]:,.2f} ({location["crs"]})'


def culvert_summary_rows(culvert, units):

    if not culvert: return [["Culvert", "Not sized – complete the Culvert step in the tool"]]

    if not culvert["selected"]: return [["Culvert", "No listed size passes (see Section 5)"]]

    selected = culvert["selected"]
    verdict = "PASS" if culvert["passes"] else "FAIL"
    heading = "Recommended culvert" if culvert["automatic"] else "Selected culvert"

    return [
        [heading, f'{culvert["label"]} – {verdict}'],
        ["Headwater", f'{fixed(selected["hw"])} {units["length"]} deep (HW/D = {selected["hwOverD"]:.2f}); elevation {fixed(selected["hwElevation"])} {units["length"]}; {selected["control"].lower()} control'],
        ["Outlet velocity", f'{fixed(selected["velocity"], 1)} {units["velocity"]}'],
    ]


def storm_drain_summary_rows(pipe, units):

    if pipe is None: return []

    if "error" in pipe: return [["Storm drain", "Not sized – " + pipe["error"]]]

    selected = pipe["selected"]
    heading = "Recommended storm drain" if pipe["automatic"] else "Selected storm drain"
    verdict = "PASS" if selected["passes"] else "FAIL"

    return [
        [heading, f'{selected["label"]} at slope {pipe["slope"]:.4f} – {verdict}'],
        ["Required diameter (full flow)", f'{pipe["requiredDiameterText"]} (Manning, n = {pipe["n"]:.3f})'],
        ["Full-flow capacity / velocity", f'{fixed(pipe["capacity"], 2)} {units["flow"]}; {fixed(pipe["fullVelocity"], 1)} {units["velocity"]}'],
    ]


def summary_section(design, produced, style):

    project = design["project"]
    units = design["units"]
    peak = design["peak"]
    storm = design["storm"]
    title = project["title"] or project["name"] or "Culvert project"
    unit_system = "US customary" if design["unitSystem"] == "US" else "SI (metric)"
    story = [Paragraph(text(title), style["title"]), Paragraph("Rational Method peak flow and FHWA HDS-5 culvert sizing", style["subtitle"]), Spacer(1, 4), Paragraph("1. Design Summary", style["h1"])]
    title_rows = [
        ["Project", project["name"] or "—"],
        ["Location", location_text(design["location"])],
        ["Prepared by", project["preparedBy"] or "—"],
        ["Report date", project["date"] or produced],
        ["Unit system", unit_system],
        ["Road classification", project["roadTypeLabel"]],
        ["Tool version", f'{design["tool"]["name"]} v{design["tool"]["version"]}; produced {produced}'],
    ]
    story.append(table_caption("Project information", style))
    story.append(grid_table(title_rows, [1.5 * inch, CONTENT_WIDTH - 1.5 * inch], style, header=False))
    story.append(Spacer(1, 10))

    culvert = design["culvert"]
    pipe = design.get("stormDrain")
    pipe_sized = pipe is not None and "error" not in pipe
    computed = "Storm drain sized" if pipe_sized else "Culvert sized" if culvert and culvert["selected"] else "Peak flow computed"
    status = computed if not design["warnings"] else f'{computed} with {len(design["warnings"])} warning(s) – see Section 6'
    summary_heading_style = ParagraphStyle("SummaryTitle", parent=style["cellBold"], textColor=colors.white, fontSize=9.5)
    summary_rows = [
        [Paragraph("Design summary", summary_heading_style), ""],
        ["Design return period", f'{storm["returnPeriod"]:g} years'],
        ["Drainage area", f'{fixed(design["watershed"]["area"], 2)} {units["area"]}'],
        ["Composite runoff coefficient", f'C = {peak["C"]:.2f}; Cf = {peak["Cf"]:.2f}; Cf·C = {peak["CCf"]:.2f}'],
        ["Time of concentration", f'{storm["duration"]:.1f} min'],
        ["Design rainfall intensity", f'{storm["intensity"]:.2f} {units["intensity"]}'],
        ["Design peak flow (Q)", peak["QText"]],
        *(storm_drain_summary_rows(pipe, units) if design.get("structure") == "stormDrain" else culvert_summary_rows(culvert, units)),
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
    story.append(table_caption("Design summary", style))
    story.append(summary)
    story.append(Spacer(1, 8))
    story.append(Paragraph(text(LIMITATION), style["small"]))

    if project["notes"]:

        story.append(Spacer(1, 6))
        story.append(Paragraph(f"<b>Notes:</b> {text(project['notes'])}", style["body"]))

    return story


def elevation_row(watershed, units):

    relief = watershed.get("elevation")

    if not relief: return ["Elevation range", "Not available", "No elevation data (DEM) covers the drainage area"]

    value = f'{fixed(relief["min"], 1)} to {fixed(relief["max"], 1)} {units["length"]} (relief {fixed(relief["relief"], 1)})'

    return ["Elevation range", value, f'LiDAR ground: {relief["source"]}']


def land_cover_breakdown_text(design):
    """
    Land cover shares for the site map's corner box, largest first, with the composite C and CN.
    """

    land_cover = design["landCover"]
    rows = sorted(land_cover["rows"], key=lambda row: -row["percent"])

    if not rows: return None

    units = design["units"]["area"]
    width = min(34, max(len(row["label"]) for row in rows))
    lines = ["Land cover in the drainage area"]

    for row in rows:

        label = row["label"] if len(row["label"]) <= width else row["label"][:width - 1] + "…"
        lines.append(f'{label:<{width}} {row["percent"]:5.1f}%  {row["area"]:7.2f} {units}')

    composite = f'Composite C = {land_cover["C"]:.2f}'

    if land_cover.get("CN") is not None: composite += f', CN = {land_cover["CN"]:.1f} (soil group {land_cover["hsg"]})'

    lines.append(composite)

    return "\n".join(lines)


def site_summary_table(design, style):
    """
    Area, design peak flow and the land cover breakdown, so the site page stands on its own.
    """

    units = design["units"]
    land_cover = design["landCover"]
    peak = design["peak"]
    storm = design["storm"]
    rows = [
        ["Item", "Value", "Share of area"],
        ["Drainage area, A", f'{fixed(design["watershed"]["area"], 2)} {units["area"]}', "100%"],
        [f'Design peak flow, Q ({storm["returnPeriod"]:g}-year)', peak["QText"], ""],
    ]

    for row in sorted(land_cover["rows"], key=lambda entry: -entry["percent"]):

        rows.append([f'Land cover: {row["label"]}', f'{fixed(row["area"], 2)} {units["area"]}', f'{row["percent"]:.1f}%'])

    composite = f'C = {land_cover["C"]:.2f}' + (f'; CN = {land_cover["CN"]:.1f} (soil group {land_cover["hsg"]})' if land_cover.get("CN") is not None else "")
    rows.append(["Composite runoff factors", composite, ""])
    table = grid_table(rows, [2.9 * inch, 2.3 * inch, CONTENT_WIDTH - 5.2 * inch], style, bold_last=True)

    return KeepTogether([table_caption("Site summary: drainage area, peak flow and land cover", style), table])


def watershed_section(design, map_png, style):

    units = design["units"]
    watershed = design["watershed"]
    tc = design["tc"]
    story = [Paragraph("2. Site and Watershed", style["h1"])]
    caption = "Site map: aerial imagery of the measured drainage area (green, dashed outline) with the length of each boundary edge, the area and design peak flow, numbered vertices, the traced flow path (blue, arrows downstream) with its time of concentration, the culvert location (triangle) labeled with the selected size, design flow, HW/D and pass/fail, and the land cover breakdown (lower right). Grid north is up."
    location_figure = figure(map_png, CONTENT_WIDTH * 0.92, caption, style)

    if location_figure is not None:

        story.append(location_figure)

    else:

        story.append(Paragraph("No location map: draw the watershed with Measure → Area or capture the map view.", style["body"]))

    story.append(site_summary_table(design, style))

    slope = watershed["averageSlope"]
    rows = [
        ["Characteristic", "Value", "Source"],
        ["Drainage area", f'{fixed(watershed["area"], 2)} {units["area"]}', watershed["areaSource"]],
        ["Longest flow path length", f'{fixed(watershed["flowLength"], 0)} {units["length"]}' if watershed["flowLength"] else "—", "Sum of flow-path segments (Section 4)"],
        ["Average flow path slope", f"{slope * 100:.2f}%" if slope is not None else "—", "Length-weighted segment slopes"],
        elevation_row(watershed, units),
        ["Time of concentration", f'{tc["used"]:.1f} min', "NRCS TR-55 segmental method" if not tc["overridden"] else f'User override: {tc["overrideReason"]}'],
    ]
    story.append(KeepTogether([table_caption("Watershed characteristics", style), grid_table(rows, [1.8 * inch, 1.5 * inch, CONTENT_WIDTH - 3.3 * inch], style)]))

    if watershed.get("edges"):

        edge_rows = [["Edge", "Vertices", f'Length ({units["length"]})']]

        for index, edge in enumerate(watershed["edges"], start=1):

            edge_rows.append([str(index), f'{edge["from"]} → {edge["to"]}', fixed(edge["length"], 0)])

        edge_rows.append(["Perimeter", "", fixed(watershed["perimeter"], 0)])
        edge_table = grid_table(edge_rows, [1.0 * inch, 1.2 * inch, 1.4 * inch], style, bold_last=True)
        edge_table.hAlign = "LEFT"
        story.append(KeepTogether([table_caption("Measured boundary dimensions", style), edge_table, Spacer(1, 3), Paragraph("Vertex numbers match Figure 1. Lengths are planar distances in the map CRS.", style["small"])]))

    return story


def land_cover_section(design, land_cover_png, style):

    units = design["units"]
    land_cover = design["landCover"]
    soil_group = land_cover.get("hsg")
    heading = Paragraph("3. Land Cover, Runoff Coefficient and Curve Number", style["h1"])
    story = [CondPageBreak(2.5 * inch)]

    if land_cover_png:

        caption = "Land cover map: land cover recognized from the aerial imagery and edited by the user, one color and hatch per land cover type, inside the drainage area (dashed). Grid north is up."
        # Keep the heading on the same page as its map.
        story.append(KeepTogether([heading, figure(land_cover_png, CONTENT_WIDTH * 0.86, caption, style)]))

    else:

        story.append(heading)

    rows = [["Land cover / surface", f'Area ({units["area"]})', "Percent", "C", f'CN ({soil_group or "—"})', "Source of C and CN"]]

    for row in land_cover["rows"]:

        curve_number = f'{row["cn"]:.0f}' if row.get("cn") is not None else "—"
        source = row["source"] + (f'; CN: {row["cnSource"]}' if row.get("cnSource") else "")
        rows.append([row["label"], fixed(row["area"], 2), f'{row["percent"]:.1f}%', coefficient(row["c"]), curve_number, source])

    total_area = sum(row["area"] for row in land_cover["rows"])
    total_percent = sum(row["percent"] for row in land_cover["rows"])
    composite_cn = f'{land_cover["CN"]:.1f}' if land_cover.get("CN") is not None else "—"
    rows.append(["Composite", fixed(total_area, 2), f"{total_percent:.1f}%", f'{land_cover["C"]:.2f}', composite_cn, "Σ(Cj × Aj) / ΣA and Σ(CNj × Aj) / ΣA"])
    widths = [1.75 * inch, 0.8 * inch, 0.6 * inch, 0.45 * inch, 0.6 * inch, CONTENT_WIDTH - 4.2 * inch]
    story.append(KeepTogether([table_caption("Land cover, runoff coefficients and curve numbers", style), grid_table(rows, widths, style, bold_last=True)]))
    story.append(Spacer(1, 5))
    story.append(Paragraph(f"Composite runoff coefficient C = Σ(Cj × Aj) / ΣA = <b>{land_cover['C']:.2f}</b> (unrounded {land_cover['C']:.4f}). Coefficients come from reference/hydrology/runoff_coefficients.csv with the source shown for each row; rows marked “Entered by user” were typed or edited in the interface. Displayed values are rounded; calculations use full precision.", style["body"]))

    if land_cover.get("CN") is not None:

        story.append(Paragraph(f"Composite curve number CN = Σ(CNj × Aj) / ΣA = <b>{land_cover['CN']:.1f}</b> for hydrologic soil group {soil_group}, chosen by the user because no soils data is loaded. Curve numbers come from reference/hydrology/curve_numbers.csv (TR-55 Tables 2-2a to 2-2c). CN is reported for the NRCS method; the peak flow in this report uses the Rational Method.", style["body"]))

    else:

        story.append(Paragraph("Composite curve number not computed: " + text(" ".join(land_cover.get("cnMissing") or [])), style["body"]))

    if land_cover.get("traced"):

        story.append(Paragraph("Land cover was recognized automatically from the 4-band aerial imagery (near-infrared vegetation index, canopy texture and color) and then checked and edited on screen by the user. Recognition is a suggestion only and should be field-checked; leaf-off imagery under-detects tree canopy.", style["body"]))

    else:

        story.append(Paragraph("Land cover percentages were typed or traced on the imagery in the interface; no land cover map is included. Soil type enters through the chosen runoff coefficient (sandy, loam or clay rows) and the chosen hydrologic soil group; no soils map is included.", style["body"]))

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
        ["Design return period", f'{storm["returnPeriod"]:g} years (default for {design["project"]["roadTypeLabel"].lower()}: {storm["defaultReturnPeriod"]:g} years)'],
        ["Storm duration", f'{storm["duration"]:.1f} min (equal to Tc)'],
        ["Rainfall intensity", f'{storm["intensity"]:.2f} {units["intensity"]}'],
        ["Rainfall source", storm["source"]],
    ]
    story.append(KeepTogether([table_caption("Design storm", style), grid_table(storm_rows, [1.8 * inch, CONTENT_WIDTH - 1.8 * inch], style)]))
    story.append(Paragraph("Step 1 – Time of concentration (NRCS TR-55 segmental method)", style["h2"]))

    if tc["segments"]:

        widths = [1.35 * inch, 0.8 * inch, 0.6 * inch, 1.9 * inch, 0.8 * inch, CONTENT_WIDTH - 5.45 * inch]
        story.append(KeepTogether([table_caption("Time of concentration by segment", style), grid_table(tc_rows(design), widths, style)]))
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
    caption = "Rainfall intensity–duration–frequency curves with the design point (star) at the time of concentration."
    chart = figure(idf_png, CONTENT_WIDTH * 0.85, caption, style)

    if chart is not None: story.append(chart)

    return story


def candidate_table(culvert, units, style):

    length = units["length"]
    rows = [["Size", f"Inlet HW ({length})", f"Outlet HW ({length})", "Control", "HW/D", f"HW elev. ({length})", f"Freeboard ({length})", f'Velocity ({units["velocity"]})', "Result"]]
    selected_row = None

    for index, row in enumerate(culvert["candidates"], start=1):

        if culvert["selected"] and row["key"] == culvert["selected"]["key"]: selected_row = index

        verdict = "Pass" if row["passes"] else f'Fail: {"; ".join(row["reasons"])}'
        rows.append([row["label"], fixed(row["inletHw"]), fixed(row["outletHw"]), row["control"], fixed(row["hwOverD"]), fixed(row["hwElevation"]), fixed(row["freeboard"]), fixed(row["velocity"], 1), verdict])

    widths = [0.95 * inch, 0.68 * inch, 0.68 * inch, 0.65 * inch, 0.5 * inch, 0.75 * inch, 0.8 * inch, 0.7 * inch]
    table = grid_table(rows, [*widths, CONTENT_WIDTH - sum(widths)], style)

    if selected_row: table.setStyle(TableStyle([("BACKGROUND", (0, selected_row), (-1, selected_row), PALE), ("BOX", (0, selected_row), (-1, selected_row), 1.2, colors.black)]))

    return table


def duration_text(minutes):

    return f"{minutes:g} min" if minutes < 120 else f"{minutes / 60:g} hr"


def rainfall_section(design, style):
    """
    Print the rainfall tables used, so the intensity and P2 can be checked by hand.
    """

    story = []

    for quantity, title in (("intensity", "Rainfall intensity"), ("depth", "Rainfall depth")):

        table = design["rainfallTables"][quantity]

        if not table: continue

        digits = 2 if design["unitSystem"] == "US" else 1
        rows = [["Duration", *[f"{period:g}-yr" for period in table["periods"]]]]

        for row in table["rows"]:

            rows.append([duration_text(row["duration"]), *[fixed(value, digits) for value in row["values"]]])

        first = 1.1 * inch
        widths = [first, *[(CONTENT_WIDTH - first) / len(table["periods"])] * len(table["periods"])]
        caption = f'{title} ({design["units"][quantity]}) by duration and return period. Source: {table["source"]}'
        story.append(KeepTogether([table_caption(caption, style), grid_table(rows, widths, style), Spacer(1, 6)]))

    return story


def storm_drain_section(design, style):
    """
    Section 5 for a storm drain: Manning sizing, every size tried, the check storm and the criteria.
    """

    pipe = design["stormDrain"]
    units = design["units"]
    story = [CondPageBreak(4 * inch), Paragraph("5. Storm Drain Pipe Sizing", style["h1"])]

    if pipe is None or "error" in pipe:

        story.append(Paragraph(text((pipe or {}).get("error") or "The storm drain was not sized. Complete step 7 in the tool and generate the report again."), style["body"]))

        return story

    selected = pipe["selected"]
    criteria = pipe["criteria"]
    flow = units["flow"]
    velocity = units["velocity"]
    story.append(Paragraph(f'The storm drain is a {pipe["role"].lower()} of {text(pipe["material"])} pipe at slope S = {pipe["slope"]:.4f}, carrying the design peak flow Q = {fixed(pipe["designFlow"], 2)} {flow}. It is sized by Manning\'s equation flowing full (WisDOT FDM 13-25-35):', style["body"]))
    story.append(Paragraph("Q<sub>full</sub> = (k / n) A R<super>2/3</super> S<super>1/2</super>,  A = πD²/4,  R = D/4,  k = 1.49 (US) or 1.0 (SI)", style["equation"]))
    story.append(Paragraph(f'Solving for the diameter that carries Q exactly flowing full gives D<sub>req</sub> = (4<super>5/3</super> n Q / (k π S<super>1/2</super>))<super>3/8</super> = <b>{pipe["requiredDiameterText"]}</b>. The tool takes the smallest listed size of at least the {criteria["min_diameter_in"]:g} in. minimum for a {pipe["role"].lower()} that carries Q flowing no more than {criteria["max_depth_ratio"]:.1f} full with a full-flow velocity of at least {criteria["min_full_velocity_fps"]:g} ft/s.', style["body"]))
    rows = [["Pipe", f"Full-flow capacity ({flow})", f"Full velocity ({velocity})", "Depth at Q (y/D)", f"Velocity at Q ({velocity})", "Result"]]

    for row in pipe["rows"]:

        depth = "over capacity" if row["depthRatio"] is None else f'{row["depthRatio"]:.2f}'
        design_velocity = "—" if row["designVelocity"] is None else fixed(row["designVelocity"], 1)
        verdict = "Passes" if row["passes"] else "; ".join(row["reasons"])
        rows.append([row["label"] + (" ◀" if row is selected or row["diameterIn"] == selected["diameterIn"] else ""), fixed(row["capacity"], 2), fixed(row["fullVelocity"], 1), depth, design_velocity, verdict])

    widths = [0.95 * inch, 0.95 * inch, 0.85 * inch, 0.8 * inch, 0.85 * inch, CONTENT_WIDTH - 4.4 * inch]
    story.append(KeepTogether([table_caption(f'Storm drain sizes tried (◀ = {"recommended" if pipe["automatic"] else "selected"}), n = {pipe["n"]:.3f}', style), grid_table(rows, widths, style)]))
    story.append(Spacer(1, 5))
    result_rows = [
        ["Item", "Value"],
        ["Pipe", f'{selected["label"]} ({"PASS" if selected["passes"] else "FAIL"})'],
        ["Required diameter flowing full", pipe["requiredDiameterText"]],
        ["Full-flow capacity", f'{fixed(pipe["capacity"], 2)} {flow} (design Q {fixed(pipe["designFlow"], 2)} {flow})'],
        ["Full-flow velocity", f'{fixed(pipe["fullVelocity"], 1)} {velocity} (limits {criteria["min_full_velocity_fps"]:g} min, {criteria["preferred_full_velocity_fps"]:g} preferred, {criteria["max_full_velocity_fps"]:g} ft/s warning)'],
        ["Depth and velocity at design Q", "—" if selected["depthRatio"] is None else f'y/D = {selected["depthRatio"]:.2f}; {fixed(selected["designVelocity"], 1)} {velocity}'],
        [f'Minimum slope for {criteria["min_full_velocity_fps"]:g} ft/s full', f'{pipe["minimumSlope"]:.4f}'],
    ]

    for check in pipe["checks"]:

        value = "—" if check["Q"] is None else f'{fixed(check["Q"], 2)} {flow}'
        result_rows.append([f'{check["returnPeriod"]:g}-year check storm', f'{value}: {check["status"]}'])

    story.append(KeepTogether([table_caption("Storm drain result", style), grid_table(result_rows, [2.4 * inch, CONTENT_WIDTH - 2.4 * inch], style)]))
    story.append(Spacer(1, 5))
    story.append(Paragraph(f'Criteria: {text(pipe["criteriaSource"])}. Manning\'s n: {text(pipe["nSource"])}. Inlet, junction and manhole losses, the hydraulic grade line, cover and structural strength are not checked.', style["small"]))

    return story


def hydraulics_section(design, style):

    if design.get("structure") == "stormDrain": return storm_drain_section(design, style)

    culvert = design["culvert"]
    story = [CondPageBreak(4.5 * inch if culvert else 1.5 * inch), Paragraph("5. Culvert Hydraulic Analysis", style["h1"])]

    if not culvert:

        story.append(Paragraph("The culvert was not sized. Complete the Culvert step in the tool and generate the report again.", style["body"]))

        return story

    units = design["units"]
    length = units["length"]
    criteria = culvert["criteria"]
    inlet = culvert["reference"]["inlet"]
    elevation_note = "Surveyed" if culvert["surveyed"] else "Assumed, not surveyed"
    tailwater_source = "Normal depth in the downstream channel (Manning)" if culvert["tailwaterMethod"] == "channel" else "Entered by user"
    shoulder = f'{fixed(culvert["shoulderElevation"])} {length}' if culvert["shoulderElevation"] is not None else "Not entered"
    input_rows = [
        ["Item", "Value", "Source"],
        ["Culvert type", f'{culvert["barrels"]} barrel{"s" if culvert["barrels"] > 1 else ""}, {culvert["materialLabel"]}; n = {culvert["n"]:.3f}', culvert["reference"]["sizeSource"]],
        ["Inlet", f'{inlet["inlet_edge"]}; K = {inlet["k"]:g}, M = {inlet["m"]:g}, c = {inlet["c"]:g}, Y = {inlet["y"]:g}, ke = {inlet["ke"]:g}', f'{inlet["source"]}; ke from {inlet["ke_source"]}'],
        ["Length and slope", f'{fixed(culvert["length"], 1)} {length} at {culvert["slope"] * 100:.2f}%', "Entered by user"],
        ["Inlet / outlet invert", f'{fixed(culvert["inletInvert"])} / {fixed(culvert["outletInvert"])} {length}', f"{elevation_note}; outlet from length × slope"],
        ["Road low point", f'{fixed(culvert["roadElevation"])} {length}', elevation_note],
        ["Subgrade shoulder", shoulder, elevation_note if culvert["shoulderElevation"] is not None else "Headwater checked against the road low point"],
        ["Tailwater depth", f'{fixed(culvert["tailwater"])} {length}', tailwater_source],
        ["Limits", f'HW/D ≤ {criteria["maxHwOverD"]:g}; freeboard ≥ {criteria["minFreeboard"]:g} {length}; velocity warning above {fixed(criteria["maxVelocity"], 1)} {units["velocity"]}', design["criteriaSource"]],
    ]
    story.append(KeepTogether([table_caption("Culvert inputs and design limits", style), grid_table(input_rows, [1.25 * inch, 2.65 * inch, CONTENT_WIDTH - 3.9 * inch], style)]))
    candidates_caption = f'Sizes tried for the {design["storm"]["returnPeriod"]:g}-year storm, Q = {design["peak"]["QText"]} (chosen size outlined)'
    story.append(KeepTogether([table_caption(candidates_caption, style), candidate_table(culvert, units, style)]))
    selected = culvert["selected"]

    if not selected:

        story.append(Paragraph("<b>No listed size passes.</b> Add barrels, change the shape, or raise the road.", style["body"]))

        return story

    verdict = "passes" if culvert["passes"] else "does not pass"
    controlling = selected["control"].lower()
    story.append(KeepTogether([
        Paragraph("Controlling headwater", style["h2"]),
        Paragraph("Inlet control, unsubmerged: HW/D = Hc/D + K [Q/(A D<super>0.5</super>)]<super>M</super> + Ks S &nbsp; (up to 3.5)", style["equation"]),
        Paragraph("Inlet control, submerged: HW/D = c [Q/(A D<super>0.5</super>)]<super>2</super> + Y + Ks S &nbsp; (4.0 and above; linear between, US units)", style["equation"]),
        Paragraph("Outlet control: HW = h0 + H − L S, with H = [1 + ke + 29 n² L / R<super>1.33</super>] V² / 2g &nbsp; (US units)", style["equation"]),
        Paragraph(f'Flow per barrel = {fixed(selected["flowPerBarrel"], 2)} {text(units["flow"])}; critical depth = {fixed(selected["criticalDepth"])} {length}; h0 = {fixed(selected["h0"])} {length}; H = {fixed(selected["H"])} {length}; Ks = {inlet["slope_correction"]:g}', style["equation"]),
        Paragraph(f'Inlet HW = {fixed(selected["inletHw"])} {length}; outlet HW = {fixed(selected["outletHw"])} {length} → <b>{controlling} control, HW = {fixed(selected["hw"])} {length}</b>', style["equation"]),
        Paragraph(f'The {text(culvert["label"])} culvert <b>{verdict}</b> the design limits.', style["body"]),
    ]))

    if culvert["checks"]:

        check_rows = [["Check storm", f'Peak flow ({units["flow"]})', f"HW elevation ({length})", "Road"]]

        for check in culvert["checks"]:

            road = "Not evaluated" if check["Q"] is None else "Stays below the road" if check["belowRoad"] else "Overtops the road"
            check_rows.append([f'{check["returnPeriod"]:g}-year', fixed(check["Q"], 1), fixed(check["hwElevation"]), road])

        story.append(KeepTogether([table_caption("Check storms for the chosen culvert", style), grid_table(check_rows, [1.3 * inch, 1.6 * inch, 1.6 * inch, CONTENT_WIDTH - 4.5 * inch], style)]))

    story.append(Spacer(1, 8))
    story.append(figure(rating_curve(culvert, design["peak"]["Q"], units), CONTENT_WIDTH * 0.85, "Headwater rating curve for the chosen culvert. Flow over the road is not modelled.", style))
    story.append(figure(culvert_profile(culvert, units), CONTENT_WIDTH * 0.85, "Culvert profile at the design storm. The vertical scale is exaggerated and the embankment is schematic.", style))

    return story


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

    story = [CondPageBreak(2 * inch), Paragraph("7. References and Data Sources", style["h1"])]
    rows = [["Dataset", "Source / file", "Date"]]

    for source in data_sources:

        rows.append([source["dataset"], source["source"], source.get("date") or "—"])

    point = design["rainfallPoint"]

    if point: rows.append(["NOAA Atlas 14 point", f'{point["latitude"]:.4f}, {point["longitude"]:.4f} (from the rainfall file header)', "—"])

    location = design["location"]

    if location: rows.append(["Coordinate system", f'{location["crs"]}', "—"])

    story.append(KeepTogether([table_caption("Data sources", style), grid_table(rows, [1.4 * inch, CONTENT_WIDTH - 2.4 * inch, 1.0 * inch], style)]))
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


RESULT_COLUMNS = ["crossing", "drainage_area_ac", "composite_c", "composite_cn", "tc_min", "return_period_yr", "method", "intensity_in_hr", "peak_flow_cfs", "culvert", "hw_inlet_ft", "hw_outlet_ft", "hw_control_ft", "control_type", "hw_over_d", "freeboard_ft", "outlet_velocity_fps", "pass_fail", "calculated_at", "structure", "pipe_required_diameter_in", "pipe_slope", "pipe_full_capacity_cfs", "pipe_full_velocity_fps"]


def write_results_csv(design, directory, produced):
    """
    Outputs.md §6.1 results row in US units; culvert columns stay blank until the culvert is sized.
    """

    storm = design["storm"]
    intensity_in_hr = storm["intensity"] if design["unitSystem"] == "US" else storm["intensity"] / MILLIMETERS_PER_INCH
    row = {
        "crossing": design["project"]["name"] or design["project"]["title"],
        "drainage_area_ac": f'{design["watershed"]["areaSI"] / SQUARE_METERS_PER_ACRE:.2f}',
        "composite_c": f'{design["landCover"]["C"]:.2f}',
        "composite_cn": f'{design["landCover"]["CN"]:.1f}' if design["landCover"].get("CN") is not None else "",
        "tc_min": f'{design["tc"]["used"]:.1f}',
        "return_period_yr": f'{storm["returnPeriod"]:g}',
        "method": "Rational",
        "intensity_in_hr": f"{intensity_in_hr:.2f}",
        "peak_flow_cfs": f'{design["peak"]["QSI"] / CUBIC_METERS_PER_CUBIC_FOOT:.1f}',
        "calculated_at": produced,
    }
    culvert = design["culvert"]

    if culvert and culvert["selected"]:

        selected = culvert["selected"]
        to_feet = 1.0 if design["unitSystem"] == "US" else 1 / METERS_PER_FOOT
        feet = lambda key: f"{selected[key] * to_feet:.2f}"
        row.update(culvert=culvert["label"], hw_inlet_ft=feet("inletHw"), hw_outlet_ft=feet("outletHw"), hw_control_ft=feet("hw"), control_type=selected["control"], hw_over_d=f'{selected["hwOverD"]:.2f}', freeboard_ft=feet("freeboard"), outlet_velocity_fps=feet("velocity"), pass_fail="Pass" if culvert["passes"] else "Fail")

    pipe = design.get("stormDrain")
    row["structure"] = "Storm drain" if design.get("structure") == "stormDrain" else "Culvert"

    if pipe and "error" not in pipe:

        selected = pipe["selected"]
        us = design["unitSystem"] == "US"
        cfs = pipe["capacity"] if us else pipe["capacity"] / CUBIC_METERS_PER_CUBIC_FOOT
        fps = pipe["fullVelocity"] if us else pipe["fullVelocity"] / METERS_PER_FOOT
        row.update(culvert=selected["label"], pipe_required_diameter_in=f'{pipe["requiredDiameterIn"]:.1f}', pipe_slope=f'{pipe["slope"]:.4f}', pipe_full_capacity_cfs=f"{cfs:.2f}", pipe_full_velocity_fps=f"{fps:.2f}", pass_fail="Pass" if selected["passes"] else "Fail")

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
    map_lines = [area_text, f'Q ({design["storm"]["returnPeriod"]:g}-yr) = {design["peak"]["QText"]}']

    culvert = design["culvert"]
    culvert_text = None

    if culvert and culvert.get("selected"):

        selected = culvert["selected"]
        culvert_text = f'{culvert["label"]}  ·  {"PASS" if culvert["passes"] else "FAIL"}\nQ{design["storm"]["returnPeriod"]:g} = {design["peak"]["QText"]}  ·  HW/D = {selected["hwOverD"]:.2f}'

        if not outlet: map_lines.append(f'Culvert: {culvert["label"]}')

    if design.get("stormDrain") and "error" not in design["stormDrain"]: map_lines.append(f'Storm drain: {design["stormDrain"]["selected"]["label"]}')

    area_text = "\n".join(map_lines)
    tc = design["tc"]
    flow_path_label = f'Flow path (Tc = {tc["used"]:.1f} min)' if tc.get("used") else "Flow path"
    map_png = location_map(watershed.get("polygon"), outlet, capture.get("image"), capture.get("extent"), capture.get("units"), design["unitSystem"], crs_text, area_text, land_cover_breakdown_text(design), tc.get("paths"), flow_path_label, culvert_text)
    land_cover_png = land_cover_map(watershed.get("polygon"), design["landCover"].get("traced"), capture.get("image"), capture.get("extent"), crs_text)
    storm = design["storm"]
    idf_png = idf_chart(design["idf"], storm["duration"], storm["intensity"], storm["returnPeriod"], design["units"]["intensity"])
    story = []
    story.extend(summary_section(design, produced, style))
    story.append(PageBreak())
    story.extend(watershed_section(design, map_png, style))
    story.extend(land_cover_section(design, land_cover_png, style))
    story.extend(peak_flow_section(design, idf_png, style))
    story.extend(rainfall_section(design, style))
    story.extend(hydraulics_section(design, style))
    story.extend(warnings_section(design, style))
    story.extend(references_section(design, data_sources or [], style))

    directory = output_folder(folder)
    stem = safe_file_stem(design["project"]["name"] or design["project"]["title"])
    pdf_path = directory / f"{stem}_culvert_report_{produced_at.strftime('%Y-%m-%d')}.pdf"
    temporary_pdf = pdf_path.with_suffix(".tmp")
    title = design["project"]["title"] or design["project"]["name"] or "Culvert report"
    document = SimpleDocTemplate(str(temporary_pdf), pagesize=letter, leftMargin=MARGIN - FRAME_PADDING, rightMargin=MARGIN - FRAME_PADDING, topMargin=0.8 * inch, bottomMargin=0.8 * inch, title=f"{title} – Culvert Report", author=design["project"]["preparedBy"] or "", creator=f'{design["tool"]["name"]} v{design["tool"]["version"]}')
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
