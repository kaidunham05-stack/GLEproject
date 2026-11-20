"""
Index local TIFFs and their georeferencing in a persistent SQLite catalog.
"""

from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
from threading import Lock

from rasterio.crs import CRS
from rasterio.errors import RasterioError

from .imagery import MissingCRS, crs_details, inspect_raster, map_bounds, raster_metadata, read_crs


TIFF_SUFFIXES = {".tif", ".tiff"}
WORLD_SUFFIXES = (".tfw", ".tifw", ".tiffw", ".wld")
MAX_SIDECAR_SIZE = 64 * 1024
SCHEMA = """
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    relative_path TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    modified_ns INTEGER NOT NULL,
    assigned_crs TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    error TEXT,
    crs_wkt TEXT,
    width INTEGER,
    height INTEGER,
    west REAL,
    south REAL,
    east REAL,
    north REAL,
    metadata TEXT
);
CREATE TABLE IF NOT EXISTS projections (
    id TEXT PRIMARY KEY,
    crs_wkt TEXT NOT NULL
);
"""


def raise_scan_error(error):

    raise error


def sidecar_text(path):

    with path.open("rb") as source:

        content = source.read(MAX_SIDECAR_SIZE + 1)

    sidecar_too_large = len(content) > MAX_SIDECAR_SIZE

    if sidecar_too_large: raise ValueError(f"{path.name} exceeds 64 KiB.")

    encoding = "utf-16" if content.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"

    return content.decode(encoding)


def source_files(path):

    siblings = {child.name.casefold(): child for child in path.parent.iterdir() if child.is_file()}
    stem = path.stem.casefold()
    worlds = [siblings[stem + suffix] for suffix in WORLD_SUFFIXES if stem + suffix in siblings]
    projection = siblings.get(stem + ".prj")
    companions = [path, *worlds]

    if projection is not None: companions.append(projection)

    for suffix in (".aux.xml", ".ovr", ".msk", ".xml"):

        companion = siblings.get(path.name.casefold() + suffix)

        if companion is not None: companions.append(companion)

    return worlds, projection, companions


