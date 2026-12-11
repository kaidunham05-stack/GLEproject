"""
Combine drainage area, land cover, Tc and rainfall into a Rational Method design.

Inputs arrive in the user's display unit system and are converted to SI first.
The returned dictionary is the single source for both the interface and the PDF,
so the report always matches the values shown on screen.
"""

from math import asin, cos, isfinite, radians, sin, sqrt

from .geometry import area_distortion_warning, crs_label, edge_lengths_m, polygon_area_m2, to_wgs84
from .landcover import composite_curve_number, land_cover_color
from .rational import RATIONAL_MAX_AREA_M2, composite_runoff_coefficient, parse_land_cover, rational_peak_flow, us_unit_factor
from .sizing import culvert_requested, size_culvert
from .storm_drain import size_storm_drain
from .time_of_concentration import MINIMUM_RATIONAL_TC_MINUTES, time_of_concentration
from .units import QUANTITIES, DisplayUnits, normalize_unit_system
from . import TOOL_NAME, TOOL_VERSION


SUPPORTED_RETURN_PERIODS = [2, 5, 10, 25, 50, 100]
FLOW_DIGITS = {"US": 1, "SI": 2}
RAINFALL_POINT_WARNING_KM = 10 * 1.609344
# Road class keys saved by the first version of the workflow (culvert-project.json).
LEGACY_ROAD_CLASSES = {"local": "Local road", "collector": "Collector", "arterial": "Arterial"}
EARTH_RADIUS_KM = 6371.0
LONGEST_REPORTED_DURATION = 1440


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


def land_cover_warnings(entries, rows, reference):
    """
    Flag C values that differ from, or fall outside, the cited reference table.
    """

    warnings = []

    for entry, row in zip(entries, rows):

        listed = reference.coefficient(row.get("key") or row.get("label"))

        if listed is None:

            warnings.append(f"Runoff coefficient {entry.runoff_coefficient:.2f} for '{entry.label}' is not from the reference table (entered by user).")
            continue

        outside_range = listed["low"] is not None and not listed["low"] <= entry.runoff_coefficient <= listed["high"]
        edited = listed["c"] is not None and abs(listed["c"] - entry.runoff_coefficient) > 1e-9

        if outside_range:

            warnings.append(f"Runoff coefficient {entry.runoff_coefficient:.2f} for '{entry.label}' is outside the cited range {listed['low']:.2f}–{listed['high']:.2f}.")

        elif edited:

            warnings.append(f"Runoff coefficient for '{entry.label}' was changed from the reference value {listed['c']:.2f} to {entry.runoff_coefficient:.2f} by the user.")

    return warnings


def flow_path_lines(flow_path):
    """
    Traced flow-path lines for the report map: one ``{"kind", "path"}`` per segment drawn with Measure → Distance.
    """

    lines = []

    for segment in (flow_path or {}).get("segments") or []:

        path = segment.get("path") if isinstance(segment, dict) else None

        if not isinstance(path, list) or len(path) < 2: continue

        try:

            points = [[float(point[0]), float(point[1])] for point in path[:2000]]

        except (TypeError, ValueError, IndexError):

            continue

        if all(isfinite(value) for point in points for value in point): lines.append({"kind": segment.get("type"), "path": points})

    return lines


def land_cover_map(traced, watershed):
    """
    Traced land cover polygons for the report map, if they belong to this drainage area.
    """

    if not isinstance(traced, dict): return None

    polygons = traced.get("polygons")
    same_crs = traced.get("crs") and traced.get("crs") == watershed.get("crs")

    if not isinstance(polygons, list) or not polygons or not same_crs: return None

    cleaned = []

    for polygon in polygons[:4000]:

        rings = polygon.get("rings") if isinstance(polygon, dict) else None

        if not isinstance(rings, list) or not rings: continue

        cleaned.append({"landCover": str(polygon.get("landCover") or ""), "color": land_cover_color(str(polygon.get("landCover") or "")), "rings": rings})

    return {"polygons": cleaned, "crs": traced["crs"]} if cleaned else None


