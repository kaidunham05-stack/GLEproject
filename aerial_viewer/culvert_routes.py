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
from .culvert.dnr_elevation import ElevationUnavailable, fetch_elevation
from .culvert.elevation import ELEVATION_FOLDER, SUGGESTED_LENGTH_METERS, ElevationModel, culvert_elevations, suggest_culvert
from .culvert.geometry import crs_label, projected_crs, site_extent, to_wgs84, validate_polygon
from .culvert.landcover import LandCoverGrid, apply_recognition, drainage_grid, paint, pick, polygons, recognize, replace, summarize
from .culvert.noaa import RainfallUnavailable, fetch_rainfall
from .culvert.project import inspect_project, load_rainfall_tables, output_file, rainfall_path, reference_folder, resolve_project_folder, save_inputs
from .culvert.reference import load_reference_tables
from .culvert.time_of_concentration import SHEET_FLOW_ROUGHNESS
from .culvert.units import DisplayUnits, crs_units_to_meters, normalize_unit_system
from .culvert_imagery import render_extent
from .culvert_landcover import read_bands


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
        is_sample = "synthetic" in name.lower()
        sources.append({"dataset": "Rainfall (synthetic sample, not NOAA)" if is_sample else label, "source": f"{display_path(path, app.config['CULVERT_APPLICATION_ROOT'])} ({storm.get(units_key) or 'units from file'})", "date": f"File modified {modified}"})

    if manual: sources.append({"dataset": "Rainfall intensity", "source": f'Entered by user: {storm.get("intensityOverrideReason", "")}', "date": None})

    sources.append({"dataset": "Drainage area", "source": "Measured on the aerial imagery in the map CRS" if ((inputs or {}).get("watershed") or {}).get("source") == "measured" else "Entered by user", "date": None})
    traced = bool(((inputs or {}).get("landCoverMap") or {}).get("polygons"))
    land_cover_source = "Recognized from the aerial imagery and edited by user; C and CN from the reference tables" if traced else "Area fractions typed or traced by user; runoff coefficients from the reference table or user"
    sources.append({"dataset": "Land cover", "source": land_cover_source, "date": None})
    reference_root = reference_folder(folder, app.config["CULVERT_APPLICATION_ROOT"])

    tables = sorted(path.relative_to(reference_root).as_posix() for path in reference_root.glob("*/*.csv"))
    sources.append({"dataset": "Reference tables", "source": f'In reference/: {", ".join(tables)}', "date": None})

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


def site_coordinates(inputs):
    """
    Latitude and longitude of the culvert, or of the drainage area when no culvert is set.
    """

    outlet = inputs.get("outlet") or {}
    watershed = inputs.get("watershed") or {}
    polygon = watershed.get("polygon")

    if outlet.get("crs"):

        point = (float(outlet["x"]), float(outlet["y"]))
        definition = outlet["crs"]

    elif polygon and watershed.get("crs"):

        point = tuple(sum(vertex[axis] for vertex in polygon) / len(polygon) for axis in (0, 1))
        definition = watershed["crs"]

    else:

        raise ValueError("Set the drainage area or culvert location in step 2 first, so the tool knows which site to ask NOAA about.")

    longitude, latitude = to_wgs84([point], definition)[0]

    return latitude, longitude


def land_cover_edit(app, reference, payload):
    """
    Recognize or edit the land cover grid of a drainage area and summarize it.

    The browser keeps the encoded grid and sends it back with each edit, so the
    server holds no state between requests.
    """

    drainage = payload.get("drainage") or {}
    polygon = validate_polygon(drainage.get("polygon"))
    definition = drainage.get("crs")

    if not definition: raise ValueError("Trace the drainage area first (Drainage → Trace drainage area).")

    meters_per_unit = crs_units_to_meters(projected_crs(definition).linear_units)
    hsg = str(payload.get("hsg") or "B").upper()
    action = payload.get("action")
    name = str(payload.get("landCover") or "").strip()
    messages = []
    warnings = []
    sources = []

    if action == "recognize":

        grid = drainage_grid(polygon, meters_per_unit)
        bands, sources = read_bands(app.config["IMAGE_CATALOG"], definition, grid)
        classes, warnings = recognize(bands, grid.inside, grid.cell * meters_per_unit)
        apply_recognition(grid, classes, reference.recognition_defaults())
        messages.append(f"Recognized land cover from {len(sources)} image{'s' if len(sources) != 1 else ''}. Check it against the imagery and fix any patches.")

    else:

        grid = LandCoverGrid.decode(payload.get("state"))
        expected = drainage_grid(polygon, meters_per_unit)
        stale = expected.codes.shape != grid.codes.shape or expected.transform != grid.transform

        if stale: raise ValueError("The drainage area changed since the land cover was recognized. Recognize it again.")

        if action in ("paint", "pick") and not name: raise ValueError("Choose a land cover type first.")

        if action == "paint":

            result = paint(grid, payload.get("ring") or [], name)

            if result["trimmed"]: messages.append(f"The polygon was trimmed to the drainage area; {name} now covers the part inside it.")

            else: messages.append(f"Painted {name}.")

        elif action == "pick":

            result = pick(grid, payload.get("point") or [], name)
            messages.append(f"Changed a {result['previous'] or 'unassigned'} patch to {name}.")

        elif action == "replace":

            replace(grid, payload.get("previous"), name)
            messages.append(f"Changed all {payload.get('previous') or 'unassigned'} cover to {name or 'unassigned'}.")

        elif action != "summary":

            raise ValueError("Unknown land cover action.")

    summary = summarize(grid, reference, hsg, meters_per_unit)

    return {"state": grid.encode(), "polygons": polygons(grid), "summary": summary, "messages": messages, "warnings": warnings, "images": sources, "cellSize": grid.cell * meters_per_unit}


