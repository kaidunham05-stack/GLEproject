"""
Rational Method peak discharge, Q = Cf C i A (FHWA HEC-22, Section 3.2.1).
"""

from dataclasses import dataclass

from .units import CUBIC_METERS_PER_CUBIC_FOOT, MILLIMETERS_PER_INCH, SQUARE_METERS_PER_ACRE, SQUARE_METERS_PER_HECTARE


RATIONAL_MAX_AREA_M2 = 80 * SQUARE_METERS_PER_HECTARE
RUNOFF_COEFFICIENT_SOURCE = "FHWA HEC-22 (3rd ed., 2009), Table 3-1"
FREQUENCY_FACTOR_SOURCE = "FHWA HEC-22 (3rd ed., 2009), Table 3-2"

# HEC-22 Table 3-1 ranges. The tool's default is the midpoint of each range;
# the user should choose a value within the range that suits the site.
RUNOFF_COEFFICIENTS = [
    ("business-downtown", "Business: downtown areas", 0.70, 0.95),
    ("business-neighborhood", "Business: neighborhood areas", 0.50, 0.70),
    ("residential-single-family", "Residential: single-family areas", 0.30, 0.50),
    ("residential-multi-detached", "Residential: multi-units, detached", 0.40, 0.60),
    ("residential-multi-attached", "Residential: multi-units, attached", 0.60, 0.75),
    ("residential-suburban", "Residential: suburban", 0.25, 0.40),
    ("residential-apartments", "Residential: apartment dwelling areas", 0.50, 0.70),
    ("industrial-light", "Industrial: light areas", 0.50, 0.80),
    ("industrial-heavy", "Industrial: heavy areas", 0.60, 0.90),
    ("parks-cemeteries", "Parks, cemeteries", 0.10, 0.25),
    ("playgrounds", "Playgrounds", 0.20, 0.35),
    ("railroad-yard", "Railroad yard areas", 0.20, 0.40),
    ("unimproved", "Unimproved areas", 0.10, 0.30),
    ("asphalt", "Pavement: asphaltic", 0.70, 0.95),
    ("concrete", "Pavement: concrete", 0.80, 0.95),
    ("brick", "Pavement: brick", 0.70, 0.85),
    ("drives-walks", "Drives and walks", 0.75, 0.85),
    ("roofs", "Roofs", 0.75, 0.95),
    ("lawn-sandy-flat", "Lawns, sandy soil: flat, 2%", 0.05, 0.10),
    ("lawn-sandy-average", "Lawns, sandy soil: average, 2–7%", 0.10, 0.15),
    ("lawn-sandy-steep", "Lawns, sandy soil: steep, >7%", 0.15, 0.20),
    ("lawn-heavy-flat", "Lawns, heavy soil: flat, 2%", 0.13, 0.17),
    ("lawn-heavy-average", "Lawns, heavy soil: average, 2–7%", 0.18, 0.22),
    ("lawn-heavy-steep", "Lawns, heavy soil: steep, >7%", 0.25, 0.35),
]

# HEC-22 Table 3-2: Cf adjusts C for less frequent, more intense storms.
FREQUENCY_FACTORS = [(10, 1.0), (25, 1.1), (50, 1.2), (100, 1.25)]


def runoff_coefficient_table():

    entries = []

    for key, label, low, high in RUNOFF_COEFFICIENTS:

        typical = round((low + high) / 2, 3)
        entries.append({"key": key, "label": label, "low": low, "high": high, "typical": typical, "source": RUNOFF_COEFFICIENT_SOURCE})

    return entries


def frequency_factor(return_period):

    for limit, factor in FREQUENCY_FACTORS:

        if return_period <= limit: return factor

    return FREQUENCY_FACTORS[-1][1]


@dataclass(frozen=True)
class LandCoverEntry:
    """
    One surface type and its share of the drainage area.
    """

    label: str
    runoff_coefficient: float
    percent: float
    source: str


def parse_land_cover(rows):

    entries = []

    for index, row in enumerate(rows or [], start=1):

        label = str(row.get("label") or row.get("surface") or f"Surface {index}").strip()
        coefficient = row.get("c")
        percent = row.get("percent")
        invalid_coefficient = not isinstance(coefficient, (int, float)) or isinstance(coefficient, bool) or not 0 < coefficient <= 1
        invalid_percent = not isinstance(percent, (int, float)) or isinstance(percent, bool) or not 0 <= percent <= 100

        if invalid_coefficient: raise ValueError(f"Land cover row {index} ({label}): runoff coefficient C must be greater than 0 and at most 1.")

        if invalid_percent: raise ValueError(f"Land cover row {index} ({label}): percent of area must be between 0 and 100.")

        source = str(row.get("source") or "Entered by user").strip()
        entries.append(LandCoverEntry(label, float(coefficient), float(percent), source))

    if not entries: raise ValueError("Add at least one land cover row with its runoff coefficient and percent of area.")

    total_percent = sum(entry.percent for entry in entries)
    percents_do_not_close = abs(total_percent - 100) > 0.5

    if percents_do_not_close: raise ValueError(f"Land cover percentages add to {total_percent:.1f}%; they must add to 100%.")

    return entries


def composite_runoff_coefficient(entries):
    """
    Area-weighted composite C = Σ(Cj Aj) / Σ Aj  (HEC-22 Eq. 3-2 form).
    """

    total_percent = sum(entry.percent for entry in entries)
    weighted = sum(entry.runoff_coefficient * entry.percent for entry in entries)

    return weighted / total_percent


@dataclass(frozen=True)
class PeakFlow:
    """
    Rational Method result in SI with the adjusted coefficient that produced it.
    """

    Q_peak: float
    C: float
    Cf: float
    CCf: float
    capped: bool
    intensity_mm_per_hr: float
    area_m2: float


def rational_peak_flow(runoff_coefficient, intensity_mm_per_hr, area_m2, return_period):
    """
    Q = Cf C i A with the product Cf C limited to 1.0 (HEC-22 Eq. 3-1).

    In SI, Q (m³/s) = Cf C i A / 360 with i in mm/h and A in ha. The equivalent
    US form Q (ft³/s) = 1.008 Cf C i A uses i in in/h and A in acres; the 1.008
    unit factor is conventionally rounded to 1.0, but it is kept here so both
    unit systems report the same discharge.
    """

    invalid_area = area_m2 is None or area_m2 <= 0

    if invalid_area: raise ValueError("Drainage area must be greater than zero.")

    invalid_intensity = intensity_mm_per_hr is None or intensity_mm_per_hr <= 0

    if invalid_intensity: raise ValueError("Rainfall intensity must be greater than zero.")

    Cf = frequency_factor(return_period)
    adjusted = runoff_coefficient * Cf
    capped = adjusted > 1.0
    CCf = min(adjusted, 1.0)
    area_ha = area_m2 / SQUARE_METERS_PER_HECTARE
    Q_peak = CCf * intensity_mm_per_hr * area_ha / 360

    return PeakFlow(Q_peak, runoff_coefficient, Cf, CCf, capped, intensity_mm_per_hr, area_m2)


def us_unit_factor():
    """
    The exact conversion of 1 acre·in/h to ft³/s (≈ 1.0083).
    """

    acre_inch_per_hour_m3_s = SQUARE_METERS_PER_ACRE * (MILLIMETERS_PER_INCH / 1000) / 3600

    return acre_inch_per_hour_m3_s / CUBIC_METERS_PER_CUBIC_FOOT