def curve_number_rows(entries, rows, reference, soil_group):
    """
    CN of each land cover row for the site's hydrologic soil group, and the composite CN.

    The composite is left empty, with the reason, when the soil group or any row's CN is
    missing: CN values come only from reference/hydrology/curve_numbers.csv.
    """

    if not soil_group: return {"values": [None] * len(entries), "CN": None, "hsg": None, "missing": ["Choose the hydrologic soil group of the drainage area to compute the composite CN."]}

    values = []
    missing = []

    for entry, row in zip(entries, rows):

        listed = reference.curve_number(row.get("key") or row.get("label"), soil_group)
        values.append(listed)

        if listed is None: missing.append(f"No curve number for '{entry.label}' (soil group {soil_group}) in reference/hydrology/curve_numbers.csv.")

    composite = None if missing else composite_curve_number([(listed["cn"], entry.percent) for listed, entry in zip(values, entries)])

    return {"values": values, "CN": composite, "hsg": soil_group, "missing": missing}


def distance_km(latitude_1, longitude_1, latitude_2, longitude_2):
    """
    Great-circle (haversine) distance between two WGS84 points.
    """

    delta_latitude = radians(latitude_2 - latitude_1)
    delta_longitude = radians(longitude_2 - longitude_1)
    haversine = sin(delta_latitude / 2) ** 2 + cos(radians(latitude_1)) * cos(radians(latitude_2)) * sin(delta_longitude / 2) ** 2

    return 2 * EARTH_RADIUS_KM * asin(sqrt(haversine))


def rainfall_point_warning(table, location):

    known_point = table is not None and table.latitude is not None and table.longitude is not None and location is not None

    if not known_point: return None

    separation = distance_km(table.latitude, table.longitude, location["latitude"], location["longitude"])

    if separation <= RAINFALL_POINT_WARNING_KM: return None

    return f"The culvert is {separation / 1.609344:.1f} miles from the NOAA rainfall point ({table.latitude:.4f}, {table.longitude:.4f}); download rainfall for the site (limit 10 miles)."


def rainfall_depth_for_sheet_flow(storm, units, idf_table, depth_table):
    """
    Find the 2-year 24-hour rainfall P2 that TR-55 sheet flow needs.
    """

    entered = number(storm.get("p2Depth"), "2-year 24-hour rainfall", allow_empty=True)

    if entered is not None: return units.to_si("depth", entered), "Entered by user"

    for table in (depth_table, idf_table):

        table_has_value = table is not None and table.has_return_period(2) and table.durations[-1] >= 1440

        if table_has_value: return table.depth_mm(2, 1440), f"{table.label}, 2-year 24-hour"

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
    source = f"{idf_table.label}, {idf_table.units}"

    return {"intensity": interpolated.intensity, "source": source, "overridden": False, "lower": lower if interpolated.interpolated else None, "upper": upper if interpolated.interpolated else None}


def idf_curves(idf_table, units):

    if idf_table is None: return None

    curves = []
    # NOAA files run to 1,000 years and 60 days; culvert storms need only this part.
    periods = [period for period in idf_table.return_periods if period in SUPPORTED_RETURN_PERIODS] or idf_table.return_periods

    for period in periods:

        values = idf_table.series(period)
        points = [[duration, units.from_si("intensity", value)] for duration, value in zip(idf_table.durations, values) if value is not None and duration <= LONGEST_REPORTED_DURATION]
        curves.append({"returnPeriod": period, "points": points})

    return {"source": idf_table.source, "units": units.label("intensity"), "curves": curves}


