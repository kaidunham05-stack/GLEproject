"""
Size a culvert: try standard sizes, apply the design criteria and check larger storms.

Inputs arrive in display units, HDS-5 runs in feet and ft³/s, and the returned
dictionary is in display units again for the interface and the PDF.
"""

from .hydraulics import Barrel, OUTLET_APPROXIMATION_LIMIT, analyze_culvert, channel_normal_depth
from .units import CUBIC_METERS_PER_CUBIC_FOOT, METERS_PER_FOOT


REQUIRED_FIELDS = [("length", "culvert length"), ("slope", "culvert slope"), ("inletInvert", "inlet invert elevation"), ("roadElevation", "road low point elevation")]
MATERIAL_LABELS = {"RCP": "reinforced concrete pipe", "CMP": "corrugated metal pipe", "RCB": "reinforced concrete box"}
MAX_BARRELS = 6
CURVE_POINTS = 24
CURVE_FLOW_MARGIN = 1.25
LARGE_RISE_FT = 15.0


def blank(value):

    return value is None or value == ""


def culvert_requested(culvert):

    return any(not blank((culvert or {}).get(key)) for key, _ in REQUIRED_FIELDS)


def read_number(culvert, key, label, positive=False):

    value = culvert.get(key)

    if blank(value): raise ValueError(f"Culvert step: enter the {label}.")

    try:

        result = float(value)

    except (TypeError, ValueError) as error:

        raise ValueError(f"Culvert step: the {label} must be a number.") from error

    finite = abs(result) < 1e9

    if not finite: raise ValueError(f"Culvert step: the {label} must be a number.")

    if positive and result <= 0: raise ValueError(f"Culvert step: the {label} must be greater than zero.")

    return result


def size_label(size, unit_system):

    if size["shape"] == "circular":

        dimension = f'{size["span_in"]:g} in' if unit_system == "US" else f'{size["span_in"] * 25.4:.0f} mm'

        return f'{dimension} {size["material"]}'

    if unit_system == "US": return f'{size["span_in"] / 12:g} × {size["rise_in"] / 12:g} ft box'

    return f'{size["span_in"] * 25.4:.0f} × {size["rise_in"] * 25.4:.0f} mm box'


def size_key(size):

    return f'{size["span_in"]:g}x{size["rise_in"]:g}'


