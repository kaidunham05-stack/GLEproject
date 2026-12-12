"""
Recognize land cover in 4-band aerial imagery and keep it as an editable class raster.

The drainage area is covered by a grid in the map CRS. Each cell holds a land cover
code (0 = outside the drainage area). Recognition fills the grid from the imagery;
the user then repaints polygons, reassigns patches or renames a whole land cover.
Polygons for the map and report are traced from the grid, so land cover never
overlaps and always stays inside the drainage area.

Recognition only suggests land cover. C and CN come from the cited reference tables
(``reference/hydrology/``); the class-to-land-cover defaults are the team's choices in
``land_cover_recognition.csv``. Nothing here depends on Flask or the browser.
"""

from base64 import b64decode, b64encode
from dataclasses import dataclass, field
from math import ceil, floor, sqrt
import zlib

import numpy as np
from rasterio import features
from rasterio.transform import Affine


RECOGNIZED_CLASSES = ("impervious", "grass", "trees", "bare", "water")
UNASSIGNED = ""
MAX_GRID_CELLS = 1_500_000
MAX_POLYGONS = 4000
MIN_CELL_METERS = 0.5
MIN_PATCH_SQUARE_METERS = 40.0
MIN_WATER_SQUARE_METERS = 4046.86
# Spectral thresholds tuned on the 2024 Dane County RGBN orthoimagery (8-bit, leaf-off March).
GRASS_NDVI = 0.12
TREE_NDVI = 0.0
TREE_TEXTURE = 14.0
TREE_BROWNNESS = 0.02
BARE_NDVI = 0.03
BARE_BROWNNESS = 0.12
WATER_MAX_NIR = 12.0
WATER_GREEN_RATIO = 1.8
WATER_GREEN_OFFSET = 4.0
RGB_GRASS_INDEX = 0.05
LAND_COVER_COLORS = (
    ("Roofs", "#b5523b"),
    ("Pavement, concrete", "#a9a9a9"),
    ("Pavement, brick", "#9c5a3c"),
    ("Pavement", "#6e6e6e"),
    ("Drives and walks", "#c8c8c8"),
    ("Lawns, sandy", "#b9e08a"),
    ("Lawns", "#7fc95a"),
    ("Parks", "#5fb36a"),
    ("Playgrounds", "#d8c35a"),
    ("Rural, wooded", "#2e7d32"),
    ("Rural, pasture", "#c6d96b"),
    ("Rural, cultivated", "#b07a3c"),
    ("Business", "#8e6cc2"),
    ("Industrial", "#6f5a8f"),
    ("Residential", "#e39b5c"),
    ("Railroad", "#7b6450"),
    ("Unimproved", "#d2b48c"),
)
FALLBACK_COLORS = ("#4c8fbf", "#c27c9e", "#8fb3a3", "#c9a227", "#7a7ad6")
UNASSIGNED_COLOR = "#3b6fb6"


def land_cover_color(name):
    """
    Fixed display color for a land cover name (Outputs.md §5: one color per type).
    """

    if not name: return UNASSIGNED_COLOR

    for prefix, color in LAND_COVER_COLORS:

        if name.startswith(prefix): return color

    return FALLBACK_COLORS[sum(map(ord, name)) % len(FALLBACK_COLORS)]


@dataclass
class LandCoverGrid:
    """
    Land cover codes on a north-up grid in the map CRS. ``names[code - 1]`` is the land cover.
    """

    transform: Affine
    codes: np.ndarray
    names: list = field(default_factory=list)

    @property
    def cell(self):

        return self.transform.a

    @property
    def inside(self):

        return self.codes > 0

    def code_for(self, name):
        """
        Code of a land cover name, adding the name when it is new.
        """

        name = str(name or "").strip()

        if name in self.names: return self.names.index(name) + 1

        if len(self.names) >= 254: raise ValueError("Too many land cover types in one drainage area.")

        self.names.append(name)

        return len(self.names)

    def compact(self):
        """
        Drop unused names and merge duplicate names so codes stay small and stable.
        """

        remap = np.zeros(len(self.names) + 1, dtype=np.uint8)
        names = []
        used = set(np.unique(self.codes[self.inside]).tolist())

        for code, name in enumerate(self.names, start=1):

            if code not in used: continue

            if name not in names: names.append(name)

            remap[code] = names.index(name) + 1

        self.codes = remap[self.codes]
        self.names = names

    def encode(self):

        packed = b64encode(zlib.compress(np.ascontiguousarray(self.codes, dtype=np.uint8).tobytes(), 6)).decode("ascii")
        origin = [self.transform.c, self.transform.f]

        return {"origin": origin, "cell": self.cell, "shape": list(self.codes.shape), "names": list(self.names), "codes": packed}

    @classmethod
    def decode(cls, state):

        if not isinstance(state, dict): raise ValueError("Recognize the land cover first.")

        try:

            height, width = (int(value) for value in state["shape"])
            cell = float(state["cell"])
            west, north = (float(value) for value in state["origin"])
            raw = zlib.decompress(b64decode(state["codes"], validate=True))
            names = [str(name) for name in state.get("names") or []]

        except (KeyError, TypeError, ValueError, zlib.error) as error:

            raise ValueError("The land cover data could not be read. Recognize the land cover again.") from error

        size_mismatch = len(raw) != height * width or height * width > MAX_GRID_CELLS * 2 or cell <= 0

        if size_mismatch: raise ValueError("The land cover data is damaged. Recognize the land cover again.")

        codes = np.frombuffer(raw, dtype=np.uint8).reshape(height, width).copy()

        if codes.max(initial=0) > len(names): raise ValueError("The land cover data lists fewer names than codes. Recognize the land cover again.")

        return cls(Affine(cell, 0, west, 0, -cell, north), codes, names)


