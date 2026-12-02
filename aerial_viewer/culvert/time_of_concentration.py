"""
Time of concentration by the NRCS segmental (velocity) method, TR-55 Chapter 3.

Tc is the sum of sheet flow, shallow concentrated flow and open-channel travel
times along the longest hydraulic flow path. Inputs and results are SI; the
empirical sheet-flow equation is evaluated in its native US units.
"""

from dataclasses import dataclass
from math import sqrt

from .units import METERS_PER_FOOT, MILLIMETERS_PER_INCH


MINIMUM_RATIONAL_TC_MINUTES = 5.0
# Display-unit round trips (100 ft → 30.48 m → 100 ft) must not trip the limits.
LENGTH_TOLERANCE_M = 1e-6
SHEET_FLOW_RECOMMENDED_MAX_M = 100 * METERS_PER_FOOT
SHEET_FLOW_ABSOLUTE_MAX_M = 300 * METERS_PER_FOOT

# TR-55 Appendix F: unpaved V = 16.1345 s^0.5 and paved V = 20.3282 s^0.5 (ft/s),
# converted here to m/s.
SHALLOW_FLOW_COEFFICIENTS = {"unpaved": 16.1345 * METERS_PER_FOOT, "paved": 20.3282 * METERS_PER_FOOT}

# TR-55 Table 3-1 Manning's roughness coefficients for sheet flow.
SHEET_FLOW_ROUGHNESS = [
    ("Smooth surfaces (concrete, asphalt, gravel, bare soil)", 0.011),
    ("Fallow (no residue)", 0.05),
    ("Cultivated soils, residue cover ≤ 20%", 0.06),
    ("Cultivated soils, residue cover > 20%", 0.17),
    ("Short-grass prairie", 0.15),
    ("Dense grasses", 0.24),
    ("Bermudagrass", 0.41),
    ("Range (natural)", 0.13),
    ("Woods, light underbrush", 0.40),
    ("Woods, dense underbrush", 0.80),
]


@dataclass(frozen=True)
class TravelTime:
    """
    One flow-path segment with its velocity (m/s) and travel time (minutes).
    """

    kind: str
    length: float
    slope: float
    velocity: float
    minutes: float
    equation: str
    parameters: dict


def require_positive(value, name):

    invalid = not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0

    if invalid: raise ValueError(f"{name} must be a positive number.")

    return float(value)


def sheet_flow(length, slope, roughness, rainfall_2yr_24hr_mm):
    """
    TR-55 Eq. 3-3 (Overton and Meadows kinematic solution):

        Tt = 0.007 (n L)^0.8 / (P2^0.5 s^0.4)

    with Tt in hours, L in ft, P2 the 2-year 24-hour rainfall in inches and s in ft/ft.
    """

    length = require_positive(length, "Sheet flow length")
    slope = require_positive(slope, "Sheet flow slope")
    roughness = require_positive(roughness, "Sheet flow Manning's n")
    rainfall = require_positive(rainfall_2yr_24hr_mm, "2-year 24-hour rainfall")
    length_ft = length / METERS_PER_FOOT
    rainfall_in = rainfall / MILLIMETERS_PER_INCH
    travel_hours = 0.007 * (roughness * length_ft) ** 0.8 / (rainfall_in ** 0.5 * slope ** 0.4)
    minutes = travel_hours * 60
    velocity = length / (minutes * 60)
    parameters = {"n": roughness, "P2_mm": rainfall}

    return TravelTime("sheet", length, slope, velocity, minutes, "Tt = 0.007 (n L)^0.8 / (P2^0.5 s^0.4)  [TR-55 Eq. 3-3, US units]", parameters)


def shallow_concentrated_flow(length, slope, surface):
    """
    TR-55 Figure 3-1 / Appendix F average velocity, then Tt = L / (60 V).
    """

    length = require_positive(length, "Shallow flow length")
    slope = require_positive(slope, "Shallow flow slope")
    coefficient = SHALLOW_FLOW_COEFFICIENTS.get(str(surface).lower())

    if coefficient is None: raise ValueError("Shallow concentrated flow surface must be paved or unpaved.")

    velocity = coefficient * sqrt(slope)
    minutes = length / velocity / 60
    us_coefficient = 20.3282 if str(surface).lower() == "paved" else 16.1345
    equation = f"V = {us_coefficient} s^0.5 ft/s ({str(surface).lower()}); Tt = L / V  [TR-55 Appendix F]"

    return TravelTime("shallow", length, slope, velocity, minutes, equation, {"surface": str(surface).lower()})


