"""
Export exact stored points with bounded batches and a disposable download spool.
"""

import csv
from io import StringIO
import json
from math import isfinite
from tempfile import SpooledTemporaryFile

from rasterio.warp import transform
from werkzeug.utils import secure_filename

from .features import selection_where


COLUMNS = ["id", "label", "layer_id", "layer_name", "x", "y", "z", "crs", "color", "fill", "width", "visible"]


def point_filter(identity, options, groups):

    has_layer = "layer" in options
    has_selection = "selection" in options

    if has_layer == has_selection: raise ValueError("Choose a layer or a point selection to export.")

    clauses = ["document_id=?", "kind='point'"]
    parameters = [identity]

    if has_layer:

        layer = options["layer"]

        if not isinstance(layer, str) or layer not in groups: raise ValueError("Unknown export layer.")

        clauses.append("group_id=?")
        parameters.append(layer)

    else:

        selection = options["selection"]

        if not isinstance(selection, dict): raise ValueError("Invalid point selection.")

        selected, selected_parameters = selection_where(identity, selection, groups)
        clauses.append(f"({selected})")
        parameters.extend(selected_parameters)

    return " AND ".join(clauses), parameters


def csv_cell(value):

    # Labels can be opened in spreadsheets; keep their text from becoming formulas.
    dangerous_text = isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@"))

    return "'" + value if dangerous_text else value


def geographic_positions(records):

    batches = {}

    for record in records:

        batches.setdefault(record["crs"], []).append(record)

    positions = {}

    for crs, batch in batches.items():

        xs = [record["coordinates"][0] for record in batch]
        ys = [record["coordinates"][1] for record in batch]
        longitudes, latitudes = transform(crs, "EPSG:4326", xs, ys)

        for record, longitude, latitude in zip(batch, longitudes, latitudes):

            valid_position = all(isfinite(value) for value in [longitude, latitude]) and -90 <= latitude <= 90

            if not valid_position: raise ValueError("A point could not be converted to WGS84.")

            longitude = (longitude + 180) % 360 - 180
            positions[record["id"]] = [longitude, latitude]

    return positions


def build_point_export(store, identity, options):
    """
    Finish validation and serialization before sending headers; callers own the spool.
    """

    valid_format = isinstance(options, dict) and isinstance(options.get("format"), str) and options["format"] in {"csv", "geojson"}

    if not valid_format: raise ValueError("Choose CSV or GeoJSON.")

    output = SpooledTemporaryFile(max_size=2_000_000, mode="w+b")
    file_format = options["format"]
    count = 0

    try:

        with store.connect() as connection:

            connection.execute("BEGIN")
            document = connection.execute("SELECT name,state FROM documents WHERE id=?", (identity,)).fetchone()

            if document is None: raise LookupError("Document not found.")

            groups = {group["id"]: group["name"] for group in json.loads(document["state"])["groups"]}
            where, parameters = point_filter(identity, options, groups)
            cursor = connection.execute(f"SELECT data FROM features WHERE {where} ORDER BY key", parameters)
            scope_name = groups[options["layer"]] if "layer" in options else "selected"
            filename = secure_filename(f'{document["name"]}-{scope_name}-points') or "points"
            buffer = StringIO(newline="")
            writer = csv.writer(buffer)

            if file_format == "csv":

                writer.writerow(COLUMNS)
                output.write(buffer.getvalue().encode("utf-8-sig"))

            else:

                output.write(b'{"type":"FeatureCollection","features":[')

            for rows in iter(lambda: cursor.fetchmany(500), []):

                records = [json.loads(row[0]) for row in rows]
                positions = geographic_positions(records) if file_format == "geojson" else None

                for record in records:

                    x, y, z = record["coordinates"]
                    values = [record["id"], record["name"], record["groupId"], groups[record["groupId"]], x, y, z, record["crs"], record["color"], record["fill"], record["width"], record["visible"]]

                    if file_format == "csv":

                        buffer.seek(0)
                        buffer.truncate()
                        writer.writerow([csv_cell(value) for value in values])
                        output.write(buffer.getvalue().encode("utf-8"))

                    else:

                        # Z has no declared vertical datum, so retain it as a source property.
                        feature = {"type": "Feature", "id": record["id"], "geometry": {"type": "Point", "coordinates": positions[record["id"]]}, "properties": dict(zip(COLUMNS, values))}

                        if count: output.write(b",")

                        output.write(json.dumps(feature, ensure_ascii=False, allow_nan=False).encode("utf-8"))

                    count += 1

            if file_format == "geojson": output.write(b"]}")

        output.seek(0)
        mimetype = "text/csv" if file_format == "csv" else "application/geo+json"

        return output, f"{filename}.{file_format}", mimetype, count

    except BaseException:

        output.close()
        raise

