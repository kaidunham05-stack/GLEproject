"""
Validate persistent point records and transform their source coordinates for display.
"""

from math import isfinite

from rasterio.crs import CRS
from rasterio.warp import transform


def validate_points(items, group_ids=None):

    if not isinstance(items, list): raise ValueError("Document items must be a list.")

    identities = set()

    for item in items:

        if not isinstance(item, dict): raise ValueError("Invalid document item.")

        if item.get("type") != "point": continue

        coordinates = item.get("coordinates")
        valid_coordinates = isinstance(coordinates, list) and len(coordinates) == 3 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) for value in coordinates)
        valid_identity = isinstance(item.get("id"), str) and item["id"].startswith("point-") and item["id"] not in identities
        valid_layer = isinstance(item.get("groupId"), str) and (group_ids is None or item["groupId"] in group_ids)
        valid_name = isinstance(item.get("name"), str) and 0 < len(item["name"]) <= 120

        if not (valid_coordinates and valid_identity and valid_layer and valid_name): raise ValueError("Invalid point coordinates, identity, name, or layer.")

        CRS.from_user_input(item.get("crs", ""))
        identities.add(item["id"])


def project_points(points, definition):

    validate_points(points)
    target = CRS.from_user_input(definition)
    projected = []

    for point in points:

        if point.get("type") != "point": raise ValueError("Only points can be projected.")

        source = CRS.from_user_input(point["crs"])
        x, y, _ = point["coordinates"]
        eastings, northings = transform(source, target, [x], [y])
        position = [eastings[0], northings[0]]

        if not all(isfinite(value) for value in position): raise ValueError("Point is outside the selected coordinate system.")

        projected.append(position)

    return projected