def channel_flow(length, slope, roughness, hydraulic_radius):
    """
    Manning's equation (SI): V = (1/n) R^(2/3) s^(1/2), then Tt = L / (60 V).
    """

    length = require_positive(length, "Channel length")
    slope = require_positive(slope, "Channel slope")
    roughness = require_positive(roughness, "Channel Manning's n")
    radius = require_positive(hydraulic_radius, "Channel hydraulic radius")
    velocity = radius ** (2 / 3) * sqrt(slope) / roughness
    minutes = length / velocity / 60
    parameters = {"n": roughness, "R_m": radius}

    return TravelTime("channel", length, slope, velocity, minutes, "V = (1/n) R^(2/3) s^(1/2)  [Manning, SI]; Tt = L / V  [TR-55 Eq. 3-5]", parameters)


@dataclass(frozen=True)
class TimeOfConcentration:
    """
    Segment travel times and the Tc adopted for the Rational Method.
    """

    segments: list
    computed_minutes: float
    used_minutes: float
    minimum_applied: bool
    overridden: bool
    override_reason: str
    warnings: list

    @property
    def flow_length(self):

        return sum(segment.length for segment in self.segments)

    @property
    def average_slope(self):

        if not self.segments: return None

        weighted_slope = sum(segment.length * segment.slope for segment in self.segments)

        return weighted_slope / self.flow_length


def evaluate_segment(segment, rainfall_2yr_24hr_mm):

    kind = segment.get("type")

    if kind == "sheet": return sheet_flow(segment.get("length"), segment.get("slope"), segment.get("n"), rainfall_2yr_24hr_mm)

    if kind == "shallow": return shallow_concentrated_flow(segment.get("length"), segment.get("slope"), segment.get("surface", "unpaved"))

    if kind == "channel": return channel_flow(segment.get("length"), segment.get("slope"), segment.get("n"), segment.get("hydraulicRadius"))

    raise ValueError(f"Unknown flow segment type '{kind}'. Use sheet, shallow or channel.")


def time_of_concentration(segments, rainfall_2yr_24hr_mm=None, override_minutes=None, override_reason=""):

    warnings = []
    evaluated = []

    for index, segment in enumerate(segments or [], start=1):

        try:

            travel = evaluate_segment(segment, rainfall_2yr_24hr_mm)

        except ValueError as error:

            raise ValueError(f"Flow segment {index}: {error}") from error

        evaluated.append(travel)

    sheet_segments = [segment for segment in evaluated if segment.kind == "sheet"]
    sheet_length = sum(segment.length for segment in sheet_segments)

    if sheet_length > SHEET_FLOW_ABSOLUTE_MAX_M + LENGTH_TOLERANCE_M:

        warnings.append(f"Sheet flow length {sheet_length:.1f} m ({sheet_length / METERS_PER_FOOT:.0f} ft) exceeds the 300 ft (91 m) limit of TR-55; treat the remainder as shallow concentrated flow.")

    elif sheet_length > SHEET_FLOW_RECOMMENDED_MAX_M + LENGTH_TOLERANCE_M:

        warnings.append(f"Sheet flow length {sheet_length:.1f} m ({sheet_length / METERS_PER_FOOT:.0f} ft) exceeds 100 ft (30 m), the maximum recommended by NRCS NEH Part 630 Chapter 15 (2010).")

    if len(sheet_segments) > 1: warnings.append("More than one sheet flow segment was entered; sheet flow normally occurs only at the upstream end of the flow path.")

    computed = sum(segment.minutes for segment in evaluated)
    has_override = override_minutes not in (None, "")

    if has_override:

        used = require_positive(override_minutes, "Tc override")
        reason = str(override_reason or "").strip()

        if not reason: raise ValueError("Enter a reason for overriding the time of concentration; it is printed in the report.")

        warnings.append(f"Time of concentration overridden by the user: {used:.1f} min ({reason}).")

        return TimeOfConcentration(evaluated, computed, used, False, True, reason, warnings)

    if not evaluated: raise ValueError("Add at least one flow path segment, or enter a time of concentration override.")

    minimum_applied = computed < MINIMUM_RATIONAL_TC_MINUTES
    used = max(computed, MINIMUM_RATIONAL_TC_MINUTES)

    return TimeOfConcentration(evaluated, computed, used, minimum_applied, False, "", warnings)