def ring_geometry(ring):

    points = [[float(point[0]), float(point[1])] for point in ring]

    if len(points) < 3: raise ValueError("A polygon needs at least three vertices.")

    return {"type": "Polygon", "coordinates": [points + [points[0]]]}


def drainage_grid(polygon, meters_per_unit):
    """
    Empty grid covering ``polygon`` (map CRS), with cells inside the polygon set to code 1.

    The cell size keeps the grid under ``MAX_GRID_CELLS`` and is never finer than
    ``MIN_CELL_METERS``, which is plenty for traced land cover.
    """

    geometry = ring_geometry(polygon)
    xs = [point[0] for point in geometry["coordinates"][0]]
    ys = [point[1] for point in geometry["coordinates"][0]]
    bounding_area_m2 = (max(xs) - min(xs)) * (max(ys) - min(ys)) * meters_per_unit ** 2
    cell_meters = max(MIN_CELL_METERS, sqrt(bounding_area_m2 / MAX_GRID_CELLS))
    cell = cell_meters / meters_per_unit
    # Snap the grid to whole cells so the same polygon always gives the same grid.
    west = floor(min(xs) / cell) * cell
    north = ceil(max(ys) / cell) * cell
    width = max(1, ceil((max(xs) - west) / cell))
    height = max(1, ceil((north - min(ys)) / cell))
    transform = Affine(cell, 0, west, 0, -cell, north)
    inside = features.rasterize([(geometry, 1)], out_shape=(height, width), transform=transform, fill=0, dtype="uint8")

    if not inside.any(): raise ValueError("The drainage area is smaller than one land cover cell. Trace a larger area.")

    return LandCoverGrid(transform, inside, [UNASSIGNED])