class ImageCatalog:
    """
    Keep source files, saved CRS assignments, and render metadata in SQLite.
    """

    def __init__(self, root, database):

        self.root = Path(root).resolve()
        self.database = Path(database)
        self.lock = Lock()
        self.database.parent.mkdir(parents=True, exist_ok=True)

        with closing(self.connect()) as connection:

            connection.executescript(SCHEMA)

    def connect(self):

        """
        Return a connection whose caller owns closing and transaction handling.
        """

        connection = sqlite3.connect(self.database, timeout=30)
        connection.row_factory = sqlite3.Row

        return connection

    def path_for(self, relative_path):

        path = self.root / relative_path
        inside_root = path.resolve().is_relative_to(self.root)

        if not inside_root: raise ValueError("An image or sidecar resolves outside the images folder.")

        return path

    def fingerprint(self, path, assigned_crs):

        worlds, projection, companions = source_files(path)
        signature = []

        for companion in companions:

            relative = companion.resolve().relative_to(self.root)
            stat = companion.stat()
            signature.append((relative.as_posix(), stat.st_size, stat.st_mtime_ns))

        definition = json.dumps((str(self.root), signature, assigned_crs), sort_keys=True).encode()
        fingerprint = sha256(definition).hexdigest()[:24]

        return fingerprint, worlds, projection

    def index_image(self, connection, path, assigned_crs="", force=False):

        relative_path = path.relative_to(self.root).as_posix()
        previous = connection.execute("SELECT * FROM images WHERE relative_path = ?", (relative_path,)).fetchone()
        fingerprint, worlds, projection = self.fingerprint(path, assigned_crs)

        reuse_indexed_metadata = previous is not None and previous["fingerprint"] == fingerprint and previous["status"] == "ready" and not force

        if reuse_indexed_metadata: return False

        stat = path.stat()
        values = {
            "relative_path": relative_path,
            "fingerprint": fingerprint,
            "size_bytes": stat.st_size,
            "modified_ns": stat.st_mtime_ns,
            "assigned_crs": assigned_crs,
            "status": "ready",
            "error": None,
            "crs_wkt": None,
            "width": None,
            "height": None,
            "west": None,
            "south": None,
            "east": None,
            "north": None,
            "metadata": None,
        }

        try:

            multiple_world_files = len(worlds) > 1

            if multiple_world_files: raise ValueError("Multiple world files match this TIFF. Keep one authoritative world file.")

            world = sidecar_text(worlds[0]) if worlds else None
            projection_text = sidecar_text(projection) if projection is not None else None
            raster = inspect_raster(path, world, projection_text, assigned_crs)
            west, south, east, north = map_bounds(raster, raster.crs)
            source_metadata = json.dumps(raster_metadata(raster))
            values.update(
                crs_wkt=raster.crs.to_wkt(),
                width=raster.width,
                height=raster.height,
                west=west,
                south=south,
                east=east,
                north=north,
                metadata=source_metadata,
            )
            current_fingerprint, _, _ = self.fingerprint(path, assigned_crs)

            if current_fingerprint != fingerprint: raise ValueError("The image changed during indexing. Scan the folder again after the file is copied.")

        except MissingCRS as error:

            values.update(status="needs_crs", error=str(error))

        except (ValueError, OSError, UnicodeError, RasterioError) as error:

            values.update(status="error", error=str(error))

        columns = ", ".join(values)
        parameters = ", ".join(":" + name for name in values)
        updates = ", ".join(name + "=excluded." + name for name in values if name != "relative_path")
        statement = f"INSERT INTO images ({columns}) VALUES ({parameters}) ON CONFLICT(relative_path) DO UPDATE SET {updates}"
        connection.execute(statement, values)

        return True

    def scan(self):

        folder_unavailable = not self.root.is_dir()

        if folder_unavailable: raise OSError(f"The image folder is unavailable: {self.root}")

        with self.lock, closing(self.connect()) as connection, connection:

            previous = {row["relative_path"]: row["assigned_crs"] for row in connection.execute("SELECT relative_path, assigned_crs FROM images")}
            found = set()
            changed = 0

            for directory, _folders, filenames in os.walk(self.root, onerror=raise_scan_error):

                for filename in sorted(filenames):

                    unsupported_image_suffix = Path(filename).suffix.lower() not in TIFF_SUFFIXES

                    if unsupported_image_suffix: continue

                    path = Path(directory) / filename
                    relative = path.relative_to(self.root).as_posix()
                    self.path_for(relative)
                    found.add(relative)
                    assigned = previous.get(relative, "")
                    changed += self.index_image(connection, path, assigned)

            removed = previous.keys() - found
            connection.executemany("DELETE FROM images WHERE relative_path = ?", [(name,) for name in removed])

            return {"found": len(found), "updated": changed, "removed": len(removed)}

    def records(self):

        with closing(self.connect()) as connection:

            return connection.execute("SELECT * FROM images ORDER BY relative_path COLLATE NOCASE").fetchall()

    def record(self, image_id):

        with closing(self.connect()) as connection:

            return connection.execute("SELECT * FROM images WHERE id = ?", (image_id,)).fetchone()

    def assign_crs(self, image_id, definition):

        crs = read_crs(definition)

        with self.lock, closing(self.connect()) as connection, connection:

            record = connection.execute("SELECT * FROM images WHERE id = ?", (image_id,)).fetchone()

            if record is None: raise LookupError("This image is no longer in the catalog. Scan the folder again.")

            path = self.path_for(record["relative_path"])
            self.index_image(connection, path, crs.to_wkt(), force=True)

    def projection(self, definition=""):

        records = self.records()

        if definition:

            crs = read_crs(definition)

        else:

            first = next((row for row in records if row["status"] == "ready"), None)

            if first is None: return None

            crs = CRS.from_wkt(first["crs_wkt"])

        wkt = crs.to_wkt()
        projection_id = sha256(wkt.encode()).hexdigest()[:24]

        with closing(self.connect()) as connection, connection:

            connection.execute("INSERT OR IGNORE INTO projections (id, crs_wkt) VALUES (?, ?)", (projection_id, wkt))

        return {"id": projection_id, "crs": crs_details(crs), "definition": crs.to_string(), "origin": [0, 0], "baseResolution": 1}

    def projection_crs(self, projection_id):

        with closing(self.connect()) as connection:

            record = connection.execute("SELECT crs_wkt FROM projections WHERE id = ?", (projection_id,)).fetchone()

        if record is None: raise LookupError("The map projection is unknown. Reload the image library.")

        return CRS.from_wkt(record["crs_wkt"])
