"""
Load the team's cited reference tables (requirements/DataInputs.md §9).

Coefficients and design criteria come only from these CSV files, never from code.
Every row carries a ``source``; rows marked ``PLACEHOLDER`` are reported so the
interface and report can flag them. Missing files or columns stop the calculation
with a message naming what is missing.
"""

import csv
from dataclasses import dataclass, field
from pathlib import Path


RUNOFF_COEFFICIENTS_FILE = Path("reference/hydrology/runoff_coefficients.csv")
FREQUENCY_FACTORS_FILE = Path("reference/criteria/frequency_factors.csv")
DESIGN_CRITERIA_FILE = Path("reference/criteria/design_criteria.csv")
REQUIRED_COLUMNS = {
    RUNOFF_COEFFICIENTS_FILE: {"land_cover", "hsg", "c_value", "source"},
    FREQUENCY_FACTORS_FILE: {"return_period_max_yr", "cf", "source"},
    DESIGN_CRITERIA_FILE: {"road_class", "design_return_period_yr", "check_return_period_yr", "max_hw_over_d", "min_freeboard_ft", "max_outlet_velocity_fps", "source"},
}
PLACEHOLDER = "PLACEHOLDER"


def is_placeholder(row):

    return any(PLACEHOLDER in str(value).upper() for value in row.values())


def read_table(root, relative):
    """
    Read ``relative`` (spelled from the project folder, e.g. reference/hydrology/x.csv) under the reference folder ``root``.
    """

    path = root / relative.relative_to("reference")

    if not path.is_file(): raise ValueError(f"Missing reference table {relative.as_posix()}. Add it to the reference/ folder.")

    with path.open(encoding="utf-8-sig", newline="") as source:

        reader = csv.DictReader(source)
        rows = [{key.strip(): (value or "").strip() for key, value in row.items() if key} for row in reader]
        header = {name.strip() for name in reader.fieldnames or []}

    missing = REQUIRED_COLUMNS[relative] - header

    if missing: raise ValueError(f"{relative.as_posix()} is missing column(s): {', '.join(sorted(missing))}.")

    if not rows: raise ValueError(f"{relative.as_posix()} has no rows.")

    return rows


def number(row, column, relative, line):

    try:

        return float(row[column])

    except ValueError as error:

        raise ValueError(f"{relative.as_posix()}, row {line}: {column} must be a number (found '{row[column]}').") from error


@dataclass
class ReferenceTables:
    """
    Runoff coefficients, frequency factors and design criteria with their sources.
    """

    root: Path
    runoff_coefficients: list
    frequency_factors: list
    design_criteria: list
    placeholders: list = field(default_factory=list)

    def coefficient(self, land_cover):

        return next((entry for entry in self.runoff_coefficients if entry["land_cover"] == land_cover), None)

    def frequency_factor(self, return_period):
        """
        Cf for the first row whose return_period_max_yr covers the storm.
        """

        for entry in self.frequency_factors:

            if return_period <= entry["return_period_max_yr"] + 1e-9: return entry

        raise ValueError(f"{FREQUENCY_FACTORS_FILE.as_posix()} has no frequency factor for a {return_period:g}-year storm.")

    def criteria(self, road_class):

        return next((entry for entry in self.design_criteria if entry["road_class"] == road_class), None)

    def files(self):

        return [relative.as_posix() for relative in REQUIRED_COLUMNS]

    def options(self):

        return {
            "runoffCoefficients": self.runoff_coefficients,
            "roadClasses": [{"key": entry["road_class"], "label": entry["road_class"], "returnPeriod": entry["design_return_period_yr"], "placeholder": entry["placeholder"]} for entry in self.design_criteria],
            "placeholders": self.placeholders,
            "files": self.files(),
        }


def load_reference_tables(root):

    root = Path(root)
    placeholders = []
    coefficients = []

    for line, row in enumerate(read_table(root, RUNOFF_COEFFICIENTS_FILE), start=2):

        placeholder = is_placeholder(row)
        value = None if placeholder else number(row, "c_value", RUNOFF_COEFFICIENTS_FILE, line)
        low = float(row["c_low"]) if row.get("c_low") and not placeholder else None
        high = float(row["c_high"]) if row.get("c_high") and not placeholder else None
        coefficients.append({"land_cover": row["land_cover"], "hsg": row["hsg"], "c": value, "low": low, "high": high, "source": row["source"], "placeholder": placeholder})

        if placeholder: placeholders.append(f"{RUNOFF_COEFFICIENTS_FILE.as_posix()}: {row['land_cover']}")

    factors = []

    for line, row in enumerate(read_table(root, FREQUENCY_FACTORS_FILE), start=2):

        placeholder = is_placeholder(row)

        if placeholder:

            placeholders.append(f"{FREQUENCY_FACTORS_FILE.as_posix()}: row {line}")
            continue

        factors.append({"return_period_max_yr": number(row, "return_period_max_yr", FREQUENCY_FACTORS_FILE, line), "cf": number(row, "cf", FREQUENCY_FACTORS_FILE, line), "source": row["source"]})

    factors.sort(key=lambda entry: entry["return_period_max_yr"])
    criteria = []

    for line, row in enumerate(read_table(root, DESIGN_CRITERIA_FILE), start=2):

        placeholder = is_placeholder(row)
        design_period = number(row, "design_return_period_yr", DESIGN_CRITERIA_FILE, line)
        criteria.append({"road_class": row["road_class"], "design_return_period_yr": design_period, "source": row["source"], "placeholder": placeholder})

        if placeholder: placeholders.append(f"{DESIGN_CRITERIA_FILE.as_posix()}: {row['road_class']}")

    return ReferenceTables(root, coefficients, factors, criteria, placeholders)