class CulvertSizing:
    """
    One crossing's geometry, criteria and candidate sizes.
    """

    def __init__(self, culvert, units, criteria, reference):

        self.units = units
        self.criteria = criteria
        self.to_feet = 1.0 if units.system == "US" else 1 / METERS_PER_FOOT
        self.length = read_number(culvert, "length", "culvert length", positive=True) * self.to_feet
        self.slope = read_number(culvert, "slope", "culvert slope", positive=True)
        self.inlet_invert = read_number(culvert, "inletInvert", "inlet invert elevation") * self.to_feet
        self.road = read_number(culvert, "roadElevation", "road low point elevation") * self.to_feet

        if self.slope > 0.5: raise ValueError("Culvert step: enter the slope as rise over run, such as 0.01 for 1%.")

        if self.road <= self.inlet_invert: raise ValueError("Culvert step: the road low point must be higher than the inlet invert.")

        has_shoulder = not blank(culvert.get("shoulderElevation"))
        self.shoulder = read_number(culvert, "shoulderElevation", "subgrade shoulder elevation") * self.to_feet if has_shoulder else None

        shoulder_outside = has_shoulder and not self.inlet_invert < self.shoulder <= self.road

        if shoulder_outside: raise ValueError("Culvert step: the subgrade shoulder must be between the inlet invert and the road low point.")

        self.limit = self.shoulder if has_shoulder else self.road
        self.surveyed = bool(culvert.get("surveyed"))
        self.barrels = self.barrel_count(culvert)
        self.material = culvert.get("material") or "RCP"
        self.inlet_edge = culvert.get("inletEdge") or ""
        self.inlet_row, self.inlet = reference.inlet(self.material, self.inlet_edge)
        self.sizes = reference.sizes(self.material)
        self.requested_size = culvert.get("size") or "auto"
        self.read_tailwater(culvert)

    def barrel_count(self, culvert):

        count = read_number({"barrels": culvert.get("barrels") or 1}, "barrels", "number of barrels")
        valid = count == int(count) and 1 <= count <= MAX_BARRELS

        if not valid: raise ValueError(f"Culvert step: the number of barrels must be a whole number from 1 to {MAX_BARRELS}.")

        return int(count)

    def read_tailwater(self, culvert):

        self.tailwater_method = "channel" if culvert.get("tailwaterMethod") == "channel" else "depth"
        self.channel = None

        if self.tailwater_method == "depth":

            self.entered_tailwater = read_number({"depth": culvert.get("tailwater") or 0}, "depth", "tailwater depth") * self.to_feet

            if self.entered_tailwater < 0: raise ValueError("Culvert step: the tailwater depth cannot be negative.")

            return

        side_slope = read_number({"z": culvert.get("channelSideSlope") or 0}, "z", "channel side slope")

        if side_slope < 0: raise ValueError("Culvert step: the channel side slope cannot be negative.")

        self.channel = {
            "bottom_width": read_number(culvert, "channelWidth", "channel bottom width", positive=True) * self.to_feet,
            "side_slope": side_slope,
            "slope": read_number(culvert, "channelSlope", "channel slope", positive=True),
            "n": read_number(culvert, "channelN", "channel Manning's n", positive=True),
        }

    def tailwater(self, Q):

        return channel_normal_depth(Q, **self.channel) if self.channel else self.entered_tailwater

    def analyze(self, size, Q):

        barrel = Barrel(size["shape"], size["span_in"] / 12, size["rise_in"] / 12, size["n"])

        return barrel, analyze_culvert(barrel, self.inlet, Q, self.barrels, self.length, self.slope, self.tailwater(Q))

    def evaluate(self, size, Q):
        """
        Analyse one size for the design storm and list the criteria it fails.
        """

        barrel, analysis = self.analyze(size, Q)
        elevation = self.inlet_invert + analysis["hw"]
        freeboard = self.limit - elevation
        # FDM 13-15-5.5 lowers the ratio to 1.0 for barrels over 15 ft; none are listed.
        max_ratio = min(self.criteria["max_hw_over_d"], 1.0) if barrel.rise > LARGE_RISE_FT else self.criteria["max_hw_over_d"]
        reasons = []

        if self.inlet_invert + barrel.rise >= self.limit: reasons.append("does not fit under the road")

        if analysis["hwOverD"] > max_ratio + 1e-9: reasons.append(f"HW/D over {max_ratio:g}")

        if freeboard < self.criteria["min_freeboard_ft"] - 1e-9: reasons.append("headwater too high for the road")

        return {"size": size, "barrel": barrel, "analysis": analysis, "elevation": elevation, "freeboard": freeboard, "reasons": reasons, "passes": not reasons}

    def rating_curve(self, size, largest_flow):

        points = []

        for index in range(1, CURVE_POINTS + 1):

            Q = largest_flow * index / CURVE_POINTS
            _, analysis = self.analyze(size, Q)
            points.append({"Q": Q, "inlet": self.inlet_invert + analysis["inletHw"], "outlet": self.inlet_invert + analysis["outletHw"]})

        return points

    def display_length(self, feet):

        return None if feet is None else feet / self.to_feet

    def display_flow(self, Q):

        return self.units.from_si("flow", Q * CUBIC_METERS_PER_CUBIC_FOOT)

    def display_row(self, result):

        analysis = result["analysis"]
        length = self.display_length

        return {
            "key": size_key(result["size"]),
            "label": size_label(result["size"], self.units.system),
            "span": length(result["barrel"].span),
            "rise": length(result["barrel"].rise),
            "area": result["barrel"].area / self.to_feet ** 2,
            "flowPerBarrel": self.display_flow(analysis["flowPerBarrel"]),
            "inletHw": length(analysis["inletHw"]),
            "outletHw": length(analysis["outletHw"]),
            "hw": length(analysis["hw"]),
            "hwOverD": analysis["hwOverD"],
            "control": analysis["control"],
            "hwElevation": length(result["elevation"]),
            "freeboard": length(result["freeboard"]),
            "velocity": length(analysis["velocity"]),
            "criticalDepth": length(analysis["criticalDepth"]),
            "normalDepth": length(analysis["normalDepth"]),
            "outletDepth": length(analysis["outletDepth"]),
            "H": length(analysis["H"]),
            "h0": length(analysis["h0"]),
            "passes": result["passes"],
            "reasons": result["reasons"],
        }


def nearby(results, chosen):
    """
    Report a readable slice of the sizes tried: those around the chosen one.
    """

    index = results.index(chosen) if chosen else len(results) - 1

    return results[max(0, index - 4):index + 3]


