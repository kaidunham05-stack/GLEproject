"""
Locate a culvert project folder, report its datasets and save workflow inputs.

Expected layout (DataInputs.md §4); only ``data/rainfall`` is used by the
Rational Method in this version, the other folders are listed for the user:

    <project>/
        data/imagery/  terrain/  soils/  landcover/  rainfall/  project/  catalog/
        output/
        culvert-project.json
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import re

from .rainfall import UnitsRequired, read_idf_file


DEFAULT_PROJECT_FOLDER = Path("sample-project")
SAVED_INPUTS_NAME = "culvert-project.json"
DATASETS = [
    ("imagery", "Imagery", "data/imagery", "optional", "The document's image folder is used as the base map."),
    ("terrain", "Terrain (DEM)", "data/terrain", "optional", "Not used by this version; drainage area is measured on the map."),
    ("soils", "Soils (HSG)", "data/soils", "optional", "Not used by the Rational Method."),
    ("landcover", "Land cover", "data/landcover", "optional", "Not used yet; enter land cover fractions in the table."),
    ("rainfall", "Rainfall (IDF)", "data/rainfall", "required", "IDF CSV, or enter the intensity manually."),
    ("catalog", "Culvert catalog", "data/catalog", "optional", "Culvert hydraulics are not part of this version."),
]
DATASET_PATTERNS = {"imagery": ["*.tif", "*.tiff"], "terrain": ["*.tif", "*.tiff"], "soils": ["*.shp", "*.gpkg"], "landcover": ["*.tif", "*.tiff"], "rainfall": ["*.csv"], "catalog": ["*.csv"]}
UNSAFE_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]+")


def resolve_project_folder(folder, application_root):

    text = str(folder or "").strip()
    path = Path(text).expanduser() if text else DEFAULT_PROJECT_FOLDER

    if path.drive and not path.is_absolute(): raise ValueError("Use a complete drive path, such as C:\\projects\\culvert.")

    return (path if path.is_absolute() else Path(application_root) / path).resolve()


def dataset_files(folder, key, relative):

    directory = folder / relative

    if not directory.is_dir(): return []

    found = set()

    for pattern in DATASET_PATTERNS[key]:

        found.update(path for path in directory.glob(pattern) if path.is_file())

    return sorted(found, key=lambda path: path.name.casefold())


def describe_rainfall(path, units=None):

    modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
    entry = {"name": path.name, "modified": modified, "units": None, "unitsDetected": False, "returnPeriods": [], "durations": [], "error": None}

    try:

        table = read_idf_file(path, units)
        entry.update(units=table.units, unitsDetected=units is None, returnPeriods=table.return_periods, durations=table.durations)

    except UnitsRequired as error:

        entry.update(error=str(error), unitsRequired=True)

    except (OSError, ValueError) as error:

        entry.update(error=str(error))

    return entry


def inspect_project(folder):
    """
    List expected datasets with Loaded / Missing (required|optional) status.
    """

    exists = folder.is_dir()
    datasets = []
    rainfall = []

    for key, label, relative, requirement, note in DATASETS:

        files = dataset_files(folder, key, relative) if exists else []
        status = "Loaded" if files else f"Missing ({requirement})"

        if key == "imagery" and not files: status = "Document image folder"

        datasets.append({"key": key, "label": label, "folder": relative, "status": status, "required": requirement == "required", "files": [path.name for path in files], "note": note})

        if key == "rainfall": rainfall = [describe_rainfall(path) for path in files]

    saved_path = folder / SAVED_INPUTS_NAME
    saved = None

    if saved_path.is_file():

        try:

            saved = json.loads(saved_path.read_text(encoding="utf-8"))

        except (OSError, ValueError):

            saved = None

    return {"folder": str(folder), "exists": exists, "datasets": datasets, "rainfallFiles": rainfall, "saved": saved}


def rainfall_path(folder, name):
    """
    Resolve a rainfall file name without allowing paths outside data/rainfall.
    """

    directory = (folder / "data" / "rainfall").resolve()
    candidate = (directory / str(name or "")).resolve()
    outside = candidate.parent != directory or candidate.suffix.lower() != ".csv"

    if outside or not candidate.is_file(): raise ValueError(f"Rainfall file '{name}' was not found in {directory}.")

    return candidate


def save_inputs(folder, inputs):

    if not isinstance(inputs, dict): raise ValueError("Expected culvert project inputs.")

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / SAVED_INPUTS_NAME
    temporary = target.with_suffix(".tmp")

    with temporary.open("w", encoding="utf-8") as output:

        json.dump(inputs, output, indent=2)

    temporary.replace(target)

    return str(target)


def safe_file_stem(name):

    stem = UNSAFE_NAME_CHARACTERS.sub("_", str(name or "").strip()).strip("._")

    return stem or "Project"


def output_folder(folder):

    directory = folder / "output"
    directory.mkdir(parents=True, exist_ok=True)

    return directory


def output_file(folder, name):

    directory = (folder / "output").resolve()
    candidate = (directory / str(name or "")).resolve()
    outside = candidate.parent != directory

    if outside or not candidate.is_file(): raise ValueError("That output file does not exist.")

    return candidate


def load_rainfall_table(folder, storm):
    """
    Load the chosen IDF table once the user has confirmed its units.
    """

    storm = storm or {}
    name = storm.get("rainfallFile")

    if not name: return None

    units = storm.get("rainfallUnits") or None
    confirmed = bool(storm.get("rainfallUnitsConfirmed"))

    if not confirmed: raise ValueError("Confirm the rainfall table units in step 5 before calculating.")

    return read_idf_file(rainfall_path(folder, name), units)
