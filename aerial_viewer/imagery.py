"""
Read raster georeferencing and render tiles in the viewer's map CRS.
"""

from dataclasses import dataclass
from io import BytesIO
import json
from math import isfinite

import numpy as np
from PIL import Image
import rasterio
from rasterio.crs import CRS
from rasterio.enums import ColorInterp, Resampling
from rasterio.errors import CRSError
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from rasterio.warp import transform
from rasterio.windows import from_bounds


TILE_SIZE = 256
MIN_LEVEL = -32
MAX_LEVEL = 24


class MissingCRS(ValueError):
    """
    Signal that the viewer needs the user to supply the image's CRS.
    """


@dataclass
class Raster:
    """
    Store the source placement and fixed display settings for a TIFF.
    """

    crs: CRS
    placement: Affine
    width: int
    height: int
    bands: tuple
    ranges: tuple
    palette: np.ndarray | None
    alpha_band: int


def read_crs(value):

    definition = value.strip()

    numeric_epsg_code = definition.isascii() and definition.isdecimal()

    if numeric_epsg_code: definition = f"EPSG:{definition}"

    try:

        crs = CRS.from_user_input(definition)

    except (CRSError, ValueError) as error:

        raise ValueError("Invalid CRS. Enter a known code such as EPSG:26916 or supply a valid PRJ.") from error

    unsupported_crs = not (crs.is_projected or crs.is_geographic)

    if unsupported_crs: raise ValueError("The CRS must describe a projected or geographic map.")

    return crs


def crs_details(crs):

    authority = crs.to_authority()
    label = ":".join(authority) if authority else crs.to_wkt().split('"', 2)[1]
    units = "degrees" if crs.is_geographic else crs.linear_units

    return {"label": label, "units": units, "geographic": crs.is_geographic}


def world_placement(text):

    """
    Convert the center-based world file to a pixel-corner affine transform.
    """

    try:

        values = tuple(float(line) for line in text.strip().splitlines())
        scale_x, skew_y, skew_x, scale_y, center_x, center_y = values

    except ValueError as error:

        raise ValueError("A TFW must contain six numbers, one per line.") from error

    center_placement = Affine(scale_x, skew_x, center_x, skew_y, scale_y, center_y)
    determinant = center_placement.determinant
    valid_world_placement = all(map(isfinite, (*values, determinant))) and determinant != 0

    if not valid_world_placement: raise ValueError("The TFW must describe a finite, invertible image transform.")

    return center_placement * Affine.translation(-0.5, -0.5)


def display_ranges(dataset, bands):

    byte_display_bands = all(dataset.dtypes[band - 1] == "uint8" for band in bands)

    if byte_display_bands: return ((0, 255),) * len(bands)

    sample_shape = (len(bands), min(dataset.height, 256), min(dataset.width, 256))
    samples = dataset.read(bands, out_shape=sample_shape, masked=True)
    ranges = []

    for band, sample in zip(bands, samples):

        if dataset.dtypes[band - 1] == "uint8":

            ranges.append((0, 255))
            continue

        values = sample.compressed()
        values = values[np.isfinite(values)]
        low, high = np.percentile(values, (2, 98)) if values.size else (0, 1)

        if low == high:

            dtype = sample.dtype

            integer_samples = np.issubdtype(dtype, np.integer)

            if integer_samples:

                limits = np.iinfo(dtype)
                low, high = limits.min, limits.max

            else:

                low, high = min(low, 0), max(high, 1)

        ranges.append((low, high))

    return tuple(ranges)


def inspect_raster(path, world=None, projection=None, fallback_crs=""):

    with rasterio.open(path, driver="GTiff", GEOREF_SOURCES="INTERNAL,PAM") as dataset:

        if dataset.driver != "GTiff": raise ValueError("The selected image is not a TIFF.")

        placement = world_placement(world) if world is not None else dataset.transform
        missing_placement = world is None and placement == Affine.identity()

        if missing_placement: raise ValueError("Place a matching world file beside this TIFF. It has no embedded affine placement.")

        valid_placement = all(map(isfinite, placement)) and isfinite(placement.determinant) and placement.determinant != 0

        if not valid_placement: raise ValueError("The image placement must be finite and invertible.")

        crs = read_crs(projection) if projection is not None else dataset.crs

        use_fallback_crs = crs is None and fallback_crs

        if use_fallback_crs: crs = read_crs(fallback_crs)

        if crs is None: raise MissingCRS("Assign this image’s EPSG code in the library, or place a matching PRJ beside the TIFF.")

        unsupported_crs = not (crs.is_projected or crs.is_geographic)

        if unsupported_crs: raise ValueError("The image CRS must be projected or geographic.")

        colors = dataset.colorinterp
        alpha_band = colors.index(ColorInterp.alpha) + 1 if ColorInterp.alpha in colors else 0
        palette = None

        if colors[0] == ColorInterp.palette:

            colors_by_index = dataset.colormap(1)
            palette_size = max(colors_by_index) + 1
            palette = np.zeros((palette_size, 4), dtype=np.uint8)

            for index, color in colors_by_index.items():

                palette[index] = color

            bands = (1,)
            ranges = ()

        else:

            rgb = (ColorInterp.red, ColorInterp.green, ColorInterp.blue)
            color_bands = tuple(band for band in dataset.indexes if band != alpha_band)

            if not color_bands: raise ValueError("The TIFF has no display bands.")

            complex_display_bands = any(np.issubdtype(np.dtype(dataset.dtypes[band - 1]), np.complexfloating) for band in color_bands)

            if complex_display_bands: raise ValueError("The viewer requires real-valued image bands.")

            has_rgb_bands = all(color in colors for color in rgb)

            if has_rgb_bands:

                bands = tuple(colors.index(color) + 1 for color in rgb)

            else:

                bands = color_bands[:3] if len(color_bands) >= 3 else color_bands[:1]

            ranges = display_ranges(dataset, bands)

        return Raster(crs, placement, dataset.width, dataset.height, bands, ranges, palette, alpha_band)


