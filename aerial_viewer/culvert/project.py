"""
Locate a culvert project folder, report its datasets and save workflow inputs.

The layout follows requirements/DataInputs.md §11. Paths are relative to the
application folder by default, so the project runs on any team member's computer:

    <project>/
        data/elevation/  rainfall/  soils/  flood/
        reference/hydrology/  criteria/  (cited coefficient and criteria tables)
        output/
        culvert-project.json

When the application folder has no ``data/rainfall`` yet, ``sample-project`` is used.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import re

from .rainfall import UnitsRequired, read_idf_file
from .reference import REQUIRED_COLUMNS, load_reference_tables


SAMPLE_PROJECT_FOLDER = Path("sample-project")
SAVED_INPUTS_NAME = "culvert-project.json"
DATASETS = [
    ("imagery", "Imagery", "images", "optional", "The document's image folder is used as the base map."),
    ("elevation", "Elevation (DEM)", "data/elevation", "optional", "LiDAR ground for culvert inverts, road elevation, segment slopes and the drainage area's relief. Download elevation in step 7 or add DEM GeoTIFFs."),
    ("rainfall", "Rainfall (NOAA Atlas 14)", "data/rainfall", "required", "intensity_in_per_hr.csv and depth_in.csv, or enter the intensity manually."),
    ("soils", "Soils (SSURGO)", "data/soils", "optional", "Not used by the Rational Method."),
    ("flood", "Flood zones", "data/flood", "optional", "Not used yet."),
]
DATASET_PATTERNS = {"imagery": ["**/*.tif", "**/*.tiff"], "elevation": ["*.tif", "*.tiff"], "rainfall": ["*.csv"], "soils": ["*.shp", "*.gpkg"], "flood": ["*.geojson", "*.shp"]}
UNSAFE_NAME_CHARACTERS = re.compile(r"[^A-Za-z0-9._-]+")


def resolve_project_folder(folder, application_root):

    text = str(folder or "").strip()
    application_root = Path(application_root)

    if not text:

        has_rainfall = (application_root / "data" / "rainfall").is_dir()

        return (application_root if has_rainfall else application_root / SAMPLE_PROJECT_FOLDER).resolve()

    path = Path(text).expanduser()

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
        kind = "depth" if table.units in {"in", "mm"} else "intensity"
        entry.update(units=table.units, unitsDetected=units is None, returnPeriods=table.return_periods, durations=table.durations, kind=kind, latitude=table.latitude, longitude=table.longitude)

    except UnitsRequired as error:

        entry.update(error=str(error), unitsRequired=True)

    except (OSError, ValueError) as error:

        entry.update(error=str(error))

    return entry


def inspect_project(folder, application_root):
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

        names = [path.name for path in files]

        if key == "imagery" and files: names = [f"{len(files)} image(s)"]

        datasets.append({"key": key, "label": label, "folder": relative, "status": status, "required": requirement == "required", "files": names, "note": note})

        if key == "rainfall": rainfall = [describe_rainfall(path) for path in files]

    saved_path = folder / SAVED_INPUTS_NAME
    saved = None

    if saved_path.is_file():

        try:

            saved = json.loads(saved_path.read_text(encoding="utf-8"))

        except (OSError, ValueError):

            saved = None

    reference_root = reference_folder(folder, application_root)

    try:

        reference = load_reference_tables(reference_root).options()
        reference_error = None

    except (OSError, ValueError) as error:

        reference = None
        reference_error = str(error)

    for relative in REQUIRED_COLUMNS:

        present = (reference_root / relative.relative_to("reference")).is_file()
        status = "Loaded" if present else "Missing (required)"
        datasets.append({"key": relative.stem, "label": f"Reference: {relative.stem.replace('_', ' ')}", "folder": relative.parent.as_posix(), "status": status, "required": True, "files": [relative.name] if present else [], "note": "Cited coefficient/criteria table"})

    return {"folder": str(folder), "exists": exists, "datasets": datasets, "rainfallFiles": rainfall, "saved": saved, "reference": reference, "referenceError": reference_error, "referenceFolder": str(reference_root)}


def reference_folder(folder, application_root):
    """
    Prefer the project's own reference/ folder, else the application's.
    """

    own = folder / "reference"

    return own if own.is_dir() else Path(application_root) / "reference"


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


def load_rainfall_tables(folder, storm):
    """
    Load the chosen intensity table and optional depth table once units are confirmed.
    """

    storm = storm or {}
    name = storm.get("rainfallFile")
    depth_name = storm.get("depthFile")
    confirmed = bool(storm.get("rainfallUnitsConfirmed"))
    needs_confirmation = (name or depth_name) and not confirmed

    if needs_confirmation: raise ValueError("Confirm the rainfall table units in step 5 before calculating.")

    intensity = read_idf_file(rainfall_path(folder, name), storm.get("rainfallUnits") or None) if name else None
    depth = read_idf_file(rainfall_path(folder, depth_name), storm.get("depthUnits") or None) if depth_name else None

    return intensity, depth
