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

from .hydraulics import Inlet


RUNOFF_COEFFICIENTS_FILE = Path("reference/hydrology/runoff_coefficients.csv")
FREQUENCY_FACTORS_FILE = Path("reference/criteria/frequency_factors.csv")
DESIGN_CRITERIA_FILE = Path("reference/criteria/design_criteria.csv")
INLET_COEFFICIENTS_FILE = Path("reference/culverts/inlet_control_coefficients.csv")
ENTRANCE_LOSS_FILE = Path("reference/culverts/entrance_loss.csv")
CULVERT_SIZES_FILE = Path("reference/culverts/culvert_sizes.csv")
REQUIRED_COLUMNS = {
    RUNOFF_COEFFICIENTS_FILE: {"land_cover", "hsg", "c_value", "source"},
    FREQUENCY_FACTORS_FILE: {"return_period_max_yr", "cf", "source"},
    DESIGN_CRITERIA_FILE: {"road_class", "design_return_period_yr", "check_return_period_yr", "max_hw_over_d", "min_freeboard_ft", "max_outlet_velocity_fps", "source"},
    INLET_COEFFICIENTS_FILE: {"shape", "material", "inlet_edge", "chart", "scale", "form", "k", "m", "c", "y", "slope_correction", "source"},
    ENTRANCE_LOSS_FILE: {"shape", "material", "inlet_edge", "ke", "source"},
    CULVERT_SIZES_FILE: {"shape", "material", "span_in", "rise_in", "mannings_n", "source"},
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
    inlets: list = field(default_factory=list)
    culvert_sizes: list = field(default_factory=list)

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

    def inlet(self, material, inlet_edge):
        """
        HDS-5 inlet row and its constants for a material and inlet edge.
        """

        row = next((entry for entry in self.inlets if entry["material"] == material and entry["inlet_edge"] == inlet_edge), None)

        if row is None: raise ValueError(f"Culvert step: choose an inlet type listed for {material} in {INLET_COEFFICIENTS_FILE.as_posix()}.")

        return row, Inlet(row["k"], row["m"], row["c"], row["y"], row["slope_correction"], row["ke"])

    def sizes(self, material):
        """
        Standard sizes for a material, smallest opening first.
        """

        rows = [entry for entry in self.culvert_sizes if entry["material"] == material]

        if not rows: raise ValueError(f"{CULVERT_SIZES_FILE.as_posix()} has no sizes for {material}.")

        return sorted(rows, key=lambda entry: (entry["span_in"] * entry["rise_in"], entry["rise_in"]))

    def files(self):

        return [relative.as_posix() for relative in REQUIRED_COLUMNS]

    def options(self):

        return {
            "runoffCoefficients": self.runoff_coefficients,
            "roadClasses": [{"key": entry["road_class"], "label": entry["road_class"], "returnPeriod": entry["design_return_period_yr"], "placeholder": entry["placeholder"]} for entry in self.design_criteria],
            "culvertInlets": [{"material": entry["material"], "edge": entry["inlet_edge"]} for entry in self.inlets],
            "culvertSizes": [{"material": entry["material"], "span": entry["span_in"], "rise": entry["rise_in"]} for material in dict.fromkeys(entry["material"] for entry in self.culvert_sizes) for entry in self.sizes(material)],
            "placeholders": self.placeholders,
            "files": self.files(),
        }


def load_culvert_tables(root):
    """
    Join inlet constants with entrance losses, and read the standard sizes.
    """

    losses = {}

    for line, row in enumerate(read_table(root, ENTRANCE_LOSS_FILE), start=2):

        losses[(row["material"], row["inlet_edge"])] = {"ke": number(row, "ke", ENTRANCE_LOSS_FILE, line), "ke_source": row["source"]}

    inlets = []

    for line, row in enumerate(read_table(root, INLET_COEFFICIENTS_FILE), start=2):

        key = (row["material"], row["inlet_edge"])

        if key not in losses: raise ValueError(f"{ENTRANCE_LOSS_FILE.as_posix()} has no ke for {row['material']}, {row['inlet_edge']}.")

        if row["form"] != "1": raise ValueError(f"{INLET_COEFFICIENTS_FILE.as_posix()}, row {line}: only HDS-5 form 1 inlets are supported.")

        constants = {column: number(row, column, INLET_COEFFICIENTS_FILE, line) for column in ("k", "m", "c", "y", "slope_correction")}
        inlets.append({"shape": row["shape"], "material": row["material"], "inlet_edge": row["inlet_edge"], "source": row["source"], **constants, **losses[key]})

    sizes = []

    for line, row in enumerate(read_table(root, CULVERT_SIZES_FILE), start=2):

        dimensions = {column: number(row, column, CULVERT_SIZES_FILE, line) for column in ("span_in", "rise_in")}
        sizes.append({"shape": row["shape"], "material": row["material"], "n": number(row, "mannings_n", CULVERT_SIZES_FILE, line), "source": row["source"], **dimensions})

    return inlets, sizes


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
        # A placeholder row still supplies its storm, but its limits are never used for sizing.
        limits = {} if placeholder else {column: number(row, column, DESIGN_CRITERIA_FILE, line) for column in ("check_return_period_yr", "max_hw_over_d", "min_freeboard_ft", "max_outlet_velocity_fps")}
        criteria.append({"road_class": row["road_class"], "design_return_period_yr": design_period, "source": row["source"], "placeholder": placeholder, **limits})

        if placeholder: placeholders.append(f"{DESIGN_CRITERIA_FILE.as_posix()}: {row['road_class']}")

    inlets, sizes = load_culvert_tables(root)

    return ReferenceTables(root, coefficients, factors, criteria, placeholders, inlets, sizes)
