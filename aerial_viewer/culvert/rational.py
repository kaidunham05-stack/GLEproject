"""
Rational Method peak discharge, Q = Cf C i A (requirements/Miscellaneous.md §4.3).

Runoff coefficients and frequency factors are not stored here: they come from
the cited reference tables loaded by ``reference.py``.
"""

from dataclasses import dataclass

from .units import CUBIC_METERS_PER_CUBIC_FOOT, MILLIMETERS_PER_INCH, SQUARE_METERS_PER_ACRE, SQUARE_METERS_PER_HECTARE


# Default maximum Rational Method area (200 ac); team to confirm against criteria.
RATIONAL_MAX_AREA_M2 = 200 * SQUARE_METERS_PER_ACRE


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
    Area-weighted composite C = Σ(Ci × Ai) / Σ Ai  (Miscellaneous.md §4.1).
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


def rational_peak_flow(runoff_coefficient, intensity_mm_per_hr, area_m2, frequency_factor):
    """
    Q = Cf C i A with the product Cf C limited to 1.0.

    In SI, Q (m³/s) = Cf C i A / 360 with i in mm/h and A in ha. The equivalent
    US form Q (ft³/s) = 1.008 Cf C i A uses i in in/h and A in acres; the 1.008
    unit factor is conventionally rounded to 1.0, but it is kept here so both
    unit systems report the same discharge.
    """

    invalid_area = area_m2 is None or area_m2 <= 0

    if invalid_area: raise ValueError("Drainage area must be greater than zero.")

    invalid_intensity = intensity_mm_per_hr is None or intensity_mm_per_hr <= 0

    if invalid_intensity: raise ValueError("Rainfall intensity must be greater than zero.")

    adjusted = runoff_coefficient * frequency_factor
    capped = adjusted > 1.0
    CCf = min(adjusted, 1.0)
    area_ha = area_m2 / SQUARE_METERS_PER_HECTARE
    Q_peak = CCf * intensity_mm_per_hr * area_ha / 360

    return PeakFlow(Q_peak, runoff_coefficient, frequency_factor, CCf, capped, intensity_mm_per_hr, area_m2)


def us_unit_factor():
    """
    The exact conversion of 1 acre·in/h to ft³/s (≈ 1.0083).
    """

    acre_inch_per_hour_m3_s = SQUARE_METERS_PER_ACRE * (MILLIMETERS_PER_INCH / 1000) / 3600

    return acre_inch_per_hour_m3_s / CUBIC_METERS_PER_CUBIC_FOOT
