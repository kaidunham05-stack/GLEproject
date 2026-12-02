"""
Render catalog imagery for an arbitrary map extent, for the culvert report's site map.

The report needs the imagery under the measured watershed regardless of what the
browser happens to show, so the same tile renderer as the map draws a mosaic of
256-pixel tiles covering the requested extent in the map CRS.
"""

from io import BytesIO
from math import ceil

from PIL import Image
from rasterio.errors import RasterioError
from rasterio.transform import Affine

from .imagery import TILE_SIZE, map_bounds, read_crs, restore_raster, tile_png


TARGET_LONG_SIDE_PIXELS = 1800
MAX_TILES = 144


def render_extent(catalog, definition, extent, target_pixels=TARGET_LONG_SIDE_PIXELS):
    """
    Return ``(png_bytes, [west, south, east, north])`` for ``extent`` in the CRS
    ``definition``, or ``None`` when no ready image overlaps it.
    """

    map_crs = read_crs(definition)
    west, south, east, north = extent
    long_side = max(east - west, north - south)
    resolution = long_side / target_pixels
    columns = ceil((east - west) / resolution / TILE_SIZE)
    rows = ceil((north - south) / resolution / TILE_SIZE)

    if columns * rows > MAX_TILES: return None

    width = columns * TILE_SIZE
    height = rows * TILE_SIZE
    canvas = Image.new("RGBA", (width, height), (255, 255, 255, 255))
    drawn = False

    for record in catalog.records():

        if record["status"] != "ready": continue

        raster = restore_raster(record)

        try:

            image_west, image_south, image_east, image_north = map_bounds(raster, map_crs)

        except (ValueError, RasterioError):

            continue

        overlaps = image_west < west + columns * TILE_SIZE * resolution and image_east > west and image_south < north and image_north > north - rows * TILE_SIZE * resolution

        if not overlaps: continue

        source = catalog.path_for(record["relative_path"])

        for row in range(rows):

            for column in range(columns):

                tile_west = west + column * TILE_SIZE * resolution
                tile_north = north - row * TILE_SIZE * resolution
                tile_overlaps = image_west < tile_west + TILE_SIZE * resolution and image_east > tile_west and image_south < tile_north and image_north > tile_north - TILE_SIZE * resolution

                if not tile_overlaps: continue

                placement = Affine(resolution, 0, tile_west, 0, -resolution, tile_north)

                try:

                    tile = tile_png(source, raster, map_crs, placement)

                except (OSError, RasterioError):

                    continue

                with Image.open(BytesIO(tile)) as picture:

                    canvas.alpha_composite(picture.convert("RGBA"), (column * TILE_SIZE, row * TILE_SIZE))

                drawn = True

    if not drawn: return None

    covered_east = west + width * resolution
    covered_south = north - height * resolution
    buffer = BytesIO()
    canvas.convert("RGB").save(buffer, format="PNG")

    return buffer.getvalue(), [west, covered_south, covered_east, north]

