"""
Read LiDAR elevation (DEM GeoTIFFs in ``data/elevation/``) for culvert and watershed values.

Elevations are bare-earth ground from the DEM, bilinearly interpolated, and returned in
metres (SI internally, like the rest of the culvert package). Each GeoTIFF may have a
``<name>.json`` sidecar giving its vertical units, datum and source; without one the
vertical units are taken to be the horizontal CRS units (true for the Dane County LiDAR
tiles, which are NAVD88 US survey feet in EPSG:7599).

Nothing here depends on Flask or the browser.
"""

from dataclasses import dataclass
import json
from math import ceil, floor, hypot
from pathlib import Path

import numpy as np
import rasterio
from rasterio import features
from rasterio.crs import CRS
from rasterio.errors import RasterioError
from rasterio.warp import transform
from rasterio.windows import Window, from_bounds

from .units import crs_units_to_meters


ELEVATION_FOLDER = Path("data") / "elevation"
PROFILE_POINTS = 200
MAX_STATISTICS_CELLS = 4_000_000
# The road crest is looked for away from the culvert ends, where the ground is the channel.
CREST_SEARCH_MARGIN = 0.15
# Suggested culvert: from the lowest ground in the drainage area, this far toward the lowest ground nearby.
SUGGESTED_LENGTH_METERS = 20.0
SUGGESTION_DIRECTIONS = 72
# Lowest point uses a 3 × 3 mean so a single low LiDAR cell (a pit or noise) does not decide.
LOW_POINT_SMOOTHING = 3


@dataclass
class ElevationTile:
    """
    One DEM GeoTIFF with its vertical conversion and description.
    """

    path: Path
    crs: CRS
    bounds: tuple
    to_meters: float
    datum: str
    source: str


def tile_metadata(path, crs):
    """
    Vertical units, datum and source from the sidecar, or from the horizontal CRS units.
    """

    sidecar = path.with_suffix(".json")
    details = {}

    if sidecar.is_file():

        try:

            details = json.loads(sidecar.read_text(encoding="utf-8"))

        except (OSError, ValueError):

            details = {}

    units = details.get("verticalUnits") or (crs.linear_units if crs and crs.is_projected else "metre")

    try:

        to_meters = crs_units_to_meters(units)

    except ValueError:

        to_meters = 1.0

    return to_meters, details.get("verticalDatum") or "datum not stated", details.get("source") or path.name