def map_point(value, name):

    valid = isinstance(value, (list, tuple)) and len(value) >= 2 and all(isinstance(number, (int, float)) and not isinstance(number, bool) for number in value[:2])

    if not valid: raise ValueError(f"The {name} needs map X and Y coordinates.")

    return [float(value[0]), float(value[1])]


def elevation_extent(inputs, extra_points=()):
    """
    Box around the drainage area, culvert and any extra points, padded so ditches and the road fit.
    """

    watershed = inputs.get("watershed") or {}
    outlet = inputs.get("outlet") or {}
    points = [point[:2] for point in watershed.get("polygon") or []]

    if outlet.get("x") is not None: points.append([outlet["x"], outlet["y"]])

    points.extend(extra_points)

    if not points: raise ValueError("Trace the drainage area or place the culvert first, so the tool knows where to get elevation.")

    return site_extent(points, None, padding=0.1)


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

        elevation = ElevationModel(elevation_folders(payload))

        return folder, inputs, design_rational(inputs, intensity, reference, depth, elevation)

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

    @app.post("/api/culvert/rainfall")
    def download_rainfall():

        payload = json_payload()
        latitude, longitude = site_coordinates(payload.get("inputs") or {})
        # A blank folder means the application folder, so the shipped sample stays unchanged.
        folder = project_folder(payload) if str(payload.get("folder") or "").strip() else Path(application_root)

        try:

            names = fetch_rainfall(folder, latitude, longitude)

        except RainfallUnavailable as error:

            return jsonify(error=str(error)), 503

        return jsonify(files=names, latitude=latitude, longitude=longitude)

    def elevation_folders(payload):
        """
        The project's elevation folder first, then the application's (where downloads go when no folder is set).
        """

        folders = [project_folder(payload) / ELEVATION_FOLDER, Path(application_root) / ELEVATION_FOLDER]

        return list(dict.fromkeys(folders))

    def download_folder(payload):

        # A blank folder means the application folder, so the shipped sample stays unchanged.
        return project_folder(payload) if str(payload.get("folder") or "").strip() else Path(application_root)

    @app.post("/api/culvert/elevation/download")
    def download_elevation():

        payload = json_payload()
        crs = (payload.get("inputs") or {}).get("watershed", {}).get("crs") or payload.get("crs")

        if not crs: raise ValueError("Trace the drainage area or place the culvert first.")

        extra = [map_point(point, "point") for point in payload.get("points") or []]
        extent = elevation_extent(payload.get("inputs") or {}, extra)

        try:

            name = fetch_elevation(download_folder(payload), extent, crs)

        except ElevationUnavailable as error:

            return jsonify(error=str(error)), 503

        return jsonify(file=name)

    @app.post("/api/culvert/elevation/culvert")
    def culvert_from_elevation():
        """
        Length, slope, inlet invert and road elevation for a culvert drawn inlet → outlet.

        With ``download`` set, the DEM for the site is downloaded first when no tile covers both ends.
        """

        payload = json_payload()
        inlet = map_point(payload.get("inlet"), "culvert inlet")
        outlet = map_point(payload.get("outlet"), "culvert outlet")
        crs = payload.get("crs")

        if not crs: raise ValueError("The culvert needs the map CRS.")

        units = DisplayUnits(normalize_unit_system(payload.get("unitSystem")))
        model = ElevationModel(elevation_folders(payload))
        covered = all(value is not None for value in model.sample([inlet, outlet], crs))
        downloaded = None

        if not covered and payload.get("download"):

            inputs = {**(payload.get("inputs") or {}), "outlet": {"x": outlet[0], "y": outlet[1], "crs": crs}}

            try:

                downloaded = fetch_elevation(download_folder(payload), elevation_extent(inputs, [inlet]), crs)

            except ElevationUnavailable as error:

                return jsonify(error=str(error)), 503

            model = ElevationModel(elevation_folders(payload))

        if not model: raise ValueError("No elevation data yet. Press Download elevation, or put DEM GeoTIFFs in data/elevation/.")

        result = culvert_elevations(model, inlet, outlet, crs)
        length = lambda value: None if value is None else units.from_si("length", value)
        tile, _ = model.covering(*inlet, crs)

        return jsonify(
            length=length(result["length"]),
            slope=result["slope"],
            inletInvert=length(result["inletGround"]),
            outletInvert=length(result["outletGround"]),
            roadElevation=length(result["roadCrest"]),
            crestStation=length(result["crestStation"]),
            profile=[{"station": length(point["station"]), "elevation": length(point["elevation"])} for point in result["profile"]],
            warnings=result["warnings"],
            source=f"{tile.source} ({tile.datum})" if tile else "",
            downloaded=downloaded,
            units=units.label("length"),
        )

    @app.post("/api/culvert/elevation/suggest")
    def suggest_culvert_location():
        """
        Suggested culvert at the drainage area's lowest ground, downloading elevation first when asked.
        """

        payload = json_payload()
        inputs = payload.get("inputs") or {}
        watershed = inputs.get("watershed") or {}
        polygon = validate_polygon(watershed.get("polygon")) if watershed.get("polygon") else None
        crs = watershed.get("crs")

        if not polygon or not crs: raise ValueError("Trace the drainage area first (Drainage → Trace drainage area); the suggestion looks for its lowest ground.")

        units = DisplayUnits(normalize_unit_system(payload.get("unitSystem")))
        model = ElevationModel(elevation_folders(payload))
        statistics = model.polygon_statistics(polygon, crs) if model else None
        downloaded = None

        if (statistics is None or statistics["coverage"] < 0.95) and payload.get("download"):

            # Reach past the boundary by the culvert length so the outlet side is covered too.
            margin = 1.5 * SUGGESTED_LENGTH_METERS / crs_units_to_meters(projected_crs(crs).linear_units)
            west, south, east, north = elevation_extent({"watershed": watershed})
            extent = [west - margin, south - margin, east + margin, north + margin]

            try:

                downloaded = fetch_elevation(download_folder(payload), extent, crs)

            except ElevationUnavailable as error:

                return jsonify(error=str(error)), 503

            model = ElevationModel(elevation_folders(payload))

        suggestion = suggest_culvert(model, polygon, crs)

        return jsonify(
            inlet=suggestion["inlet"],
            outlet=suggestion["outlet"],
            crs=crs,
            lowElevation=units.from_si("length", suggestion["lowGround"]),
            length=units.from_si("length", SUGGESTED_LENGTH_METERS),
            notes=suggestion["notes"],
            downloaded=downloaded,
            units=units.label("length"),
        )

    @app.post("/api/culvert/elevation/sample")
    def sample_elevation():

        payload = json_payload()
        crs = payload.get("crs")
        points = [map_point(point, "point") for point in payload.get("points") or []]

        if not crs or not points: raise ValueError("Send map points and their CRS.")

        units = DisplayUnits(normalize_unit_system(payload.get("unitSystem")))
        model = ElevationModel(elevation_folders(payload))
        elevations = model.sample(points, crs)

        return jsonify(elevations=[None if value is None else units.from_si("length", value) for value in elevations], units=units.label("length"), sources=model.sources())

    @app.post("/api/culvert/landcover")
    def land_cover():

        payload = json_payload()
        reference = load_reference_tables(reference_folder(project_folder(payload), application_root))

        return jsonify(land_cover_edit(app, reference, payload))

    @app.post("/api/culvert/rational")
    def rational_method():

        _, _, design = calculate(json_payload())

        return jsonify(design)

    @app.post("/api/culvert/report")
    def culvert_report():

        payload = json_payload()
        capture = decode_map_capture(payload.get("map"))
        folder, inputs, design = calculate(payload)
        culvert_error = (design["culvert"] or {}).get("error") or (design.get("stormDrain") or {}).get("error")

        if culvert_error: raise ValueError(culvert_error)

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