def box_mean(values, size):
    """
    Mean over a ``size`` × ``size`` window with edge padding (summed-area table).
    """

    if size <= 1: return values

    pad = size // 2
    padded = np.pad(values, pad, mode="edge")
    summed = np.pad(padded.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    total = summed[size:, size:] - summed[:-size, size:] - summed[size:, :-size] + summed[:-size, :-size]

    return total / (size * size)


def sieve(values, size, mask=None):
    """
    Merge patches smaller than ``size`` cells into their neighbours.

    rasterio refuses a size as large as the whole image, where nothing can be merged anyway.
    """

    if size < 2 or size >= values.size: return values

    return features.sieve(values, size, mask=mask, connectivity=8)


def window_cells(meters, cell_meters):
    """
    Odd window size in cells covering about ``meters`` on the ground.
    """

    cells = max(1, round(meters / cell_meters))

    return cells if cells % 2 else cells + 1


def recognize(bands, inside, cell_meters):
    """
    Classify each cell into ``RECOGNIZED_CLASSES`` (codes 1–5, 0 outside).

    ``bands`` maps red/green/blue (and optionally nir) to float arrays on 0–255 with
    NaN where no image covers the cell. Returns ``(classes, warnings)``.
    """

    red = bands["red"]
    green = bands["green"]
    blue = bands["blue"]
    nir = bands.get("nir")
    warnings = []
    missing = inside & np.isnan(red)
    missing_share = missing.sum() / max(1, inside.sum())

    if missing_share > 0.001: warnings.append(f"{missing_share * 100:.1f}% of the drainage area has no imagery; it was left unassigned.")

    red, green, blue = (np.nan_to_num(band, nan=0.0) for band in (red, green, blue))
    brightness = (red + green + blue) / 3
    brownness = box_mean((red - blue) / (brightness + 1), window_cells(3.0, cell_meters))
    classes = np.full(red.shape, 1, dtype=np.uint8)

    if nir is None:

        # Without near-infrared only grass can be separated, using the visible green excess.
        warnings.append("The imagery has no near-infrared band, so only grass and impervious cover were recognized. Check trees, bare ground and water by eye.")
        greenness = box_mean((green - red) / (green + red + 1), window_cells(1.8, cell_meters))
        classes[greenness > RGB_GRASS_INDEX] = 2

    else:

        nir = np.nan_to_num(nir, nan=0.0)
        vegetation = box_mean((nir - red) / (nir + red + 1e-6), window_cells(1.8, cell_meters))
        texture_window = window_cells(4.3, cell_meters)
        texture = np.sqrt(np.maximum(box_mean(nir * nir, texture_window) - box_mean(nir, texture_window) ** 2, 0))
        canopy_texture = box_mean(texture, window_cells(6.7, cell_meters))
        grass = vegetation > GRASS_NDVI
        trees = ~grass & (vegetation > TREE_NDVI) & (canopy_texture > TREE_TEXTURE) & (brownness > TREE_BROWNNESS)
        bare = ~grass & ~trees & (vegetation > BARE_NDVI) & (brownness > BARE_BROWNNESS)
        water = (nir < WATER_MAX_NIR) & (green > nir * WATER_GREEN_RATIO + WATER_GREEN_OFFSET) & inside
        # Building shadows are dark too, so water must form a large patch.
        water_cells = max(2, int(MIN_WATER_SQUARE_METERS / cell_meters ** 2))
        water = sieve(water.astype(np.uint8), water_cells).astype(bool) if water_cells < water.size else np.zeros_like(water)
        classes[bare] = 4
        classes[trees] = 3
        classes[grass] = 2
        classes[water] = 5

    classes[~inside] = 0
    patch_cells = max(2, int(MIN_PATCH_SQUARE_METERS / cell_meters ** 2))
    classes = sieve(classes, patch_cells, mask=inside)
    classes[~inside | missing] = 0

    return classes, warnings


def apply_recognition(grid, classes, defaults):
    """
    Fill the grid with the default land cover for each recognized class.
    """

    codes = np.zeros_like(grid.codes)
    unassigned = grid.code_for(UNASSIGNED)
    codes[grid.inside] = unassigned

    for index, recognized in enumerate(RECOGNIZED_CLASSES, start=1):

        cells = classes == index

        if not cells.any(): continue

        codes[cells] = grid.code_for(defaults.get(recognized, UNASSIGNED))

    grid.codes = codes
    grid.compact()

    return grid


def paint(grid, ring, name):
    """
    Assign ``name`` to every cell inside ``ring``, clipped to the drainage area.

    Returns the number of cells changed, so the caller can say when the polygon was trimmed.
    """

    geometry = ring_geometry(ring)
    painted = features.rasterize([(geometry, 1)], out_shape=grid.codes.shape, transform=grid.transform, fill=0, dtype="uint8").astype(bool)
    target = painted & grid.inside

    if not target.any(): raise ValueError("The polygon is outside the drainage area.")

    code = grid.code_for(name)
    changed = int((grid.codes[target] != code).sum())
    grid.codes[target] = code
    grid.compact()
    # The grid only covers the drainage area's bounding box, so compare areas rather than cells.
    drawn_area = ring_area(geometry["coordinates"][0])
    kept_area = target.sum() * grid.cell ** 2
    trimmed = drawn_area - kept_area > max(0.02 * drawn_area, 2 * grid.cell ** 2)

    return {"cells": int(target.sum()), "trimmed": bool(trimmed), "changed": changed}


def ring_area(points):

    doubled = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(points, points[1:]))

    return abs(doubled) / 2