def rainfall_grid(table, units, quantity):
    """
    Tabulated intensity or depth by duration and return period, for the report.
    """

    if table is None: return None

    periods = [period for period in table.return_periods if period in SUPPORTED_RETURN_PERIODS]
    rows = []

    for index, duration in enumerate(table.durations):

        if duration > LONGEST_REPORTED_DURATION: break

        intensities = [table.series(period)[index] for period in periods]
        hours = duration / 60 if quantity == "depth" else 1
        rows.append({"duration": duration, "values": [None if value is None else units.from_si(quantity, value * hours) for value in intensities]})

    return {"source": table.label, "periods": periods, "rows": rows} if periods else None


def location_details(outlet):

    if not outlet: return None

    x = outlet.get("x")
    y = outlet.get("y")
    definition = outlet.get("crs")
    missing_coordinates = x is None or y is None or not definition

    if missing_coordinates: return None

    longitude, latitude = to_wgs84([(float(x), float(y))], definition)[0]

    return {"x": float(x), "y": float(y), "crs": crs_label(definition), "longitude": longitude, "latitude": latitude}


def check_storm_flows(return_period, criteria, rainfall, idf_table, duration, C, area_m2, reference):
    """
    Peak flows for the next larger storm and the criteria's check storm (FDM 13-10-1.4.2).
    """

    larger = [period for period in SUPPORTED_RETURN_PERIODS if period > return_period]
    periods = sorted({*larger[:1], *[period for period in larger if period == criteria["check_return_period_yr"]]})
    flows = []

    for period in periods:

        available = not rainfall["overridden"] and idf_table is not None and idf_table.has_return_period(period)

        if not available:

            flows.append((period, None))
            continue

        intensity = idf_table.intensity(period, duration).intensity
        flows.append((period, rational_peak_flow(C, intensity, area_m2, reference.frequency_factor(period)["cf"]).Q_peak))

    return flows


def culvert_result(culvert, peak, criteria, check_flows, units, reference):
    """
    Size the culvert, or explain why it cannot be sized without blocking the peak flow.
    """

    if not culvert_requested(culvert): return None

    try:

        if criteria["placeholder"]: raise ValueError(f"Culvert step: the design limits for '{criteria['road_class']}' are PLACEHOLDER values. Add sourced limits to reference/criteria/design_criteria.csv.")

        return size_culvert(culvert, peak.Q_peak, check_flows(), units, criteria, reference)

    except ValueError as error:

        return {"error": str(error)}


def storm_drain_result(pipe, peak, return_period, rainfall, idf_table, duration, C, area_m2, units, reference):
    """
    Size a storm drain pipe for the peak flow, or explain why it cannot be sized.
    """

    pipe = pipe or {}

    try:

        role = str(pipe.get("role") or "Trunk lateral")
        criteria = reference.storm_drain_role(role)

        if criteria is None: raise ValueError(f"Storm drain: '{role}' is not in reference/criteria/storm_drain_criteria.csv.")

        if criteria["placeholder"]: raise ValueError(f"Storm drain: the criteria for '{role}' are PLACEHOLDER values. Add sourced limits to reference/criteria/storm_drain_criteria.csv.")

        if not reference.pipe_sizes: raise ValueError("Storm drain: reference/storm_drains/pipe_sizes.csv is missing.")

        check_period = criteria["check_return_period_yr"]
        check_flows = [] if check_period <= return_period else check_storm_flows(return_period, {"check_return_period_yr": check_period}, rainfall, idf_table, duration, C, area_m2, reference)
        result = size_storm_drain(pipe, peak.Q_peak, [entry for entry in check_flows if entry[0] == check_period], units, criteria, reference.pipe_sizes)

        if return_period < criteria["design_return_period_yr"]: result["warnings"].append(f"The design storm ({return_period:g}-year) is smaller than the {criteria['design_return_period_yr']:g}-year storm WisDOT uses for storm sewers on urban streets (FDM 13-25-20).")

        return result

    except ValueError as error:

        return {"error": str(error)}


