"""
Convert between internal SI values and the US customary or SI display system.
"""

from dataclasses import dataclass


METERS_PER_FOOT = 0.3048
METERS_PER_US_SURVEY_FOOT = 1200 / 3937
SQUARE_METERS_PER_ACRE = 4046.8564224
SQUARE_METERS_PER_HECTARE = 10000.0
MILLIMETERS_PER_INCH = 25.4
CUBIC_METERS_PER_CUBIC_FOOT = 0.028316846592

# Each quantity: (SI label, SI-to-display factor, display label) per unit system.
QUANTITIES = {
    "length": {"SI": ("m", 1.0), "US": ("ft", 1 / METERS_PER_FOOT)},
    "area": {"SI": ("ha", 1 / SQUARE_METERS_PER_HECTARE), "US": ("ac", 1 / SQUARE_METERS_PER_ACRE)},
    "flow": {"SI": ("m³/s", 1.0), "US": ("ft³/s", 1 / CUBIC_METERS_PER_CUBIC_FOOT)},
    "intensity": {"SI": ("mm/h", 1.0), "US": ("in/h", 1 / MILLIMETERS_PER_INCH)},
    "depth": {"SI": ("mm", 1.0), "US": ("in", 1 / MILLIMETERS_PER_INCH)},
    "velocity": {"SI": ("m/s", 1.0), "US": ("ft/s", 1 / METERS_PER_FOOT)},
    "hydraulic_radius": {"SI": ("m", 1.0), "US": ("ft", 1 / METERS_PER_FOOT)},
    "time": {"SI": ("min", 1.0), "US": ("min", 1.0)},
    "slope": {"SI": ("m/m", 1.0), "US": ("ft/ft", 1.0)},
}

# Internal SI base for each quantity, used by validation messages and reports.
SI_BASE_UNITS = {"length": "m", "area": "m²", "flow": "m³/s", "intensity": "mm/h", "depth": "mm", "velocity": "m/s", "hydraulic_radius": "m", "time": "min", "slope": "m/m"}

# Projected CRS linear units reported by rasterio/PROJ, converted to metres.
CRS_LINEAR_UNITS_TO_METERS = {
    "metre": 1.0,
    "meter": 1.0,
    "m": 1.0,
    "foot": METERS_PER_FOOT,
    "ft": METERS_PER_FOOT,
    "us survey foot": METERS_PER_US_SURVEY_FOOT,
    "us_survey_foot": METERS_PER_US_SURVEY_FOOT,
    "foot_us": METERS_PER_US_SURVEY_FOOT,
}


def normalize_unit_system(value):

    system = str(value or "SI").strip().upper()

    if system in {"US", "USC", "US CUSTOMARY", "IMPERIAL"}: return "US"

    if system in {"SI", "METRIC"}: return "SI"

    raise ValueError("Choose a unit system: US customary or SI.")


@dataclass(frozen=True)
class DisplayUnits:
    """
    Convert SI values to the user's display system and label them.
    """

    system: str

    def label(self, quantity):

        return QUANTITIES[quantity][self.system][0]

    def from_si(self, quantity, value):

        if value is None: return None

        factor = QUANTITIES[quantity][self.system][1]

        return value * factor

    def to_si(self, quantity, value):

        if value is None: return None

        factor = QUANTITIES[quantity][self.system][1]

        return value / factor

    def text(self, quantity, value, digits=2):

        if value is None: return "—"

        display_value = self.from_si(quantity, value)

        return f"{display_value:,.{digits}f} {self.label(quantity)}"


def crs_units_to_meters(unit_name):

    key = str(unit_name or "").strip().lower()
    factor = CRS_LINEAR_UNITS_TO_METERS.get(key)

    if factor is None: raise ValueError(f"Cannot convert map units '{unit_name}' to metres. Choose a projected CRS in metres or feet.")

    return factor