def raster_metadata(raster):

    palette = raster.palette.tolist() if raster.palette is not None else None

    return {

        "placement": list(raster.placement)[:6],
        "bands": raster.bands,
        "ranges": raster.ranges,
        "palette": palette,
        "alpha_band": raster.alpha_band,
    }


def restore_raster(record):

    metadata = json.loads(record["metadata"])
    placement = Affine(*metadata["placement"])
    palette_data = metadata["palette"]
    palette = np.asarray(palette_data, dtype=np.uint8) if palette_data is not None else None
    crs = CRS.from_wkt(record["crs_wkt"])
    bands = tuple(metadata["bands"])
    ranges = tuple(metadata["ranges"])

    return Raster(crs, placement, record["width"], record["height"], bands, ranges, palette, metadata["alpha_band"])


def map_bounds(raster, map_crs):

    width, height = raster.width, raster.height
    edge_steps = np.linspace(0, 1, 33)
    edges = [(step * width, 0) for step in edge_steps]
    edges += [(step * width, height) for step in edge_steps]
    edges += [(0, step * height) for step in edge_steps]
    edges += [(width, step * height) for step in edge_steps]
    xs, ys = zip(*(raster.placement * point for point in edges))

    if raster.crs != map_crs: xs, ys = transform(raster.crs, map_crs, xs, ys)

    valid_points = [(x, y) for x, y in zip(xs, ys) if isfinite(x) and isfinite(y)]

    if not valid_points: raise ValueError("The image cannot be placed in this map CRS.")

    xs, ys = zip(*valid_points)
    west, south, east, north = min(xs), min(ys), max(xs), max(ys)

    empty_projected_extent = west >= east or south >= north

    if empty_projected_extent: raise ValueError("The projected image has no visible extent.")

    return west, south, east, north


def tile_png(path, raster, map_crs, placement):

    resampling = Resampling.nearest if raster.palette is not None else Resampling.bilinear

    with rasterio.open(path, driver="GTiff", GEOREF_SOURCES="INTERNAL,PAM") as dataset:

        aligned_byte_image = raster.crs == map_crs and raster.placement.b == 0 and raster.placement.d == 0
        aligned_byte_image = aligned_byte_image and raster.placement.a > 0 and raster.placement.e < 0 and all(dtype == "uint8" for dtype in dataset.dtypes)

        if aligned_byte_image:

            west, north = placement * (0, 0)
            east, south = placement * (TILE_SIZE, TILE_SIZE)
            window = from_bounds(west, south, east, north, raster.placement)
            shape = (len(raster.bands), TILE_SIZE, TILE_SIZE)
            values = dataset.read(raster.bands, window=window, out_shape=shape, boundless=True, resampling=resampling)
            masks = dataset.read_masks(raster.bands, window=window, out_shape=shape, boundless=True, resampling=resampling)
            opacity = np.maximum.reduce(masks)

            if opacity.dtype == np.bool_: opacity = opacity.astype(np.uint8) * 255

        else:

            options = {
                "src_crs": raster.crs,
                "src_transform": raster.placement,
                "crs": map_crs,
                "transform": placement,
                "width": TILE_SIZE,
                "height": TILE_SIZE,
                "resampling": resampling,
                "add_alpha": not raster.alpha_band,
            }

            with WarpedVRT(dataset, **options) as warped:

                values = warped.read(raster.bands)
                alpha_band = raster.alpha_band or warped.count
                opacity = warped.read(alpha_band)

    # GDAL's warp alpha defaults to the sample type's positive maximum
    # for UInt16 and Int16, and 255 for byte and floating-point images.
    alpha_max = {"uint16": 65535, "int16": 32767}.get(opacity.dtype.name, 255)
    alpha = np.nan_to_num(opacity.astype(np.float32)) / alpha_max
    alpha = np.clip(alpha, 0, 1)

    if raster.palette is not None:

        rgba = np.zeros((TILE_SIZE, TILE_SIZE, 4), dtype=np.uint8)
        valid_palette_indices = (values[0] >= 0) & (values[0] < len(raster.palette))
        rgba[valid_palette_indices] = raster.palette[values[0][valid_palette_indices]]
        rgba[:, :, 3] = np.rint(rgba[:, :, 3] * alpha)

    else:

        alpha[~np.isfinite(values).all(axis=0)] = 0
        channels = []

        for band, (low, high) in zip(values, raster.ranges):

            scaled = (band.astype(np.float64) - low) * (255 / (high - low))
            channel = np.nan_to_num(np.clip(scaled, 0, 255)).astype(np.uint8)
            channels.append(channel)

        grayscale_image = len(channels) == 1

        if grayscale_image: channels *= 3

        alpha_channel = np.rint(alpha * 255).astype(np.uint8)
        rgba = np.dstack((*channels, alpha_channel))

    with BytesIO() as output:

        with Image.fromarray(rgba) as image:

            image.save(output, format="PNG", compress_level=1)

        return output.getvalue()
