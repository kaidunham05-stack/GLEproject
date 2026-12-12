"""
Size a circular storm drain pipe for the design peak flow with Manning's equation.

WisDOT FDM 13-25-35.3 sizes storm sewers by full-flow capacity: with the slope set, the
next standard size that carries the design flow flowing full is chosen. A pipe should
not run between 0.8 full and full, the full-flow velocity should be at least 2.5 ft/s
(3 ft/s preferred), and each pipe role has a minimum diameter (FDM 13-25-15.4). Those
limits and the pipe sizes and n values come only from the reference CSVs.

All values are SI internally (m, m³/s, m/s); nothing here depends on Flask or the browser.
"""

from math import acos, cos, pi, sin, sqrt

from .units import METERS_PER_FOOT


METERS_PER_INCH = 0.0254


def diameter_label(inches, material, unit_system):

    dimension = f"{inches:g} in" if unit_system == "US" else f"{inches * 25.4:.0f} mm"

    return f"{dimension} {material}"


def full_flow(diameter, n, slope):
    """
    Full-flow capacity (m³/s) and velocity (m/s) of a circular pipe by Manning: Q = (1/n) A R^(2/3) S^(1/2).
    """

    area = pi * diameter ** 2 / 4
    velocity = (diameter / 4) ** (2 / 3) * sqrt(slope) / n

    return area * velocity, velocity


def required_diameter(flow, n, slope):
    """
    Diameter (m) that carries ``flow`` exactly flowing full: D = (4^(5/3) n Q / (π S^(1/2)))^(3/8).
    """

    return (4 ** (5 / 3) * n * flow / (pi * sqrt(slope))) ** (3 / 8)


def partial_flow(diameter, n, slope, flow):
    """
    Normal depth (m) and velocity (m/s) of ``flow`` in a circular pipe, or None when it exceeds the gravity capacity.

    The central angle θ of the wetted segment gives A = D²(θ − sin θ)/8 and
    P = Dθ/2; θ is found by bisection, since Q rises with depth up to about 0.94 D.
    """

    def discharge(theta):

        area = diameter ** 2 * (theta - sin(theta)) / 8
        perimeter = diameter * theta / 2

        return area * (area / perimeter) ** (2 / 3) * sqrt(slope) / n, area

    peak_theta = 2 * acos(1 - 2 * 0.938)

    if flow > discharge(peak_theta)[0]: return None

    low, high = 1e-6, peak_theta

    for _ in range(80):

        middle = (low + high) / 2

        if discharge(middle)[0] < flow: low = middle

        else: high = middle

    theta = (low + high) / 2
    _, area = discharge(theta)

    return diameter * (1 - cos(theta / 2)) / 2, flow / area


def minimum_slope(diameter, n, velocity):
    """
    Slope at which the pipe's full-flow velocity equals ``velocity``: S = (V n / R^(2/3))².
    """

    return (velocity * n / (diameter / 4) ** (2 / 3)) ** 2


