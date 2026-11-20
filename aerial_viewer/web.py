"""
Serve a local image catalog and render projected TIFF tiles on demand.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import Lock

from flask import Flask, Response, abort, jsonify, render_template, request, send_file, url_for
from rasterio.errors import RasterioError
from rasterio.transform import Affine

from .catalog import ImageCatalog
from .documents import DocumentStore
from .development import install_reload
from .tile_cache import TileCache
from .catalog_views import CatalogViews
from .points import project_points
from .point_exports import build_point_export
from .imagery import MAX_LEVEL, MIN_LEVEL, TILE_SIZE, crs_details, map_bounds, restore_raster, tile_png


PROJECT_DIRECTORY = Path(__file__).resolve().parent.parent
RENDERER_PATH = Path(__file__).resolve().with_name("imagery.py")
# A renderer change must also invalidate tiles already cached by the browser.
TILE_RENDER_VERSION = sha256(RENDERER_PATH.read_bytes()).hexdigest()[:12]
DEFAULT_IMAGE_DIRECTORY = Path("sample-data")


def resolve_image_folder(folder):

    path = Path(folder).expanduser()

    if path.drive and not path.is_absolute(): raise ValueError("Use a complete drive path, such as C:\\images.")

    return (path if path.is_absolute() else PROJECT_DIRECTORY / path).resolve()


def create_app(images_directory=None, database_path=None, settings_path=None, documents_path=None):

    template_directory = str(PROJECT_DIRECTORY / "templates")
    static_directory = str(PROJECT_DIRECTORY / "static")
    app = Flask(__name__, template_folder=template_directory, static_folder=static_directory, static_url_path="/static")
    app.config.update(TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"], TEMPLATES_AUTO_RELOAD=True, SEND_FILE_MAX_AGE_DEFAULT=0)
    install_reload(app, PROJECT_DIRECTORY)
    settings = Path(settings_path) if settings_path is not None else PROJECT_DIRECTORY / "catalog-settings.json"
    folder = str(images_directory) if images_directory is not None else str(DEFAULT_IMAGE_DIRECTORY)

    restore_saved_folder = images_directory is None and settings.is_file()

    if restore_saved_folder:

        with settings.open(encoding="utf-8") as source:

            folder = json.load(source)["folder"]

    image_root = resolve_image_folder(folder)

    catalog_directory = Path(database_path).parent / "catalogs" if database_path is not None else PROJECT_DIRECTORY / "catalogs"

    def database_for(root):

        identity = os.path.normcase(str(root.resolve()))
        name = sha256(identity.encode()).hexdigest()[:24] + ".sqlite3"

        return catalog_directory / name

    database = database_path if database_path is not None else database_for(image_root)
    catalog = ImageCatalog(image_root, database)
    app.config["IMAGE_CATALOG"] = catalog
    app.config["CATALOG_FOLDER"] = str(Path(folder).expanduser())
    app.config["SCAN_ERROR"] = None
    switch_lock = Lock()
    catalog_views = CatalogViews()
    document_database = documents_path or (Path(database_path).parent if database_path else PROJECT_DIRECTORY) / "documents.sqlite3"
    documents = DocumentStore(document_database)
    try:

        tile_cache = TileCache((Path(database_path).parent if database_path else PROJECT_DIRECTORY) / "tile-cache")

    except (OSError, sqlite3.Error) as error:

        app.logger.warning("Tile cache unavailable: %s", error)
        tile_cache = None

    @app.route("/api/tile-cache", methods=["GET", "DELETE"])
    def manage_tile_cache():

        if tile_cache is None: return jsonify(error="Tile cache unavailable; imagery is rendered without it."), 503

        if request.method == "DELETE": tile_cache.clear()

        return jsonify(tile_cache.usage())

    @app.get("/api/documents")
    def list_documents():

        page = int(request.args.get("page", "1"))

        return jsonify(**documents.list(page), defaultFolder=app.config["CATALOG_FOLDER"])

    @app.get("/api/documents/<identity>")
    def get_document(identity):

        record = documents.get(identity, external=request.args.get("features") == "external")

        if record is None: abort(404, description="Document not found.")

        return jsonify(record)

    @app.route("/api/documents/<identity>/features", methods=["GET", "POST"])
    def document_features(identity):

        if documents.get(identity, external=True) is None: abort(404, description="Document not found.")

        if request.method == "GET": return jsonify(documents.features(identity, request.args))

        payload = request.get_json()

        if not isinstance(payload, dict): raise ValueError("Expected a feature operation.")

        try:

            result = documents.mutate_features(identity, payload.get("revision"), payload)

        except LookupError as error:

            return jsonify(error=str(error)), 409

        return jsonify(result)

    @app.post("/api/documents/<identity>/points/export")
    def export_points(identity):

        output, filename, mimetype, count = build_point_export(documents, identity, request.get_json())

        try:

            response = send_file(output, mimetype=mimetype, as_attachment=True, download_name=filename, max_age=0)
            response.headers["X-Point-Count"] = str(count)
            response.headers["Cache-Control"] = "no-store"
            response.call_on_close(output.close)

            return response

        except BaseException:

            output.close()
            raise

    @app.post("/api/documents")
    def create_document():

        payload = request.get_json()

        if not isinstance(payload, dict): raise ValueError("Expected a document object.")

        state = payload.get("state")

        if state is None:

            state = {"root": app.config["CATALOG_FOLDER"], "groups": [{"id": "background", "name": "Background Images", "visible": True, "opacity": 100}], "layers": [], "memberships": {}, "activeGroupId": "background", "items": []}

        return jsonify(documents.save(payload.get("name"), state)), 201

    @app.put("/api/documents/<identity>")
    def save_document(identity):

        payload = request.get_json()

        if not isinstance(payload, dict): raise ValueError("Expected a document object.")

        try:

            record = documents.save(payload.get("name"), payload.get("state"), identity, payload.get("revision"), payload.get("operationId"))

        except LookupError as error:

            return jsonify(error=str(error)), 409

        return jsonify(record)

    try:

        catalog.scan()

    except (OSError, ValueError) as error:

        app.config["SCAN_ERROR"] = str(error)

    @app.get("/")
    def index():

        static_root = PROJECT_DIRECTORY / "static"
        asset_paths = [*static_root.glob("*.js"), static_root / "viewer.css"]
        asset_version = max(path.stat().st_mtime_ns for path in asset_paths)
        page = render_template("index.html", tile_size=TILE_SIZE, min_level=MIN_LEVEL, max_level=MAX_LEVEL, asset_version=asset_version)
        response = Response(page)
        response.cache_control.no_store = True

        return response

    @app.post("/api/points/project")
    def project_document_points():

        data = request.get_json(silent=True) or {}

        try:

            points = project_points(data.get("points"), data.get("crs", ""))

        except (ValueError, TypeError, RasterioError) as error:

            return jsonify(error=str(error)), 400

        return jsonify(points=points)

    @app.get("/api/catalog")
    def image_library():

        catalog = app.config["IMAGE_CATALOG"]
        projection = catalog.projection(request.args.get("crs", "").strip())
        target_crs = catalog.projection_crs(projection["id"]) if projection is not None else None
        def build_entry(record):

            image_name = Path(record["relative_path"]).name
            entry = {
                "id": record["id"],
                "name": image_name,
                "path": record["relative_path"],
                "sizeBytes": record["size_bytes"],
                "status": record["status"],
                "error": record["error"],
            }

            if record["status"] == "ready":

                raster = restore_raster(record)
                source_bounds = [record["west"], record["south"], record["east"], record["north"]]
                source_crs = crs_details(raster.crs)
                entry.update(
                    width=raster.width,
                    height=raster.height,
                    crs=source_crs,
                    sourceBounds=source_bounds,
                )

                try:

                    bounds = map_bounds(raster, target_crs)
                    revision = f'{record["fingerprint"]}-{TILE_RENDER_VERSION}'
                    tile_base = url_for("render_tile", image_id=record["id"], revision=revision, projection_id=projection["id"], level=0, column=0, row=0)
                    tile_url = tile_base.removesuffix("/tiles/0/0/0.png")
                    entry.update(bounds=bounds, url=tile_url)

                except (ValueError, RasterioError) as error:

                    entry.update(status="error", error=f"Cannot display this image in the selected map CRS. {error}")

            return entry

        spatial = any(request.args.get(key) for key in ["manifest","bbox","page","id","extent"])

        if spatial:

            result = catalog_views.query(catalog, projection, build_entry, request.args)

            return jsonify(**result, map=projection, root=app.config["CATALOG_FOLDER"], scanError=app.config["SCAN_ERROR"])

        images = [build_entry(record) for record in catalog.records()]

        return jsonify(images=images, map=projection, root=app.config["CATALOG_FOLDER"], scanError=app.config["SCAN_ERROR"])

    @app.post("/api/catalog/folder")
    def select_folder():

        payload = request.get_json()
        folder = payload.get("folder") if isinstance(payload, dict) else None

        invalid_folder_input = not isinstance(folder, str) or not folder.strip()

        if invalid_folder_input: raise ValueError("Enter a path to an image folder.")

        folder_path = Path(folder.strip()).expanduser()
        root = resolve_image_folder(folder_path)
        saved_folder = str(root) if folder_path.is_absolute() else str(folder_path)

        folder_unavailable = not root.is_dir()

        if folder_unavailable: raise ValueError(f"The folder is unavailable. Check the path and drive connection: {root}")

        with switch_lock:

            changed = root != app.config["IMAGE_CATALOG"].root
            candidate = ImageCatalog(root, database_for(root))
            result = candidate.scan()
            settings.parent.mkdir(parents=True, exist_ok=True)
            temporary = settings.with_suffix(".tmp")

            with temporary.open("w", encoding="utf-8") as output:

                json.dump({"folder": saved_folder}, output, indent=2)

            temporary.replace(settings)
            app.config["IMAGE_CATALOG"] = candidate
            app.config["CATALOG_FOLDER"] = saved_folder
            catalog_views.clear()
            app.config["SCAN_ERROR"] = None

        return jsonify(root=saved_folder, changed=changed, **result)

    @app.post("/api/catalog/scan")
    def scan_library():

        catalog = app.config["IMAGE_CATALOG"]
        result = catalog.scan()
        catalog_views.clear()
        app.config["SCAN_ERROR"] = None

        return jsonify(result)

    @app.get("/api/catalog/browse")
    def browse_folder():

        catalog = app.config["IMAGE_CATALOG"]
        folder = Path(request.args.get("folder", "").strip() or catalog.root).expanduser()

        relative_folder_path = not folder.is_absolute()

        if relative_folder_path: raise ValueError("Enter an absolute folder path.")

        folder_unavailable = not folder.is_dir()

        if folder_unavailable: raise ValueError("This folder is unavailable. Check the path or network connection.")

        folder = folder.resolve()
        children = sorted((entry for entry in folder.iterdir() if entry.is_dir()), key=lambda entry: entry.name.casefold())
        directories = [{"name": entry.name, "path": str(entry)} for entry in children]
        drives = os.listdrives() if hasattr(os, "listdrives") else [str(Path.home().anchor)]
        locations = list(dict.fromkeys([str(catalog.root), *drives]))
        parent = str(folder.parent) if folder.parent != folder else None

        return jsonify(folder=str(folder), parent=parent, directories=directories, locations=locations)

    @app.post("/api/catalog/<int:image_id>/crs")
    def assign_source_crs(image_id):

        catalog = app.config["IMAGE_CATALOG"]
        payload = request.get_json()
        definition = payload.get("crs") if isinstance(payload, dict) else None

        invalid_crs_input = not isinstance(definition, str)

        if invalid_crs_input: raise ValueError("Enter a source CRS, such as EPSG:7599.")

        catalog.assign_crs(image_id, definition)
        catalog_views.clear()

        return jsonify(status="updated")

    @app.get("/api/images/<int:image_id>/<revision>/<projection_id>/tiles/<int(signed=True):level>/<int(signed=True):column>/<int(signed=True):row>.png")
    def render_tile(image_id, revision, projection_id, level, column, row):

        catalog = app.config["IMAGE_CATALOG"]

        unsupported_tile_level = not MIN_LEVEL <= level <= MAX_LEVEL

        if unsupported_tile_level: abort(404)

        record = catalog.record(image_id)

        image_unavailable = record is None or record["status"] != "ready"

        if image_unavailable: abort(404)

        expected_revision = f'{record["fingerprint"]}-{TILE_RENDER_VERSION}'

        if expected_revision != revision: abort(409, description="The image changed. Scan the folder and refresh the library.")

        source = catalog.path_for(record["relative_path"])

        try:

            fingerprint, _, _ = catalog.fingerprint(source, record["assigned_crs"])

        except (OSError, ValueError):

            abort(409, description="The image is unavailable or changed. Scan the folder again.")

        if fingerprint != record["fingerprint"]: abort(409, description="The image changed. Scan the folder again.")

        map_crs = catalog.projection_crs(projection_id)
        raster = restore_raster(record)
        west, south, east, north = map_bounds(raster, map_crs)
        resolution = 1 / (2**level)
        span = resolution * TILE_SIZE
        tile_west = column * span
        tile_north = -row * span
        overlaps = tile_west < east and tile_west + span > west and tile_north > south and tile_north - span < north

        if not overlaps: abort(404)

        placement = Affine(resolution, 0, tile_west, 0, -resolution, tile_north)
        cache_source = str(source.resolve())
        address = f"{projection_id}/{level}/{column}/{row}"
        rendered = None

        def render():

            nonlocal rendered

            if rendered is None: rendered = tile_png(source, raster, map_crs, placement)

            return rendered

        cache_unavailable = tile_cache is None

        try:

            content = render() if cache_unavailable else tile_cache.get_or_create(cache_source, revision, address, render)

        except (OSError, sqlite3.Error) as error:

            app.logger.warning("Tile cache unavailable; rendering without cache: %s", error)
            cache_unavailable = True
            content = render()

        response = Response(content, mimetype="image/png")
        if cache_unavailable:

            response.headers["X-Tile-Cache-Status"] = "unavailable"
            response.cache_control.no_store = True

            return response

        response.cache_control.private = True
        response.cache_control.max_age = 86400

        return response

    @app.errorhandler(ValueError)
    def invalid_input(error):

        return jsonify(error=str(error)), 400

    @app.errorhandler(LookupError)
    def missing_record(error):

        return jsonify(error=str(error)), 404

    @app.errorhandler(RasterioError)
    def raster_error(error):

        app.logger.warning("Raster read failed: %s", error)

        return jsonify(error="The TIFF could not be read. Scan the folder again and check the image entry."), 422

    @app.errorhandler(OSError)
    @app.errorhandler(sqlite3.Error)
    def storage_error(error):

        app.logger.warning("Catalog storage operation failed: %s", error)

        return jsonify(error="The image folder or catalog could not be accessed. Check file access and retry."), 503

    return app
