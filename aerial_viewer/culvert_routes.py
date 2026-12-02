"""
Flask endpoints for the culvert workflow: project inspection, Rational Method and PDF report.

Calculation and report code live in ``aerial_viewer.culvert``; this module only
parses requests, resolves the project folder and returns JSON or files.
"""

from base64 import b64decode
from binascii import Error as Base64Error
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

from flask import jsonify, request, send_file
from PIL import Image, UnidentifiedImageError
from rasterio.crs import CRS
from rasterio.errors import RasterioError

from .culvert import TOOL_NAME, TOOL_VERSION
from .culvert.design import SUPPORTED_RETURN_PERIODS, design_rational
from .culvert.geometry import crs_label, site_extent
from .culvert.project import inspect_project, load_rainfall_tables, output_file, rainfall_path, reference_folder, resolve_project_folder, save_inputs
from .culvert.reference import load_reference_tables
from .culvert.time_of_concentration import SHEET_FLOW_ROUGHNESS
from .culvert_imagery import render_extent


MAX_MAP_CAPTURE_BYTES = 20 * 1024 * 1024
MAX_MAP_CAPTURE_PIXELS = 6000 * 6000


def decode_map_capture(capture):
    """
    Validate the browser's PNG snapshot of the map and its projected extent.
    """

    if not isinstance(capture, dict): return None

    data_url = capture.get("image")
    extent = capture.get("extent")
    image = None

    if isinstance(data_url, str) and data_url.startswith("data:image/png;base64,"):

        encoded = data_url.split(",", 1)[1]

        if len(encoded) * 3 / 4 > MAX_MAP_CAPTURE_BYTES: raise ValueError("The map image is too large. Make the browser window smaller and try again.")

        try:

            image = b64decode(encoded, validate=True)

            with Image.open(BytesIO(image)) as picture:

                too_large = picture.width * picture.height > MAX_MAP_CAPTURE_PIXELS
                picture.verify()

        except (Base64Error, UnidentifiedImageError, OSError) as error:

            raise ValueError("The captured map image could not be read.") from error

        if too_large: raise ValueError("The map image is too large. Make the browser window smaller and try again.")

    valid_extent = isinstance(extent, list) and len(extent) == 4 and all(isinstance(value, (int, float)) for value in extent) and extent[2] > extent[0] and extent[3] > extent[1]

    if image is not None and not valid_extent: raise ValueError("The captured map image has no valid extent.")

    return {"image": image, "extent": extent if valid_extent else None, "units": capture.get("units"), "crs": capture.get("crs")}


def display_path(path, application_root):
    """
    Show paths relative to the application folder so reports do not expose one computer's layout.
    """

    try:

        return Path(path).resolve().relative_to(Path(application_root).resolve()).as_posix()

    except ValueError:

        return Path(path).name


def data_sources(app, folder, inputs):

    sources = [{"dataset": "Aerial imagery", "source": f'Image folder: {app.config.get("CATALOG_FOLDER", "—")}', "date": None}]
    storm = (inputs or {}).get("storm") or {}
    manual = storm.get("intensityOverride") not in (None, "")

    for key, label, units_key in (("rainfallFile", "Rainfall intensity (NOAA Atlas 14)", "rainfallUnits"), ("depthFile", "Rainfall depth (NOAA Atlas 14)", "depthUnits")):

        name = storm.get(key)

        if not name: continue

        path = rainfall_path(folder, name)
        modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
        sources.append({"dataset": label, "source": f"{display_path(path, app.config['CULVERT_APPLICATION_ROOT'])} ({storm.get(units_key) or 'units from file'})", "date": f"File modified {modified}"})

    if manual: sources.append({"dataset": "Rainfall intensity", "source": f'Entered by user: {storm.get("intensityOverrideReason", "")}', "date": None})

    sources.append({"dataset": "Drainage area", "source": "Measured on the aerial imagery in the map CRS" if ((inputs or {}).get("watershed") or {}).get("source") == "measured" else "Entered by user", "date": None})
    sources.append({"dataset": "Land cover", "source": "Area fractions entered by user; runoff coefficients from the reference table or user", "date": None})
    reference_root = reference_folder(folder, app.config["CULVERT_APPLICATION_ROOT"])

    for relative in ("reference/hydrology/runoff_coefficients.csv", "reference/criteria/frequency_factors.csv", "reference/criteria/design_criteria.csv"):

        path = reference_root.parent / relative

        if path.is_file():

            modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()
            sources.append({"dataset": "Reference table", "source": display_path(path, app.config["CULVERT_APPLICATION_ROOT"]), "date": f"File modified {modified}"})

    return sources


