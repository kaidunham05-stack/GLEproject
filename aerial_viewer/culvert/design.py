"""
Combine drainage area, land cover, Tc and rainfall into a Rational Method design.

Inputs arrive in the user's display unit system and are converted to SI first.
The returned dictionary is the single source for both the interface and the PDF,
so the report always matches the values shown on screen.
"""

from .geometry import area_distortion_warning, crs_label, polygon_area_m2, to_wgs84
from .rational import FREQUENCY_FACTOR_SOURCE, RATIONAL_MAX_AREA_M2, RUNOFF_COEFFICIENTS, composite_runoff_coefficient, parse_land_cover, rational_peak_flow, us_unit_factor
from .time_of_concentration import MINIMUM_RATIONAL_TC_MINUTES, time_of_concentration
from .units import QUANTITIES, DisplayUnits, normalize_unit_system
from . import TOOL_NAME, TOOL_VERSION


ROAD_TYPE_RETURN_PERIODS = {"local": 25, "collector": 50, "arterial": 100}
ROAD_TYPE_LABELS = {"local": "Local road", "collector": "Collector", "arterial": "Arterial"}
SUPPORTED_RETURN_PERIODS = [2, 5, 10, 25, 50, 100]
FLOW_DIGITS = {"US": 1, "SI": 2}


def number(value, name, allow_empty=False):

    empty = value is None or value == ""

    if empty and allow_empty: return None

    invalid = empty or isinstance(value, bool) or not isinstance(value, (int, float, str))

    if invalid: raise ValueError(f"{name} is required.")

    try:

        return float(value)

    except ValueError as error:

        raise ValueError(f"{name} must be a number.") from error


def convert_segment(segment, units):
    """
    Convert one flow-path segment from display units to SI.
    """

    kind = segment.get("type")
    converted = {"type": kind}
    converted["length"] = units.to_si("length", number(segment.get("length"), f"{kind} flow length"))
    converted["slope"] = number(segment.get("slope"), f"{kind} flow slope")

    if kind in {"sheet", "channel"}: converted["n"] = number(segment.get("n"), f"{kind} flow Manning's n")

    if kind == "shallow": converted["surface"] = segment.get("surface", "unpaved")

    if kind == "channel": converted["hydraulicRadius"] = units.to_si("hydraulic_radius", number(segment.get("hydraulicRadius"), "Channel hydraulic radius"))

    return converted


def drainage_area(watershed, units, warnings):

    watershed = watershed or {}
    source = watershed.get("source", "manual")
    polygon = watershed.get("polygon")

    if source == "measured":

        definition = watershed.get("crs")

        if not polygon or not definition: raise ValueError("Measure the watershed with Measure → Area, then choose Use measured area.")

        area_m2 = polygon_area_m2(polygon, definition)
        distortion = area_distortion_warning(definition)

        if distortion: warnings.append(distortion)

        description = f"Measured polygon in {crs_label(definition)} ({len(polygon)} vertices), planar area"

        return area_m2, description

    area = number(watershed.get("area"), "Drainage area")

    if area <= 0: raise ValueError("Drainage area must be greater than zero.")

    if polygon: warnings.append("The drainage area was entered manually; the boundary drawn on the location map may not match it.")

    return units.to_si("area", area), "Entered by user"


def land_cover_warnings(entries, rows):

    ranges = {key: (low, high) for key, _, low, high in RUNOFF_COEFFICIENTS}
    warnings = []

    for entry, row in zip(entries, rows):

        limits = ranges.get(row.get("key"))
        outside_range = limits is not None and not limits[0] <= entry.runoff_coefficient <= limits[1]

        if outside_range: warnings.append(f"Runoff coefficient {entry.runoff_coefficient:.2f} for '{entry.label}' is outside the HEC-22 range {limits[0]:.2f}–{limits[1]:.2f}.")

    return warnings


def rainfall_depth_for_sheet_flow(storm, units, idf_table):
    """
    Find the 2-year 24-hour rainfall P2 that TR-55 sheet flow needs.
    """

    entered = number(storm.get("p2Depth"), "2-year 24-hour rainfall", allow_empty=True)

    if entered is not None: return units.to_si("depth", entered), "Entered by user"

    table_has_value = idf_table is not None and idf_table.has_return_period(2) and idf_table.durations[-1] >= 1440

    if table_has_value: return idf_table.depth_mm(2, 1440), f"{idf_table.source} (2-year, 24-hour)"

    return None, None