class ElevationModel:
    """
    The DEM tiles found in a project's elevation folders, searched in order.
    """

    def __init__(self, folders):

        self.tiles = []

        for folder in folders:

            directory = Path(folder)

            if not directory.is_dir(): continue

            for path in sorted(directory.glob("*.tif")) + sorted(directory.glob("*.tiff")):

                try:

                    with rasterio.open(path) as dataset:

                        crs = dataset.crs
                        bounds = tuple(dataset.bounds)

                except (OSError, RasterioError):

                    continue

                if crs is None: continue

                to_meters, datum, source = tile_metadata(path, crs)
                self.tiles.append(ElevationTile(path, crs, bounds, to_meters, datum, source))

    def __bool__(self):

        return bool(self.tiles)

    def sources(self):

        return sorted({f"{tile.source} ({tile.datum})" for tile in self.tiles})

    def covering(self, x, y, definition):
        """
        The first tile whose extent contains the point, and the point in that tile's CRS.
        """

        for tile in self.tiles:

            xs, ys = transform(definition, tile.crs, [x], [y])
            west, south, east, north = tile.bounds

            if west <= xs[0] <= east and south <= ys[0] <= north: return tile, (xs[0], ys[0])

        return None, None

    def sample(self, points, definition):
        """
        Ground elevation in metres at each ``[x, y]`` (map CRS), or None outside the DEM or on no-data cells.
        """

        elevations = []
        open_files = {}

        try:

            for x, y in points:

                tile, local = self.covering(float(x), float(y), definition)

                if tile is None:

                    elevations.append(None)
                    continue

                if tile.path not in open_files: open_files[tile.path] = rasterio.open(tile.path)

                value = bilinear(open_files[tile.path], *local)
                elevations.append(None if value is None else value * tile.to_meters)

        finally:

            for dataset in open_files.values():

                dataset.close()

        return elevations

    def profile(self, start, end, definition, count=PROFILE_POINTS):
        """
        Stations (map units from ``start``) and ground elevations (m) along a straight line.
        """

        fractions = np.linspace(0, 1, count)
        points = [(start[0] + (end[0] - start[0]) * fraction, start[1] + (end[1] - start[1]) * fraction) for fraction in fractions]
        length = hypot(end[0] - start[0], end[1] - start[1])

        return [float(fraction * length) for fraction in fractions], self.sample(points, definition)

    def polygon_grid(self, polygon, definition):
        """
        Ground (m, NaN outside or on no-data), the grid's transform and the tile, for the polygon's bounding box.
        """

        centre_x = sum(point[0] for point in polygon) / len(polygon)
        centre_y = sum(point[1] for point in polygon) / len(polygon)
        tile, _ = self.covering(centre_x, centre_y, definition)

        if tile is None: return None

        xs, ys = transform(definition, tile.crs, [point[0] for point in polygon], [point[1] for point in polygon])
        ring = [[x, y] for x, y in zip(xs, ys)]

        with rasterio.open(tile.path) as dataset:

            window = from_bounds(min(xs), min(ys), max(xs), max(ys), transform=dataset.transform).round_offsets(op="floor").round_lengths(op="ceil")
            window = window.intersection(Window(0, 0, dataset.width, dataset.height))
            step = max(1, ceil((window.width * window.height / MAX_STATISTICS_CELLS) ** 0.5))
            shape = (max(1, int(window.height // step)), max(1, int(window.width // step)))
            values = dataset.read(1, window=window, out_shape=shape, masked=True).astype(float)
            cell_transform = dataset.window_transform(window) * dataset.window_transform(window).scale(window.width / shape[1], window.height / shape[0])

        inside = features.rasterize([({"type": "Polygon", "coordinates": [ring + [ring[0]]]}, 1)], out_shape=shape, transform=cell_transform, fill=0, dtype="uint8").astype(bool)
        ground = np.where(inside & ~np.ma.getmaskarray(values), values.data * tile.to_meters, np.nan)

        return ground, inside, cell_transform, tile

    def lowest_point(self, polygon, definition):
        """
        Lowest ground inside a polygon: ``(point in map CRS, elevation m)``, or None without elevation data.
        """

        found = self.polygon_grid(polygon, definition)

        if found is None: return None

        ground, _, cell_transform, tile = found

        if np.isnan(ground).all(): return None

        filled = np.where(np.isnan(ground), np.nanmax(ground), ground)
        size = LOW_POINT_SMOOTHING
        padded = np.pad(filled, size // 2, mode="edge")
        smoothed = sum(padded[row:row + ground.shape[0], column:column + ground.shape[1]] for row in range(size) for column in range(size)) / size ** 2
        smoothed[np.isnan(ground)] = np.inf
        row, column = np.unravel_index(int(np.argmin(smoothed)), smoothed.shape)
        x, y = cell_transform * (column + 0.5, row + 0.5)
        xs, ys = transform(tile.crs, definition, [x], [y])

        return [float(xs[0]), float(ys[0])], float(ground[row, column])

    def polygon_statistics(self, polygon, definition):
        """
        Minimum, maximum and mean ground elevation (m) inside a polygon, from the first tile covering its centre.
        """

        found = self.polygon_grid(polygon, definition)

        if found is None: return None

        ground, inside, _, tile = found
        valid = ~np.isnan(ground)

        if not valid.any(): return None

        cells = ground[valid]

        return {"min": float(cells.min()), "max": float(cells.max()), "mean": float(cells.mean()), "coverage": float(valid.sum() / max(1, inside.sum())), "source": tile.source, "datum": tile.datum}


def bilinear(dataset, x, y):
    """
    Bilinear interpolation of band 1 at ``(x, y)`` in the dataset's CRS; None on no-data.
    """

    column, row = ~dataset.transform * (x, y)
    # Pixel centres sit at half-pixel offsets.
    column -= 0.5
    row -= 0.5
    left = min(max(int(floor(column)), 0), dataset.width - 2) if dataset.width > 1 else 0
    top = min(max(int(floor(row)), 0), dataset.height - 2) if dataset.height > 1 else 0
    width = min(2, dataset.width)
    height = min(2, dataset.height)
    block = dataset.read(1, window=Window(left, top, width, height), masked=True)

    if np.ma.is_masked(block) and np.ma.getmaskarray(block).any(): return nearest_valid(block)

    values = block.data.astype(float)
    fx = min(max(column - left, 0.0), 1.0) if width > 1 else 0.0
    fy = min(max(row - top, 0.0), 1.0) if height > 1 else 0.0
    top_row = values[0, 0] * (1 - fx) + values[0, -1] * fx
    bottom_row = values[-1, 0] * (1 - fx) + values[-1, -1] * fx

    return float(top_row * (1 - fy) + bottom_row * fy)


def nearest_valid(block):

    valid = block.compressed()

    return float(valid.mean()) if valid.size else None


def culvert_elevations(model, inlet, outlet, definition):
    """
    Length, slope, end ground elevations and road crest along a culvert drawn inlet → outlet.

    The DEM is bare earth (and hydro-flattened over water), so the ground at each end
    approximates the channel bottom there, and the highest ground between the ends
    approximates the road surface over the culvert. All elevations are in metres.
    """

    crs = CRS.from_user_input(definition)

    if not crs.is_projected: raise ValueError("Choose a projected map CRS before placing the culvert.")

    to_meters = crs_units_to_meters(crs.linear_units)
    stations, elevations = model.profile(inlet, outlet, definition)
    inlet_ground, outlet_ground = elevations[0], elevations[-1]

    if inlet_ground is None or outlet_ground is None: raise ValueError("The elevation data does not cover both culvert ends. Download the elevation for this site first.")

    length = stations[-1] * to_meters

    if length <= 0: raise ValueError("The culvert inlet and outlet are the same point.")

    margin = int(len(stations) * CREST_SEARCH_MARGIN)
    middle = [(station, elevation) for station, elevation in zip(stations[margin:-margin or None], elevations[margin:-margin or None]) if elevation is not None]
    crest_station, crest = max(middle, key=lambda pair: pair[1]) if middle else (None, max(inlet_ground, outlet_ground))
    warnings = []

    if outlet_ground > inlet_ground: warnings.append("The ground at the outlet is higher than at the inlet. Check that the culvert was drawn from inlet (upstream) to outlet (downstream).")

    if crest <= max(inlet_ground, outlet_ground) + 0.3: warnings.append("No raised road was found between the culvert ends in the LiDAR. Draw the culvert across the road embankment, or enter the road elevation.")

    profile = [{"station": station * to_meters, "elevation": elevation} for station, elevation in zip(stations, elevations)]

    return {
        "length": length,
        "slope": (inlet_ground - outlet_ground) / length,
        "inletGround": inlet_ground,
        "outletGround": outlet_ground,
        "roadCrest": crest,
        "crestStation": crest_station * to_meters if crest_station is not None else None,
        "profile": profile,
        "warnings": warnings,
    }


def point_in_polygon(x, y, polygon):

    inside = False
    count = len(polygon)

    for index in range(count):

        x1, y1 = polygon[index][:2]
        x2, y2 = polygon[(index + 1) % count][:2]
        crosses = (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1

        if crosses: inside = not inside

    return inside


def suggest_culvert(model, polygon, definition, length_meters=SUGGESTED_LENGTH_METERS):
    """
    Suggested culvert for a drainage area: the inlet at its lowest ground, the outlet toward the lowest ground nearby.

    Water leaves a traced drainage area at its lowest point, so that is where a culvert
    is usually needed. The outlet direction is the one whose ground ``length_meters``
    away is lowest, preferring directions that leave the drainage area. It is a starting
    point for the designer, who should check it against the imagery and the road.
    """

    crs = CRS.from_user_input(definition)

    if not crs.is_projected: raise ValueError("Choose a projected map CRS before suggesting a culvert.")

    low = model.lowest_point(polygon, definition)

    if low is None: raise ValueError("No elevation data covers the drainage area. Download elevation for this site first.")

    (x, y), low_ground = low
    reach = length_meters / crs_units_to_meters(crs.linear_units)
    angles = np.linspace(0, 2 * np.pi, SUGGESTION_DIRECTIONS, endpoint=False)
    ends = [[x + reach * float(np.cos(angle)), y + reach * float(np.sin(angle))] for angle in angles]
    grounds = model.sample(ends, definition)
    candidates = [(ground, end) for ground, end in zip(grounds, ends) if ground is not None]

    if not candidates: raise ValueError("The elevation data does not reach beyond the drainage area's lowest point. Download elevation for this site first.")

    leaving = [(ground, end) for ground, end in candidates if not point_in_polygon(end[0], end[1], polygon)]
    outlet_ground, outlet = min(leaving or candidates, key=lambda pair: pair[0])
    notes = ["The inlet is at the lowest ground in the drainage area; the outlet points toward the lowest ground nearby. Check it against the imagery: the culvert should cross the road there."]

    if outlet_ground >= low_ground: notes.append("The ground does not fall beyond the lowest point (it may be a closed depression, or the DEM may not cover the area outside the drainage area).")

    if not leaving: notes.append("No direction leaves the drainage area within the culvert length; the lowest point is well inside it, so check the traced boundary.")

    return {"lowPoint": [x, y], "lowGround": low_ground, "inlet": [x, y], "outlet": outlet, "notes": notes}
