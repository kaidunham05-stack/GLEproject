"""
Download LiDAR ground elevation for a site from the Wisconsin DNR elevation image service.

DCiMap (Dane County's map viewer) shows the county LiDAR only as contour lines; the
county's 2017 LiDAR DEM itself is served statewide by WI DNR as
``DW_Elevation/EN_DEM_from_LiDAR_Feet`` (1 m DEM for Dane County, feet, NAVD88). Its
``exportImage`` operation returns a GeoTIFF for any box. The box is requested in the
Dane County CRS (EPSG:7599, US survey feet) and saved to ``data/elevation/`` with a
sidecar describing the source, so ``elevation.py`` reads it like any DEM tile.
"""

from datetime import date
import json
from math import ceil
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
import rasterio
from rasterio.errors import RasterioError
from rasterio.transform import from_bounds
from rasterio.warp import transform_bounds

from .elevation import ELEVATION_FOLDER
from .noaa import certificate_context


SERVICE_URL = "https://dnrmaps.wi.gov/arcgis_image/rest/services/DW_Elevation/EN_DEM_from_LiDAR_Feet/ImageServer/exportImage"
SERVICE_NAME = "WI DNR LiDAR-derived DEM (DW_Elevation/EN_DEM_from_LiDAR_Feet); Dane County 2017 LiDAR, 1 m"
REQUEST_CRS = "EPSG:7599"
REQUEST_EPSG = 7599
VERTICAL_UNITS = "US survey foot"
VERTICAL_DATUM = "NAVD88"
NO_DATA = -9999.0
# Dane County's DEM in the service is 1 m (3.28 ft); finer requests only interpolate.
CELL_FEET = 3.28
MAX_PIXELS = 4000
TIMEOUT_SECONDS = 60
MAX_RESPONSE_BYTES = 80_000_000


class ElevationUnavailable(Exception):
    """
    The DNR elevation service could not be reached.
    """


def download(parameters):

    request = Request(f"{SERVICE_URL}?{urlencode(parameters)}", headers={"User-Agent": "culvert-sizing-tool"})

    try:

        with urlopen(request, timeout=TIMEOUT_SECONDS, context=certificate_context()) as response:

            return response.read(MAX_RESPONSE_BYTES)

    except (URLError, OSError) as error:

        raise ElevationUnavailable("The Wisconsin DNR elevation service could not be reached. Check the internet connection and try again, or put DEM GeoTIFFs in data/elevation/.") from error


def request_box(extent, definition):
    """
    The site box in EPSG:7599 and an image size of about one DEM cell per pixel.
    """

    west, south, east, north = transform_bounds(definition, REQUEST_CRS, *extent, densify_pts=21)
    cell = max(CELL_FEET, (east - west) / MAX_PIXELS, (north - south) / MAX_PIXELS)
    width = max(2, ceil((east - west) / cell))
    height = max(2, ceil((north - south) / cell))

    return (west, south, west + width * cell, south + height * cell), width, height


def fetch_elevation(folder, extent, definition, fetch=download):
    """
    Save the DEM covering ``extent`` (map CRS) to ``folder/data/elevation`` and return the file name.

    The GeoTIFF is rewritten with an explicit EPSG:7599 CRS and the requested placement,
    so it does not depend on how the service encodes its projection.
    """

    box, width, height = request_box(extent, definition)
    west, south, east, north = box
    parameters = {
        "bbox": f"{west:.3f},{south:.3f},{east:.3f},{north:.3f}",
        "bboxSR": REQUEST_EPSG,
        "imageSR": REQUEST_EPSG,
        "size": f"{width},{height}",
        "format": "tiff",
        "pixelType": "F32",
        "noData": NO_DATA,
        "noDataInterpretation": "esriNoDataMatchAny",
        "interpolation": "RSP_BilinearInterpolation",
        "compression": "LZ77",
        "f": "image",
    }
    payload = fetch(parameters)

    try:

        with rasterio.MemoryFile(payload) as memory, memory.open() as dataset:

            values = dataset.read(1).astype(np.float32)

    except (RasterioError, ValueError) as error:

        raise ValueError("The DNR elevation service did not return a GeoTIFF. Try again in a minute.") from error

    if values.shape != (height, width): raise ValueError("The DNR elevation service returned an image of an unexpected size.")

    valid = values > NO_DATA + 1

    if not valid.any(): raise ValueError("The DNR elevation service has no LiDAR elevation for this site.")

    values[~valid] = NO_DATA
    directory = Path(folder) / ELEVATION_FOLDER
    directory.mkdir(parents=True, exist_ok=True)
    name = f"dnr_lidar_{int(west)}_{int(south)}_{int(east)}_{int(north)}.tif"
    profile = {"driver": "GTiff", "width": width, "height": height, "count": 1, "dtype": "float32", "crs": REQUEST_CRS, "transform": from_bounds(west, south, east, north, width, height), "nodata": NO_DATA, "compress": "deflate", "predictor": 3, "tiled": width >= 256 and height >= 256}
    temporary = directory / f"{name}.tmp"

    with rasterio.open(temporary, "w", **profile) as output:

        output.write(values, 1)

    temporary.replace(directory / name)
    sidecar = {"source": SERVICE_NAME, "verticalUnits": VERTICAL_UNITS, "verticalDatum": VERTICAL_DATUM, "downloaded": date.today().isoformat(), "bbox": list(box), "crs": REQUEST_CRS, "coverage": float(valid.mean())}
    (directory / name).with_suffix(".json").write_text(json.dumps(sidecar, indent=2), encoding="utf-8")

    return name
