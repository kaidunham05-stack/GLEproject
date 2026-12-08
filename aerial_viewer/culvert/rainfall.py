"""
Read intensity-duration-frequency (IDF) rainfall tables and interpolate design intensities.

Two CSV layouts are accepted:

* A tidy table with ``duration_min``, ``return_period_yr`` and one value column
  (``intensity_in_per_hr``, ``intensity_mm_per_hr``, ``depth_in`` or ``depth_mm``).
* The NOAA Atlas 14 Precipitation Frequency Data Server (PFDS) CSV export, whose
  rows look like ``5-min:, 0.42, 0.50, ...`` below a ``by duration for ARI (years):``
  header.

Values are stored as intensity in mm/h. Units are never assumed silently: when a
file does not state them, the caller must supply them, and the detected units are
reported so the user can confirm them.
"""

import csv
from dataclasses import dataclass, field
from io import StringIO
from math import exp, log
from pathlib import Path
import re

from .units import MILLIMETERS_PER_INCH


SUPPORTED_UNITS = {"in/hr": ("intensity", MILLIMETERS_PER_INCH), "mm/hr": ("intensity", 1.0), "in": ("depth", MILLIMETERS_PER_INCH), "mm": ("depth", 1.0)}
TIDY_VALUE_COLUMNS = {"intensity_in_per_hr": "in/hr", "intensity_in_hr": "in/hr", "intensity_mm_per_hr": "mm/hr", "intensity_mm_hr": "mm/hr", "depth_in": "in", "depth_mm": "mm"}
DURATION_PATTERN = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*-?\s*(min|minute|minutes|hr|hour|hours|day|days)\s*:?\s*$", re.IGNORECASE)
COORDINATE_PATTERNS = {"latitude": re.compile(r"latitude\s*:\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE), "longitude": re.compile(r"longitude\s*:\s*(-?\d+(?:\.\d+)?)", re.IGNORECASE)}
MINUTES_PER_UNIT = {"min": 1, "minute": 1, "minutes": 1, "hr": 60, "hour": 60, "hours": 60, "day": 1440, "days": 1440}


@dataclass
class IdfTable:
    """
    Rainfall intensities (mm/h) by return period (years) and duration (minutes).
    """

    source: str
    units: str
    durations: list
    intensities: dict
    notes: list = field(default_factory=list)
    latitude: float = None
    longitude: float = None
    publication: str = None

    @property
    def label(self):
        """
        Name the publication and point for NOAA tables, else the file.
        """

        if not self.publication: return self.source

        point = f" at {self.latitude:.4f}, {self.longitude:.4f}" if self.latitude is not None and self.longitude is not None else ""

        return f"{self.publication}{point} ({self.source})"

    @property
    def return_periods(self):

        return sorted(self.intensities)

    def has_return_period(self, return_period):

        return any(abs(candidate - return_period) < 1e-9 for candidate in self.intensities)

    def series(self, return_period):

        for candidate, values in self.intensities.items():

            if abs(candidate - return_period) < 1e-9: return values

        available = ", ".join(f"{value:g}" for value in self.return_periods)

        raise ValueError(f"The rainfall table has no {return_period:g}-year values. Available return periods: {available} years.")

    def intensity(self, return_period, duration_minutes):
        """
        Interpolate intensity linearly in log(duration)–log(intensity) space.

        IDF curves are close to straight lines on log–log axes between tabulated
        durations, so log–log interpolation follows HEC-22 practice better than a
        linear interpolation. Durations outside the table are rejected rather than
        extrapolated.
        """

        values = self.series(return_period)
        pairs = [(duration, value) for duration, value in zip(self.durations, values) if value is not None and value > 0]

        if len(pairs) < 1: raise ValueError(f"The {return_period:g}-year rainfall series has no usable values.")

        shortest = pairs[0][0]
        longest = pairs[-1][0]
        outside_table = duration_minutes < shortest - 1e-9 or duration_minutes > longest + 1e-9

        if outside_table: raise ValueError(f"A {duration_minutes:.1f}-minute duration is outside the rainfall table ({shortest:g}–{longest:g} min). Add durations to the table or enter the intensity manually.")

        for index, (duration, value) in enumerate(pairs):

            if abs(duration - duration_minutes) < 1e-9: return InterpolatedIntensity(value, duration_minutes, (duration, value), (duration, value))

            if duration > duration_minutes:

                lower = pairs[index - 1]
                upper = (duration, value)
                fraction = (log(duration_minutes) - log(lower[0])) / (log(upper[0]) - log(lower[0]))
                log_intensity = log(lower[1]) + fraction * (log(upper[1]) - log(lower[1]))

                return InterpolatedIntensity(exp(log_intensity), duration_minutes, lower, upper)

        raise ValueError("The rainfall durations are not in increasing order.")

    def depth_mm(self, return_period, duration_minutes):

        interpolated = self.intensity(return_period, duration_minutes)

        return interpolated.intensity * duration_minutes / 60


@dataclass(frozen=True)
class InterpolatedIntensity:
    """
    An intensity (mm/h) with the tabulated points used to obtain it.
    """

    intensity: float
    duration: float
    lower: tuple
    upper: tuple

    @property
    def interpolated(self):

        return self.lower != self.upper


def parse_duration(text):

    match = DURATION_PATTERN.match(str(text))

    if not match: return None

    amount = float(match.group(1))
    unit = match.group(2).lower()

    return amount * MINUTES_PER_UNIT[unit]


def parse_number(text):

    cleaned = str(text).strip().replace("*", "")

    if not cleaned: return None

    try:

        return float(cleaned)

    except ValueError:

        return None


def to_intensity_mm_per_hr(value, units, duration_minutes):

    kind, factor = SUPPORTED_UNITS[units]
    millimetres = value * factor

    if kind == "intensity": return millimetres

    return millimetres / (duration_minutes / 60)


def detect_noaa_units(lines):

    header = " ".join(lines[:15]).lower()
    is_depth = "depth" in header
    is_intensity = "intensity" in header
    in_inches = "inches" in header or "(in" in header or "in/hr" in header or "inch" in header
    in_millimetres = "millimet" in header or "(mm" in header or "mm/hr" in header

    if is_intensity and in_inches: return "in/hr"

    if is_intensity and in_millimetres: return "mm/hr"

    if is_depth and in_inches: return "in"

    if is_depth and in_millimetres: return "mm"

    return None


def build_table(source, units, rows, notes):

    durations = sorted({duration for duration, _, _ in rows})
    return_periods = sorted({period for _, period, _ in rows})

    if len(durations) < 2 or not return_periods: raise ValueError(f"{source}: the rainfall table needs at least two durations and one return period.")

    lookup = {(duration, period): value for duration, period, value in rows}
    intensities = {}

    for period in return_periods:

        series = []

        for duration in durations:

            value = lookup.get((duration, period))
            series.append(None if value is None else to_intensity_mm_per_hr(value, units, duration))

        intensities[period] = series

    return IdfTable(source, units, durations, intensities, notes)


def parse_tidy(source, reader, units_override):

    header = [name.strip().lower() for name in reader[0]]
    duration_index = next((index for index, name in enumerate(header) if name.startswith("duration")), None)
    period_index = next((index for index, name in enumerate(header) if name.startswith("return")), None)
    value_index = next((index for index, name in enumerate(header) if name in TIDY_VALUE_COLUMNS), None)
    units = TIDY_VALUE_COLUMNS[header[value_index]] if value_index is not None else None

    if value_index is None: value_index = next((index for index, name in enumerate(header) if name in {"intensity", "depth", "value"}), None)

    missing_columns = duration_index is None or period_index is None or value_index is None

    if missing_columns: raise ValueError(f"{source}: expected columns duration_min, return_period_yr and intensity_in_per_hr (or intensity_mm_per_hr, depth_in, depth_mm).")

    units = units_override or units

    if units is None: raise UnitsRequired(source)

    duration_in_minutes = header[duration_index] in {"duration_min", "duration_minutes", "duration (min)"}
    rows = []

    for line_number, record in enumerate(reader[1:], start=2):

        blank_row = not any(cell.strip() for cell in record)

        if blank_row: continue

        raw_duration = record[duration_index]
        duration = parse_number(raw_duration) if duration_in_minutes else parse_duration(raw_duration) or parse_number(raw_duration)
        period = parse_number(record[period_index])
        value = parse_number(record[value_index])

        if duration is None or period is None or value is None: raise ValueError(f"{source}, line {line_number}: duration, return period and value must be numbers.")

        if value < 0 or duration <= 0 or period <= 0: raise ValueError(f"{source}, line {line_number}: values must be positive.")

        rows.append((duration, period, value))

    return build_table(source, units, rows, ["Tidy CSV layout."])


def parse_noaa(source, lines, units_override):

    reader = list(csv.reader(lines))
    header_index = next((index for index, record in enumerate(reader) if record and "ari" in record[0].lower() and "duration" in record[0].lower()), None)

    if header_index is None: raise ValueError(f"{source}: not a recognized rainfall table. Use the tidy layout described in the README or a NOAA Atlas 14 PFDS CSV.")

    periods = [parse_number(cell) for cell in reader[header_index][1:]]
    units = units_override or detect_noaa_units(lines)

    if units is None: raise UnitsRequired(source)

    rows = []

    for record in reader[header_index + 1:]:

        if not record: break

        duration = parse_duration(record[0])

        if duration is None: break

        for period, cell in zip(periods, record[1:]):

            value = parse_number(cell)

            if period is not None and value is not None: rows.append((duration, period, value))

    notes = ["NOAA Atlas 14 PFDS CSV layout; partial-duration or annual-maximum series as exported."]
    table = build_table(source, units, rows, notes)
    header = "\n".join(lines[:header_index])
    table.publication = next((line.strip() for line in lines[:header_index] if line.strip().startswith("NOAA Atlas 14")), None)

    for name, pattern in COORDINATE_PATTERNS.items():

        match = pattern.search(header)

        if match: setattr(table, name, float(match.group(1)))

    return table


class UnitsRequired(ValueError):
    """
    Raised when a rainfall file does not state its units.
    """

    def __init__(self, source):

        super().__init__(f"{source}: the rainfall units are not stated in the file. Confirm them (in/hr, mm/hr, in or mm) before using it.")
        self.source = source


def parse_idf_text(text, source="rainfall table", units=None):

    if units is not None and units not in SUPPORTED_UNITS: raise ValueError(f"Unsupported rainfall units '{units}'. Use in/hr, mm/hr, in or mm.")

    lines = [line for line in text.splitlines()]
    first_record = next((record for record in csv.reader(StringIO(text)) if record), [])
    header = [cell.strip().lower() for cell in first_record]
    tidy = any(name.startswith("duration") for name in header) and any(name.startswith("return") for name in header)

    if tidy: return parse_tidy(source, [record for record in csv.reader(StringIO(text))], units)

    return parse_noaa(source, lines, units)


def read_idf_file(path, units=None):

    path = Path(path)

    try:

        text = path.read_text(encoding="utf-8-sig")

    except UnicodeDecodeError:

        text = path.read_text(encoding="latin-1")

    return parse_idf_text(text, path.name, units)