def point_in_ring(x, y, ring):

    inside = False
    count = len(ring)

    for index in range(count):

        x1, y1 = ring[index]
        x2, y2 = ring[(index + 1) % count]
        crosses = (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1

        if crosses: inside = not inside

    return inside


def pick(grid, point, name):
    """
    Assign ``name`` to the connected patch of land cover under ``point``.
    """

    x, y = float(point[0]), float(point[1])
    column, row = (int(floor(value)) for value in ~grid.transform * (x, y))
    outside = not (0 <= row < grid.codes.shape[0] and 0 <= column < grid.codes.shape[1]) or grid.codes[row, column] == 0

    if outside: raise ValueError("Click inside the drainage area.")

    current = grid.codes[row, column]
    same = (grid.codes == current).astype(np.uint8)

    for geometry, _ in features.shapes(same, mask=same.astype(bool), connectivity=8, transform=grid.transform):

        exterior, *holes = geometry["coordinates"]
        contains = point_in_ring(x, y, exterior) and not any(point_in_ring(x, y, hole) for hole in holes)

        if not contains: continue

        patch = features.rasterize([(geometry, 1)], out_shape=grid.codes.shape, transform=grid.transform, fill=0, dtype="uint8").astype(bool) & (grid.codes == current)
        previous = grid.names[current - 1]
        grid.codes[patch] = grid.code_for(name)
        grid.compact()

        return {"cells": int(patch.sum()), "previous": previous}

    raise ValueError("No land cover patch was found under that point.")


def replace(grid, previous, name):
    """
    Rename one land cover everywhere in the drainage area.
    """

    previous = str(previous or "")

    if previous not in grid.names: raise ValueError(f"'{previous or 'Unassigned'}' is not in this drainage area.")

    grid.names[grid.names.index(previous)] = str(name or "").strip()
    grid.compact()


def simplify_ring(points, tolerance):
    """
    Douglas–Peucker simplification of a closed ring; keeps at least a triangle.
    """

    if len(points) <= 4: return points

    array = np.asarray(points, dtype=float)
    keep = np.zeros(len(array), dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, len(array) - 1)]

    while stack:

        start, end = stack.pop()

        if end <= start + 1: continue

        segment = array[end] - array[start]
        length = np.hypot(*segment)
        offsets = array[start + 1:end] - array[start]

        if length == 0:

            distances = np.hypot(offsets[:, 0], offsets[:, 1])

        else:

            distances = np.abs(segment[0] * offsets[:, 1] - segment[1] * offsets[:, 0]) / length

        farthest = int(np.argmax(distances))

        if distances[farthest] > tolerance:

            split = start + 1 + farthest
            keep[split] = True
            stack.extend([(start, split), (split, end)])

    simplified = array[keep].tolist()

    return simplified if len(simplified) >= 4 else points


def polygons(grid):
    """
    Land cover polygons traced from the grid, simplified for display, with a color each.
    """

    traced = []
    tolerance = grid.cell * 0.6

    for geometry, value in features.shapes(grid.codes, mask=grid.inside, connectivity=8, transform=grid.transform):

        code = int(value)
        rings = []

        for ring in geometry["coordinates"]:

            simplified = simplify_ring([list(point) for point in ring], tolerance)
            rings.append([[round(x, 3), round(y, 3)] for x, y in simplified[:-1]])

        name = grid.names[code - 1]
        traced.append({"id": len(traced) + 1, "landCover": name, "color": land_cover_color(name), "rings": rings})

    if len(traced) > MAX_POLYGONS: raise ValueError(f"The land cover has {len(traced):,} separate patches, too many to show. Trace a smaller drainage area.")

    return traced


def composite_curve_number(entries):
    """
    Area-weighted composite CN = Σ(CNᵢ × Aᵢ) / Σ Aᵢ (Miscellaneous.md §4.1).

    ``entries`` are ``(cn, share)`` pairs; the shares need not add to 1.
    """

    total = sum(share for _, share in entries)

    if total <= 0: raise ValueError("The land cover has no area.")

    return sum(curve_number * share for curve_number, share in entries) / total


def summarize(grid, reference, hsg, meters_per_unit):
    """
    Area, percent, C and CN for each land cover, with the composite C and CN.

    A land cover without a C or CN in the reference tables (or still unassigned)
    is listed in ``missing`` and leaves the composite empty: values are never estimated.
    """

    cell_area_m2 = (grid.cell * meters_per_unit) ** 2
    counts = np.bincount(grid.codes.ravel(), minlength=len(grid.names) + 1)
    total_cells = int(counts[1:].sum())
    rows = []
    missing = []

    for code, name in enumerate(grid.names, start=1):

        cells = int(counts[code])

        if not cells: continue

        coefficient = reference.coefficient(name) if name else None
        curve = reference.curve_number(name, hsg) if name else None
        c_value = coefficient["c"] if coefficient else None
        cn_value = curve["cn"] if curve else None
        rows.append({
            "landCover": name,
            "color": land_cover_color(name),
            "areaSI": cells * cell_area_m2,
            "percent": cells / total_cells * 100,
            "c": c_value,
            "cn": cn_value,
            "cSource": coefficient["source"] if coefficient else None,
            "cnSource": curve["source"] if curve else None,
        })

        if not name: missing.append("Unassigned area (for example water): choose a land cover for it.")

        elif c_value is None: missing.append(f"No runoff coefficient C for '{name}' in reference/hydrology/runoff_coefficients.csv.")

        elif cn_value is None: missing.append(f"No curve number for '{name}' (soil group {hsg}) in reference/hydrology/curve_numbers.csv.")

    rows.sort(key=lambda row: -row["areaSI"])
    complete_c = all(row["c"] is not None for row in rows)
    complete_cn = all(row["cn"] is not None for row in rows)
    composite_c = sum(row["c"] * row["percent"] for row in rows) / 100 if rows and complete_c else None
    composite_cn = composite_curve_number([(row["cn"], row["percent"]) for row in rows]) if rows and complete_cn else None

    return {"rows": rows, "compositeC": composite_c, "compositeCN": composite_cn, "hsg": hsg, "areaSI": total_cells * cell_area_m2, "missing": missing}
