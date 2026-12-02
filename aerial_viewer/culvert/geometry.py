"""
Planar watershed geometry in a projected map CRS, with WGS84 conversion for reports.
"""

from math import hypot, isfinite

from rasterio.crs import CRS
from rasterio.warp import transform

from .units import crs_units_to_meters


def validate_polygon(points):

    valid_list = isinstance(points, list) and len(points) >= 3

    if not valid_list: raise ValueError("The watershed boundary needs at least three vertices.")

    cleaned = []

    for point in points:

        valid_point = isinstance(point, (list, tuple)) and len(point) >= 2 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) for value in point[:2])

        if not valid_point: raise ValueError("Watershed vertices must be numeric X, Y pairs.")

        cleaned.append((float(point[0]), float(point[1])))

    if cleaned[0] == cleaned[-1]: cleaned = cleaned[:-1]

    if len(cleaned) < 3: raise ValueError("The watershed boundary needs at least three distinct vertices.")

    return cleaned


def site_extent(polygon, outlet=None, padding=0.35):
    """
    Bounding box of the watershed (and outlet) with a margin for labels, in map units.
    """

    xs = [point[0] for point in polygon]
    ys = [point[1] for point in polygon]

    if outlet:

        xs.append(outlet[0])
        ys.append(outlet[1])

    span = max(max(xs) - min(xs), max(ys) - min(ys), 1.0)
    margin = span * padding

    return [min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin]


def projected_crs(definition):

    crs = CRS.from_user_input(definition)

    if crs.is_geographic: raise ValueError("Choose a projected map CRS (metres or feet) before measuring the watershed.")

    return crs


def polygon_area_m2(points, definition):
    """
    Shoelace area in CRS units squared, converted to square metres.

    Projected-plane area is adequate for small watersheds; the report states this.
    """

    vertices = validate_polygon(points)
    crs = projected_crs(definition)
    to_meters = crs_units_to_meters(crs.linear_units)
    doubled_area = 0.0

    for index, (x, y) in enumerate(vertices):

        next_x, next_y = vertices[(index + 1) % len(vertices)]
        doubled_area += x * next_y - next_x * y

    return abs(doubled_area) / 2 * to_meters ** 2


def edge_lengths_m(points, definition):
    """
    Length of each boundary edge (vertex i to i+1, closing back to vertex 1), in metres.
    """

    vertices = validate_polygon(points)
    crs = projected_crs(definition)
    to_meters = crs_units_to_meters(crs.linear_units)
    lengths = []

    for index, (x, y) in enumerate(vertices):

        next_x, next_y = vertices[(index + 1) % len(vertices)]
        lengths.append(hypot(next_x - x, next_y - y) * to_meters)

    return lengths


def polygon_perimeter_m(points, definition):

    vertices = validate_polygon(points)
    crs = projected_crs(definition)
    to_meters = crs_units_to_meters(crs.linear_units)
    perimeter = 0.0

    for index, (x, y) in enumerate(vertices):

        next_x, next_y = vertices[(index + 1) % len(vertices)]
        perimeter += hypot(next_x - x, next_y - y)

    return perimeter * to_meters


def to_wgs84(points, definition):

    source = CRS.from_user_input(definition)
    eastings = [point[0] for point in points]
    northings = [point[1] for point in points]
    longitudes, latitudes = transform(source, CRS.from_epsg(4326), eastings, northings)
    converted = list(zip(longitudes, latitudes))
    invalid = not all(isfinite(longitude) and isfinite(latitude) for longitude, latitude in converted)

    if invalid: raise ValueError("Coordinates are outside the selected coordinate system.")

    return converted


def area_distortion_warning(definition):
    """
    Explain area exaggeration for Web Mercator, whose planar units are not ground metres.
    """

    crs = CRS.from_user_input(definition)
    web_mercator = crs.to_epsg() in {3857, 900913, 3785}

    if web_mercator: return "The map CRS is Web Mercator (EPSG:3857), which exaggerates planar areas and lengths away from the equator. Use a local projected CRS (for example a State Plane or UTM zone) for design areas."

    return None


def crs_label(definition):

    crs = CRS.from_user_input(definition)
    epsg = crs.to_epsg()
    name = crs.to_dict().get("proj") if epsg is None else None

    return f"EPSG:{epsg}" if epsg is not None else str(name or definition)