def watershed_relief(elevation, watershed, units, warnings):
    """
    Highest, lowest and mean ground in the drainage area from the DEM, in display units.
    """

    polygon = watershed.get("polygon")
    definition = watershed.get("crs")

    if not elevation or not polygon or not definition or len(polygon) < 3: return None

    try:

        statistics = elevation.polygon_statistics(polygon, definition)

    except (ValueError, OSError) as error:

        warnings.append(f"Drainage area elevation could not be read from the DEM: {error}")

        return None

    if statistics is None: return None

    if statistics["coverage"] < 0.95: warnings.append(f"The elevation data covers only {statistics['coverage'] * 100:.0f}% of the drainage area; download elevation for the whole site.")

    return {
        "min": units.from_si("length", statistics["min"]),
        "max": units.from_si("length", statistics["max"]),
        "mean": units.from_si("length", statistics["mean"]),
        "relief": units.from_si("length", statistics["max"] - statistics["min"]),
        "source": f"{statistics['source']} ({statistics['datum']})",
    }


def design_rational(inputs, idf_table=None, reference=None, depth_table=None, elevation=None):
    """
    Return every value, step, warning and assumption of a Rational Method design.

    ``reference`` holds the cited coefficient and criteria tables; without it the
    calculation stops, because coefficients are never built into the code.
    """

    if reference is None: raise ValueError("Reference tables are missing. Add the reference/ folder (runoff coefficients, frequency factors, design criteria).")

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
    warnings.extend(land_cover_warnings(entries, land_cover_rows, reference))
    soil_group = str((inputs.get("watershed") or {}).get("hsg") or "").upper() or None
    curve_numbers = curve_number_rows(entries, land_cover_rows, reference, soil_group)

    road_class = project.get("roadType") or reference.design_criteria[0]["road_class"]
    road_class = LEGACY_ROAD_CLASSES.get(road_class, road_class)
    criteria = reference.criteria(road_class)

    if criteria is None: raise ValueError(f"Road class '{road_class}' is not in reference/criteria/design_criteria.csv.")

    storm = inputs.get("storm") or {}
    default_period = criteria["design_return_period_yr"]

    if criteria["placeholder"]: warnings.append(f"Design criteria for '{road_class}' are a PLACEHOLDER row ({criteria['source']}); the {default_period:g}-year default is not yet confirmed.")
    return_period = number(storm.get("returnPeriod") or default_period, "Design return period")

    if return_period <= 0: raise ValueError("Design return period must be positive.")

    flow_path = inputs.get("flowPath") or {}
    segments = [convert_segment(segment, units) for segment in flow_path.get("segments") or []]
    P2_mm, P2_source = rainfall_depth_for_sheet_flow(storm, units, idf_table, depth_table)
    needs_sheet_rainfall = any(segment["type"] == "sheet" for segment in segments) and P2_mm is None

    if needs_sheet_rainfall: raise ValueError("Sheet flow needs the 2-year 24-hour rainfall depth. Enter it, or use a rainfall table that includes the 2-year 24-hour value.")

    Tc = time_of_concentration(segments, P2_mm, flow_path.get("overrideMinutes"), flow_path.get("overrideReason"))
    warnings.extend(Tc.warnings)
    rainfall = design_intensity(storm, return_period, Tc.used_minutes, units, idf_table, warnings)
    frequency = reference.frequency_factor(return_period)
    peak = rational_peak_flow(C, rainfall["intensity"], area_m2, frequency["cf"])
    check_flows = lambda: check_storm_flows(return_period, criteria, rainfall, idf_table, Tc.used_minutes, C, area_m2, reference)
    storm_drain_mode = inputs.get("structure") == "stormDrain"
    culvert = None if storm_drain_mode else culvert_result(inputs.get("culvert"), peak, criteria, check_flows, units, reference)
    storm_drain = storm_drain_result(inputs.get("stormDrain"), peak, return_period, rainfall, idf_table, Tc.used_minutes, C, area_m2, units, reference) if storm_drain_mode else None

    sample_rainfall = any(table is not None and "synthetic" in table.source.lower() for table in (idf_table, depth_table)) and not rainfall["overridden"]

    if sample_rainfall: warnings.append("Rainfall is the synthetic sample table, not NOAA Atlas 14 data. Do not use the results for a real site.")

    location = location_details(inputs.get("outlet"))
    distance_warning = rainfall_point_warning(idf_table, location)

    if distance_warning: warnings.append(distance_warning)

    if return_period != default_period:

        reason = str(storm.get("returnPeriodReason") or "").strip()
        warnings.append(f"Design return period {return_period:g} years differs from the {default_period:g}-year criteria for {road_class}" + (f" ({reason})." if reason else "; no reason entered."))

    exceeds_rational_range = area_m2 > RATIONAL_MAX_AREA_M2

    if exceeds_rational_range: warnings.append(f"Drainage area {units.text('area', area_m2)} exceeds the 200 ac (81 ha) maximum for the Rational Method. Use the NRCS TR-55 method (not available in this version).")

    if peak.capped: warnings.append(f"Cf × C = {peak.C * peak.Cf:.3f} exceeds 1.0 and was limited to 1.0 (HEC-22).")

    if Tc.minimum_applied: assumptions.append(f"Computed Tc {Tc.computed_minutes:.1f} min is below the {MINIMUM_RATIONAL_TC_MINUTES:.0f}-minute minimum for the Rational Method; {MINIMUM_RATIONAL_TC_MINUTES:.0f} min was used.")

    assumptions.extend([
        "Rational Method: rainfall intensity is uniform over the drainage area for a duration equal to the time of concentration.",
        f"Frequency factor Cf = {frequency['cf']:.2f} from {frequency['source']}; the product Cf × C is limited to 1.0.",
        "Runoff coefficients come from reference/hydrology/runoff_coefficients.csv with the source of each row; values entered by the user are labelled as such.",
        "Time of concentration by the NRCS TR-55 segmental method (sheet, shallow concentrated and channel flow).",
        "Rainfall intensity is interpolated linearly between tabulated durations on log–log axes; values are not extrapolated.",
        "Calculations are performed in SI units and converted for display; US results include the exact 1.008 acre·in/h to ft³/s factor.",
    ])

    culvert_sized = culvert is not None and "error" not in culvert

    if culvert_sized:

        warnings.extend(culvert["warnings"])
        assumptions.extend([
            "Culvert headwater by FHWA HDS-5: the larger of inlet control and outlet control, with outlet control by the full-flow approximation h0 = max(TW, (dc + D) / 2).",
            "Flow divides equally between identical barrels, and the headwater pool has no velocity head or storage. Flow over the road is not modelled.",
            "Pipe cover, wall thickness, structural strength, debris, ice and fish passage are not checked.",
        ])

    if storm_drain is not None and "error" not in storm_drain:

        warnings.extend(storm_drain["warnings"])
        assumptions.extend([
            "Storm drain sized by Manning's equation for a circular pipe flowing full, Q = (1/n) A R^(2/3) S^(1/2), choosing the smallest listed size that carries the design flow and runs no more than 0.8 full (WisDOT FDM 13-25-35).",
            "Uniform flow at the pipe slope; inlet, junction and manhole losses, the hydraulic grade line and pipe cover are not checked. The pipe carries the whole drainage area's peak flow at the design point.",
        ])

    culvert_input = inputs.get("culvert") or {}
    elevation_source = str(culvert_input.get("elevationSource") or "").strip()

    if elevation_source and not culvert_input.get("surveyed"): assumptions.append(f"Culvert length, slope, inlet invert and road elevation were estimated from LiDAR bare-earth ground ({elevation_source}): the inverts are the ground at each culvert end and the road elevation is the highest ground between them. Survey them before final design.")

    if curve_numbers["CN"] is not None: assumptions.append(f"Composite curve number CN = Σ(CNᵢ × Aᵢ) / ΣAᵢ for hydrologic soil group {curve_numbers['hsg']}, with CN from reference/hydrology/curve_numbers.csv (TR-55 Tables 2-2a to 2-2c). CN is reported for the NRCS method; the peak flow here uses the Rational Method.")

    if land_cover_map(inputs.get("landCoverMap"), inputs.get("watershed") or {}): assumptions.append("Land cover was recognized automatically from the aerial imagery (vegetation index and texture) and then checked and edited by the user; it should be field-checked.")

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

    for entry, curve in zip(entries, curve_numbers["values"]):

        entry_area = total_display_area * entry.percent / 100
        land_cover.append({"label": entry.label, "c": entry.runoff_coefficient, "cn": curve["cn"] if curve else None, "cnSource": curve["source"] if curve else None, "percent": entry.percent, "area": entry_area, "source": entry.source})

    Q_display = units.from_si("flow", peak.Q_peak)
    intensity_display = units.from_si("intensity", rainfall["intensity"])
    unit_factor = us_unit_factor() if unit_system == "US" else 1 / 360
    unit_factor_text = f"{unit_factor:.4f}" if unit_system == "US" else "1/360"
    substitution = f"Q = {unit_factor_text} × {peak.CCf:.3f} × {intensity_display:.2f} {units.label('intensity')} × {total_display_area:.2f} {units.label('area')}"
    flow_digits = FLOW_DIGITS[unit_system]

    lower = rainfall["lower"]
    upper = rainfall["upper"]
    interpolation = None

    if lower and upper:

        interpolation = {"lower": {"duration": lower["duration"], "intensity": units.from_si("intensity", lower["intensity"])}, "upper": {"duration": upper["duration"], "intensity": units.from_si("intensity", upper["intensity"])}}

    labels = {quantity: units.label(quantity) for quantity in QUANTITIES}
    watershed_input = inputs.get("watershed") or {}
    boundary = watershed_input.get("polygon")
    edges = []

    if boundary and watershed_input.get("crs") and len(boundary) >= 3:

        lengths = edge_lengths_m(boundary, watershed_input["crs"])
        count = len(lengths)
        edges = [{"from": index + 1, "to": (index + 1) % count + 1, "length": units.from_si("length", length)} for index, length in enumerate(lengths)]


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
            "roadType": road_class,
            "roadTypeLabel": road_class,
        },
        "location": location,
        "watershed": {
            "area": total_display_area,
            "areaSI": area_m2,
            "areaSource": area_source,
            "polygon": (inputs.get("watershed") or {}).get("polygon"),
            "crs": (inputs.get("watershed") or {}).get("crs"),
            "edges": edges,
            "perimeter": sum(edge["length"] for edge in edges) if edges else None,
            "flowLength": units.from_si("length", Tc.flow_length) if Tc.segments else None,
            "elevation": watershed_relief(elevation, watershed_input, units, warnings),
            "averageSlope": Tc.average_slope,
        },
        "landCover": {"rows": land_cover, "C": C, "CN": curve_numbers["CN"], "hsg": curve_numbers["hsg"], "cnMissing": curve_numbers["missing"], "traced": land_cover_map(inputs.get("landCoverMap"), watershed_input)},
        "tc": {
            "segments": tc_segments,
            "paths": flow_path_lines(flow_path),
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
        "culvert": culvert,
        "structure": "stormDrain" if storm_drain_mode else "culvert",
        "stormDrain": storm_drain,
        "rainfallTables": {"intensity": None if rainfall["overridden"] else rainfall_grid(idf_table, units, "intensity"), "depth": rainfall_grid(depth_table, units, "depth")},
        "idf": idf_curves(idf_table, units),
        "rainfallPoint": {"latitude": idf_table.latitude, "longitude": idf_table.longitude} if idf_table is not None and idf_table.latitude is not None else None,
        "frequencySource": frequency["source"],
        "criteriaSource": criteria["source"],
        "placeholders": reference.placeholders,
        "referenceFiles": reference.files(),
        "warnings": warnings,
        "assumptions": assumptions,
    }

    return result