def size_culvert(culvert, design_flow_si, check_flows_si, units, criteria, reference):
    """
    Return the chosen culvert, sizes tried, check storms and rating curve.

    ``check_flows_si`` is a list of ``(return period, Q in m³/s or None)``.
    """

    crossing = CulvertSizing(culvert, units, criteria, reference)
    Q = design_flow_si / CUBIC_METERS_PER_CUBIC_FOOT

    if Q <= 0: raise ValueError("Culvert step: the design peak flow must be greater than zero.")

    results = [crossing.evaluate(size, Q) for size in crossing.sizes]
    automatic = crossing.requested_size == "auto"

    if automatic:

        chosen = next((result for result in results if result["passes"]), None)

    else:

        chosen = next((result for result in results if size_key(result["size"]) == crossing.requested_size), None)

        if chosen is None: raise ValueError(f"Culvert step: size '{crossing.requested_size}' is not in reference/culverts/culvert_sizes.csv for {crossing.material}.")

    warnings = []
    checks = []
    curve = []
    velocity_limit = criteria["max_outlet_velocity_fps"]

    if chosen is None: warnings.append("No listed size passes for this crossing. Add barrels, change the shape, or raise the road.")

    if chosen is not None:

        if not chosen["passes"]: warnings.append(f'The selected culvert fails: {"; ".join(chosen["reasons"])}.')

        if chosen["analysis"]["velocity"] > velocity_limit: warnings.append(f'Outlet velocity {units.text("velocity", chosen["analysis"]["velocity"] * METERS_PER_FOOT, 1)} is above the {units.text("velocity", velocity_limit * METERS_PER_FOOT, 1)} warning level; outlet protection is needed.')

        if chosen["analysis"]["approximate"]: warnings.append(f"Outlet control with HW below {OUTLET_APPROXIMATION_LIMIT:g} D: the HDS-5 full-flow approximation is less accurate here; confirm with a backwater calculation (HY-8).")

        for period, flow in check_flows_si:

            if flow is None:

                checks.append({"returnPeriod": period, "Q": None, "hwElevation": None, "belowRoad": None})
                continue

            check = crossing.evaluate(chosen["size"], flow / CUBIC_METERS_PER_CUBIC_FOOT)
            below_road = check["elevation"] <= crossing.road
            checks.append({"returnPeriod": period, "Q": units.from_si("flow", flow), "hwElevation": crossing.display_length(check["elevation"]), "hwOverD": check["analysis"]["hwOverD"], "belowRoad": below_road})

            if not below_road: warnings.append(f"The {period:g}-year check storm would overtop the road.")

        known_flows = [flow / CUBIC_METERS_PER_CUBIC_FOOT for _, flow in check_flows_si if flow is not None]
        points = crossing.rating_curve(chosen["size"], max([Q, *known_flows]) * CURVE_FLOW_MARGIN)
        curve = [{"Q": crossing.display_flow(point["Q"]), "inlet": crossing.display_length(point["inlet"]), "outlet": crossing.display_length(point["outlet"])} for point in points]

    if any(check["Q"] is None for check in checks): warnings.append("Check storms were not evaluated for every return period because the rainfall table has no value for them or the intensity was typed in.")

    if not crossing.surveyed: warnings.append("Culvert and road elevations are assumed, not surveyed.")

    if crossing.shoulder is None: warnings.append("No subgrade shoulder elevation was entered, so headwater is checked against the road low point. WisDOT FDM 13-15-5.4 uses the subgrade shoulder, which is lower.")

    if crossing.material == "RCB": warnings.append("WisDOT sizes box culverts by Bridge Manual Chapters 8 and 29; the road class criteria used here are preliminary.")

    ordered_reference = {"inlet": crossing.inlet_row, "sizeSource": crossing.sizes[0]["source"]}
    display = crossing.display_length
    selected = crossing.display_row(chosen) if chosen else None
    barrel_text = f"({crossing.barrels}) " if crossing.barrels > 1 else ""

    return {
        "automatic": automatic,
        "label": f'{barrel_text}{selected["label"]}' if selected else None,
        "passes": bool(chosen and chosen["passes"]),
        "selected": selected,
        "candidates": [crossing.display_row(result) for result in nearby(results, chosen)],
        "checks": checks,
        "curve": curve,
        "barrels": crossing.barrels,
        "material": crossing.material,
        "materialLabel": MATERIAL_LABELS.get(crossing.material, crossing.material),
        "shape": crossing.sizes[0]["shape"],
        "n": chosen["size"]["n"] if chosen else crossing.sizes[0]["n"],
        "length": display(crossing.length),
        "slope": crossing.slope,
        "inletInvert": display(crossing.inlet_invert),
        "outletInvert": display(crossing.inlet_invert - crossing.length * crossing.slope),
        "roadElevation": display(crossing.road),
        "shoulderElevation": display(crossing.shoulder),
        "limitElevation": display(crossing.limit),
        "surveyed": crossing.surveyed,
        "tailwater": display(crossing.tailwater(Q)),
        "tailwaterMethod": crossing.tailwater_method,
        "criteria": {"maxHwOverD": criteria["max_hw_over_d"], "minFreeboard": display(criteria["min_freeboard_ft"]), "maxVelocity": display(velocity_limit)},
        "reference": ordered_reference,
        "warnings": warnings,
    }
