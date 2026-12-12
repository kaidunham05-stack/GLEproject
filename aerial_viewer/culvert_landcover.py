"""
Read the catalog's imagery bands onto a land cover grid, for land cover recognition.

Unlike map tiles (which are display RGB), recognition needs the raw red, green, blue
and near-infrared values. Each overlapping image is read at roughly the grid's
resolution and warped into the grid in the map CRS; later images fill gaps only.
"""

from math import floor

import numpy as np
import rasterio
from rasterio.enums import ColorInterp, Resampling
from rasterio.errors import RasterioError
from rasterio.transform import Affine
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window, from_bounds

from .imagery import map_bounds, read_crs, restore_raster


BAND_NAMES = ("red", "green", "blue", "nir")


def band_indexes(dataset):
    """
    1-based indexes of the red, green, blue and (when present) near-infrared bands.

    4-band orthoimagery such as Dane County's is RGBN with the fourth band untagged.
    """

    colors = list(dataset.colorinterp)
    find = lambda color, default: colors.index(color) + 1 if color in colors else default
    red, green, blue = find(ColorInterp.red, 1), find(ColorInterp.green, 2), find(ColorInterp.blue, 3)
    others = [index for index in dataset.indexes if index not in (red, green, blue) and colors[index - 1] != ColorInterp.alpha]
    nir = others[0] if dataset.count >= 4 and others else None

    if dataset.count < 3: return None

    return {"red": red, "green": green, "blue": blue, "nir": nir}


def to_byte_scale(values, dtype):

    if np.dtype(dtype) == np.uint8: return values

    if np.issubdtype(np.dtype(dtype), np.integer): return values * (255.0 / np.iinfo(dtype).max)

    return values


def read_bands(catalog, definition, grid):
    """
    Return ``(bands, sources)``: float32 arrays on the grid (NaN where no image) and image names.
    """

    map_crs = read_crs(definition)
    height, width = grid.codes.shape
    west, north = grid.transform.c, grid.transform.f
    east, south = west + width * grid.cell, north - height * grid.cell
    bands = {name: np.full((height, width), np.nan, dtype=np.float32) for name in BAND_NAMES}
    has_nir = True
    sources = []

    for record in catalog.records():

        if record["status"] != "ready": continue

        raster = restore_raster(record)

        try:

            image_west, image_south, image_east, image_north = map_bounds(raster, map_crs)

        except (ValueError, RasterioError):

            continue

        overlaps = image_west < east and image_east > west and image_south < north and image_north > south

        if not overlaps: continue

        try:

            read = read_image(catalog.path_for(record["relative_path"]), raster, map_crs, grid, (west, south, east, north))

        except (OSError, RasterioError, ValueError):

            continue

        if read is None: continue

        image_bands, image_has_nir = read
        has_nir = has_nir and image_has_nir
        sources.append(record["relative_path"])

        for name in BAND_NAMES:

            if image_bands.get(name) is None: continue

            empty = np.isnan(bands[name])
            bands[name][empty] = image_bands[name][empty]

    if not sources: raise ValueError("No catalog image covers the drainage area. Load the aerial imagery for this site first.")

    if not has_nir: bands["nir"] = None

    return bands, sources


def read_image(path, raster, map_crs, grid, extent):
    """
    One image's bands warped onto the grid, read at about twice the grid resolution.
    """

    with rasterio.open(path, driver="GTiff", GEOREF_SOURCES="INTERNAL,PAM") as dataset:

        indexes = band_indexes(dataset)

        if indexes is None: return None

        source_bounds = transform_bounds(map_crs, raster.crs, *extent, densify_pts=21)
        window = from_bounds(*source_bounds, transform=raster.placement)
        full = Window(0, 0, raster.width, raster.height)

        try:

            window = window.round_offsets().round_lengths().intersection(full)

        except Exception:

            return None

        if window.width < 1 or window.height < 1: return None

        source_cell = (source_bounds[2] - source_bounds[0]) / grid.codes.shape[1]
        pixel = abs(raster.placement.a) or 1
        decimation = max(1, floor(source_cell / pixel / 2))
        out_width = max(1, int(window.width // decimation))
        out_height = max(1, int(window.height // decimation))
        wanted = [indexes[name] for name in BAND_NAMES if indexes[name] is not None]
        data = dataset.read(wanted, window=window, out_shape=(len(wanted), out_height, out_width), resampling=Resampling.average).astype(np.float32)
        data = to_byte_scale(data, dataset.dtypes[0])

    window_transform = raster.placement * Affine.translation(window.col_off, window.row_off) * Affine.scale(window.width / out_width, window.height / out_height)
    warped = {}

    for name, values in zip([name for name in BAND_NAMES if indexes[name] is not None], data):

        destination = np.full(grid.codes.shape, np.nan, dtype=np.float32)
        reproject(values, destination, src_transform=window_transform, src_crs=raster.crs, dst_transform=grid.transform, dst_crs=map_crs, resampling=Resampling.average, src_nodata=None, dst_nodata=np.nan)
        warped[name] = destination

    return warped, indexes["nir"] is not None