def design_intensity(storm, return_period, duration, units, idf_table, warnings):

    override = number(storm.get("intensityOverride"), "Rainfall intensity override", allow_empty=True)

    if override is not None:

        reason = str(storm.get("intensityOverrideReason") or "").strip()

        if not reason: raise ValueError("Enter a reason for overriding the rainfall intensity; it is printed in the report.")

        intensity = units.to_si("intensity", override)
        warnings.append(f"Rainfall intensity overridden by the user ({reason}).")

        return {"intensity": intensity, "source": f"Entered by user: {reason}", "overridden": True, "lower": None, "upper": None}

    if idf_table is None: raise ValueError("No rainfall table found. Add an IDF CSV to data/rainfall/ in the project folder, or enter the intensity manually.")

    interpolated = idf_table.intensity(return_period, duration)
    lower = {"duration": interpolated.lower[0], "intensity": interpolated.lower[1]}
    upper = {"duration": interpolated.upper[0], "intensity": interpolated.upper[1]}
    source = f"{idf_table.source} ({idf_table.units} as confirmed by the user)"

    return {"intensity": interpolated.intensity, "source": source, "overridden": False, "lower": lower if interpolated.interpolated else None, "upper": upper if interpolated.interpolated else None}


def idf_curves(idf_table, units):

    if idf_table is None: return None

    curves = []

    for period in idf_table.return_periods:

        values = idf_table.series(period)
        points = [[duration, units.from_si("intensity", value)] for duration, value in zip(idf_table.durations, values) if value is not None]
        curves.append({"returnPeriod": period, "points": points})

    return {"source": idf_table.source, "units": units.label("intensity"), "curves": curves}


def location_details(outlet):

    if not outlet: return None

    x = outlet.get("x")
    y = outlet.get("y")
    definition = outlet.get("crs")
    missing_coordinates = x is None or y is None or not definition

    if missing_coordinates: return None

    longitude, latitude = to_wgs84([(float(x), float(y))], definition)[0]

    return {"x": float(x), "y": float(y), "crs": crs_label(definition), "longitude": longitude, "latitude": latitude}