def size_storm_drain(pipe, design_flow, check_flows, units, criteria, sizes):
    """
    Pick the smallest listed pipe that meets the criteria, or check a chosen size.

    ``pipe`` holds material, slope (rise/run), optional diameter (inches) and length in
    display units. ``check_flows`` are ``(return period, Q m³/s or None)`` pairs.
    Returns a result dict in display units with every size tried, the checks and warnings.
    """

    material = str(pipe.get("material") or "RCP")
    listed = sorted((entry for entry in sizes if entry["material"] == material), key=lambda entry: entry["diameter_in"])

    if not listed: raise ValueError(f"Storm drain: no {material} sizes in reference/storm_drains/pipe_sizes.csv.")

    try:

        slope = float(pipe.get("slope"))

    except (TypeError, ValueError):

        raise ValueError("Storm drain: enter the pipe slope (rise/run), or place the pipe on the map to read it from LiDAR.") from None

    if not 0 < slope < 0.5: raise ValueError("Storm drain: the slope must be between 0 and 0.5 (rise/run). A flat or adverse pipe cannot carry gravity flow.")

    n = listed[0]["mannings_n"]
    minimum_inches = criteria["min_diameter_in"]
    feet_per_second = lambda value: value / METERS_PER_FOOT
    to_si_velocity = lambda value: value * METERS_PER_FOOT
    required = required_diameter(design_flow, n, slope)
    chosen_inches = pipe.get("diameter")
    rows = []
    selected = None

    for entry in listed:

        diameter = entry["diameter_in"] * METERS_PER_INCH
        capacity, velocity = full_flow(diameter, entry["mannings_n"], slope)
        depth = partial_flow(diameter, entry["mannings_n"], slope, design_flow)
        depth_ratio = depth[0] / diameter if depth else None
        reasons = []

        if entry["diameter_in"] < minimum_inches: reasons.append(f"below the {minimum_inches:g} in. minimum for a {criteria['pipe_role'].lower()}")

        if capacity < design_flow: reasons.append("full-flow capacity is less than the design flow")

        elif depth_ratio is None or depth_ratio > criteria["max_depth_ratio"]: reasons.append(f"would run more than {criteria['max_depth_ratio']:.1f} full")

        if feet_per_second(velocity) < criteria["min_full_velocity_fps"]: reasons.append(f"full-flow velocity below {criteria['min_full_velocity_fps']:g} ft/s")

        row = {
            "diameterIn": entry["diameter_in"],
            "label": diameter_label(entry["diameter_in"], material, units.system),
            "capacity": units.from_si("flow", capacity),
            "fullVelocity": units.from_si("velocity", velocity),
            "depthRatio": depth_ratio,
            "designVelocity": units.from_si("velocity", depth[1]) if depth else None,
            "passes": not reasons,
            "reasons": reasons,
            "n": entry["mannings_n"],
            "source": entry["source"],
        }
        rows.append(row)
        wanted = chosen_inches not in (None, "", "auto") and float(chosen_inches) == entry["diameter_in"]

        if wanted or (selected is None and chosen_inches in (None, "", "auto") and not reasons): selected = row

    warnings = []
    automatic = chosen_inches in (None, "", "auto")

    if selected is None and automatic:

        raise ValueError(f"Storm drain: no listed {material} pipe up to {listed[-1]['diameter_in']} in. carries {units.text('flow', design_flow)} at slope {slope:.4f} within the criteria. Steepen the pipe, split the flow, or use a box section.")

    if selected is None: raise ValueError(f"Storm drain: {chosen_inches} in. is not a listed {material} size.")

    if not selected["passes"]: warnings.append(f"The chosen {selected['label']} pipe does not meet the criteria: {'; '.join(selected['reasons'])}.")

    diameter_si = selected["diameterIn"] * METERS_PER_INCH
    capacity_si, velocity_si = full_flow(diameter_si, selected["n"], slope)

    if feet_per_second(velocity_si) < criteria["preferred_full_velocity_fps"]: warnings.append(f"Full-flow velocity {units.text('velocity', velocity_si)} is below the preferred {criteria['preferred_full_velocity_fps']:g} ft/s; solids may settle. Steepen the pipe if possible (minimum slope for {criteria['preferred_full_velocity_fps']:g} ft/s: {minimum_slope(diameter_si, selected['n'], to_si_velocity(criteria['preferred_full_velocity_fps'])):.4f}).")

    if feet_per_second(velocity_si) > criteria["max_full_velocity_fps"]: warnings.append(f"Full-flow velocity {units.text('velocity', velocity_si)} exceeds {criteria['max_full_velocity_fps']:g} ft/s; check abrasion and outlet protection.")

    checks = []

    for period, flow in check_flows:

        if flow is None:

            checks.append({"returnPeriod": period, "Q": None, "status": "No rainfall for this storm"})
            continue

        fits = flow <= capacity_si
        checks.append({"returnPeriod": period, "Q": units.from_si("flow", flow), "status": "Within full-flow capacity" if fits else "Exceeds capacity: pipe surcharges (pressure flow)"})

        if not fits: warnings.append(f"The {period:g}-year flow {units.text('flow', flow)} exceeds the pipe's full-flow capacity; it would surcharge. FDM 13-25-45 requires the hydraulic grade line to stay 1 ft below grates and covers, which this tool does not check.")

    return {
        "material": material,
        "role": criteria["pipe_role"],
        "slope": slope,
        "n": selected["n"],
        "nSource": selected["source"],
        "designFlow": units.from_si("flow", design_flow),
        "requiredDiameterIn": required / METERS_PER_INCH,
        "requiredDiameterText": f"{required / METERS_PER_INCH:.1f} in" if units.system == "US" else f"{required * 1000:.0f} mm",
        "selected": selected,
        "automatic": automatic,
        "capacity": units.from_si("flow", capacity_si),
        "fullVelocity": units.from_si("velocity", velocity_si),
        "minimumSlope": minimum_slope(diameter_si, selected["n"], to_si_velocity(criteria["min_full_velocity_fps"])),
        "checks": checks,
        "rows": rows,
        "criteria": {key: criteria[key] for key in ("min_diameter_in", "min_full_velocity_fps", "preferred_full_velocity_fps", "max_full_velocity_fps", "max_depth_ratio", "design_return_period_yr", "check_return_period_yr")},
        "criteriaSource": criteria["source"],
        "warnings": warnings,
    }