def site_capture(app, design, browser_capture):
    """
    Imagery under the measured watershed, rendered on the server.

    Falls back to the browser's screenshot when no catalog image covers the site.
    """

    watershed = design["watershed"]
    polygon = watershed.get("polygon")
    definition = watershed.get("crs")

    if not polygon or not definition: return browser_capture

    location = design["location"]
    outlet = [location["x"], location["y"]] if location else None
    extent = site_extent(polygon, outlet)

    try:

        rendered = render_extent(app.config["IMAGE_CATALOG"], definition, extent)

    except (OSError, ValueError, LookupError, RasterioError) as error:

        app.logger.warning("Site imagery could not be rendered: %s", error)
        rendered = None

    if rendered is None: return browser_capture

    image, covered = rendered
    units = CRS.from_user_input(definition).linear_units

    return {"image": image, "extent": covered, "units": units, "crs": crs_label(definition)}


def register_culvert_routes(app, application_root):

    app.config["CULVERT_APPLICATION_ROOT"] = application_root

    def project_folder(payload=None):

        folder = (payload or {}).get("folder") if payload is not None else request.args.get("folder")

        return resolve_project_folder(folder, application_root)

    def json_payload():

        payload = request.get_json(silent=True)

        if not isinstance(payload, dict): raise ValueError("Expected a JSON object.")

        return payload

    def calculate(payload):

        folder = project_folder(payload)
        inputs = payload.get("inputs") or {}
        intensity, depth = load_rainfall_tables(folder, inputs.get("storm"))
        reference = load_reference_tables(reference_folder(folder, application_root))

        return folder, inputs, design_rational(inputs, intensity, reference, depth)

    @app.get("/api/culvert/options")
    def culvert_options():

        roughness = [{"label": label, "n": value} for label, value in SHEET_FLOW_ROUGHNESS]

        return jsonify(tool={"name": TOOL_NAME, "version": TOOL_VERSION}, sheetRoughness=roughness, returnPeriods=SUPPORTED_RETURN_PERIODS)

    @app.get("/api/culvert/project")
    def culvert_project():

        folder = project_folder()

        return jsonify(inspect_project(folder, application_root))

    @app.post("/api/culvert/project")
    def save_culvert_project():

        payload = json_payload()
        folder = project_folder(payload)
        path = save_inputs(folder, payload.get("inputs"))

        return jsonify(saved=path)

    @app.post("/api/culvert/rational")
    def rational_method():

        _, _, design = calculate(json_payload())

        return jsonify(design)

    @app.post("/api/culvert/report")
    def culvert_report():

        payload = json_payload()
        capture = decode_map_capture(payload.get("map"))
        folder, inputs, design = calculate(payload)

        try:

            from .culvert.report import build_report

        except ImportError as error:

            return jsonify(error=f"PDF reports need reportlab and matplotlib. Install them with: pip install -r requirements.txt ({error})"), 503

        sources = data_sources(app, folder, inputs)
        capture = site_capture(app, design, capture)

        try:

            written = build_report(design, folder, capture, sources)

        except OSError as error:

            app.logger.warning("Culvert report could not be written: %s", error)

            return jsonify(error=f"The report could not be written to {folder / 'output'}. Close the PDF if it is open in another program and check folder access."), 503

        files = [{"kind": kind, "name": path.name, "path": str(path)} for kind, path in written.items()]

        return jsonify(design=design, files=files, folder=str(folder))

    @app.get("/api/culvert/output")
    def culvert_output():

        folder = project_folder()
        path = output_file(folder, request.args.get("name"))
        mimetypes = {".pdf": "application/pdf", ".csv": "text/csv", ".geojson": "application/geo+json"}
        mimetype = mimetypes.get(path.suffix.lower(), "application/octet-stream")
        download = request.args.get("download") == "1"
        response = send_file(path, mimetype=mimetype, as_attachment=download, download_name=path.name, max_age=0)
        response.headers["Cache-Control"] = "no-store"

        return response