def design_rational(inputs, idf_table=None):
    """
    Return every value, step, warning and assumption of a Rational Method design.
    """

    inputs = inputs or {}
    project = inputs.get("project") or {}
    unit_system = normalize_unit_system(project.get("unitSystem"))
    units = DisplayUnits(unit_system)
    warnings = []
    assumptions = []

    area_m2, area_source = drainage_area(inputs.get("watershed"), units, warnings)
    land_cover_rows = inputs.get("landCover") or []
    entries = parse_land_cover(land_cover_rows)
    C = composite_runoff_coefficient(entries)
    warnings.extend(land_cover_warnings(entries, land_cover_rows))

    road_type = project.get("roadType") or "local"
    storm = inputs.get("storm") or {}
    default_period = ROAD_TYPE_RETURN_PERIODS.get(road_type, 25)
    return_period = number(storm.get("returnPeriod") or default_period, "Design return period")

    if return_period <= 0: raise ValueError("Design return period must be positive.")

    flow_path = inputs.get("flowPath") or {}
    segments = [convert_segment(segment, units) for segment in flow_path.get("segments") or []]
    P2_mm, P2_source = rainfall_depth_for_sheet_flow(storm, units, idf_table)
    needs_sheet_rainfall = any(segment["type"] == "sheet" for segment in segments) and P2_mm is None

    if needs_sheet_rainfall: raise ValueError("Sheet flow needs the 2-year 24-hour rainfall depth. Enter it, or use a rainfall table that includes the 2-year 24-hour value.")

    Tc = time_of_concentration(segments, P2_mm, flow_path.get("overrideMinutes"), flow_path.get("overrideReason"))
    warnings.extend(Tc.warnings)
    rainfall = design_intensity(storm, return_period, Tc.used_minutes, units, idf_table, warnings)
    peak = rational_peak_flow(C, rainfall["intensity"], area_m2, return_period)

    exceeds_rational_range = area_m2 > RATIONAL_MAX_AREA_M2

    if exceeds_rational_range: warnings.append(f"Drainage area {units.text('area', area_m2)} exceeds the about 80 ha (200 ac) recommended for the Rational Method. Consider the NRCS TR-55 method (not available in this version).")

    if peak.capped: warnings.append(f"Cf × C = {peak.C * peak.Cf:.3f} exceeds 1.0 and was limited to 1.0 (HEC-22).")

    if Tc.minimum_applied: assumptions.append(f"Computed Tc {Tc.computed_minutes:.1f} min is below the {MINIMUM_RATIONAL_TC_MINUTES:.0f}-minute minimum for the Rational Method; {MINIMUM_RATIONAL_TC_MINUTES:.0f} min was used.")

    assumptions.extend([
        "Rational Method: rainfall intensity is uniform over the drainage area for a duration equal to the time of concentration.",
        f"Frequency factor Cf from {FREQUENCY_FACTOR_SOURCE}; the product Cf × C is limited to 1.0.",
        "Default runoff coefficients are the midpoints of the HEC-22 Table 3-1 ranges; values entered by the user are labelled as such.",
        "Time of concentration by the NRCS TR-55 segmental method (sheet, shallow concentrated and channel flow).",
        "Rainfall intensity is interpolated linearly between tabulated durations on log–log axes; values are not extrapolated.",
        "Calculations are performed in SI units and converted for display; US results include the exact 1.008 acre·in/h to ft³/s factor.",
    ])

    if area_source != "Entered by user": assumptions.append("Drainage area is the planar area of the measured polygon in the projected map CRS; it was not delineated from a DEM.")

    tc_segments = []

    for segment in Tc.segments:

        tc_segments.append({
            "kind": segment.kind,
            "length": units.from_si("length", segment.length),
            "slope": segment.slope,
            "velocity": units.from_si("velocity", segment.velocity),
            "minutes": segment.minutes,
            "equation": segment.equation,
            "parameters": segment.parameters,
        })

    total_display_area = units.from_si("area", area_m2)
    land_cover = []

    for entry in entries:

        entry_area = total_display_area * entry.percent / 100
        land_cover.append({"label": entry.label, "c": entry.runoff_coefficient, "percent": entry.percent, "area": entry_area, "source": entry.source})

    Q_display = units.from_si("flow", peak.Q_peak)
    intensity_display = units.from_si("intensity", rainfall["intensity"])
    unit_factor = us_unit_factor() if unit_system == "US" else 1 / 360
    unit_factor_text = f"{unit_factor:.4f}" if unit_system == "US" else "1/360"
    substitution = f"Q = {unit_factor_text} × {peak.CCf:.3f} × {intensity_display:.2f} {units.label('intensity')} × {total_display_area:.3f} {units.label('area')}"
    flow_digits = FLOW_DIGITS[unit_system]

    lower = rainfall["lower"]
    upper = rainfall["upper"]
    interpolation = None

    if lower and upper:

        interpolation = {"lower": {"duration": lower["duration"], "intensity": units.from_si("intensity", lower["intensity"])}, "upper": {"duration": upper["duration"], "intensity": units.from_si("intensity", upper["intensity"])}}

    labels = {quantity: units.label(quantity) for quantity in QUANTITIES}

    result = {
        "tool": {"name": TOOL_NAME, "version": TOOL_VERSION},
        "unitSystem": unit_system,
        "units": labels,
        "project": {
            "name": str(project.get("name") or "").strip(),
            "title": str(project.get("title") or project.get("name") or "").strip(),
            "preparedBy": str(project.get("preparedBy") or "").strip(),
            "date": str(project.get("date") or "").strip(),
            "notes": str(project.get("notes") or "").strip(),
            "roadType": road_type,
            "roadTypeLabel": ROAD_TYPE_LABELS.get(road_type, road_type),
        },
        "location": location_details(inputs.get("outlet")),
        "watershed": {
            "area": total_display_area,
            "areaSI": area_m2,
            "areaSource": area_source,
            "polygon": (inputs.get("watershed") or {}).get("polygon"),
            "crs": (inputs.get("watershed") or {}).get("crs"),
            "flowLength": units.from_si("length", Tc.flow_length) if Tc.segments else None,
            "averageSlope": Tc.average_slope,
        },
        "landCover": {"rows": land_cover, "C": C},
        "tc": {
            "segments": tc_segments,
            "computed": Tc.computed_minutes if Tc.segments else None,
            "used": Tc.used_minutes,
            "minimumApplied": Tc.minimum_applied,
            "overridden": Tc.overridden,
            "overrideReason": Tc.override_reason,
            "P2": units.from_si("depth", P2_mm) if P2_mm is not None else None,
            "P2Source": P2_source,
        },
        "storm": {
            "returnPeriod": return_period,
            "defaultReturnPeriod": default_period,
            "duration": Tc.used_minutes,
            "intensity": intensity_display,
            "source": rainfall["source"],
            "overridden": rainfall["overridden"],
            "interpolation": interpolation,
        },
        "peak": {
            "Q": Q_display,
            "QSI": peak.Q_peak,
            "QText": f"{Q_display:,.{flow_digits}f} {units.label('flow')}",
            "C": peak.C,
            "Cf": peak.Cf,
            "CCf": peak.CCf,
            "capped": peak.capped,
            "unitFactor": unit_factor,
            "equation": "Q = Ku × (Cf C) × i × A",
            "substitution": substitution,
        },
        "idf": idf_curves(idf_table, units),
        "warnings": warnings,
        "assumptions": assumptions,
    }

    return result
