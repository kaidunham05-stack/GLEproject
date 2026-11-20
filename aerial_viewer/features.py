"""
Store paged vector features separately from document metadata, with a spatial index.
"""

import json
from math import isfinite
import re

from rasterio.crs import CRS
from rasterio.warp import transform, transform_bounds

from .vector_lod import simplify_positions, cluster_points
from .feature_styles import selected_styles, update_styles


KINDS = {"point", "polyline"}


def validate_feature(record, group_ids):

    if not isinstance(record, dict): raise ValueError("Expected a feature object.")

    kind = record.get("type")
    valid_identity = isinstance(record.get("id"), str) and record["id"].startswith(f"{kind}-")
    valid_name = isinstance(record.get("name"), str) and 0 < len(record["name"].strip()) <= 120
    valid_group = record.get("groupId") in group_ids

    if kind not in KINDS or not (valid_identity and valid_name and valid_group): raise ValueError("Invalid feature identity, label, type, or layer.")

    vertices = [record.get("coordinates")] if kind == "point" else record.get("coordinates")
    valid_vertices = isinstance(vertices, list) and (kind == "point" or 2 <= len(vertices) <= 10000)

    if not valid_vertices: raise ValueError("A polyline needs 2–10000 vertices.")

    for vertex in vertices:

        valid_vertex = isinstance(vertex, list) and len(vertex) == 3 and all(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) for value in vertex)

        if not valid_vertex: raise ValueError("Coordinates must contain finite X, Y, and Z numbers.")

    if kind == "polyline" and all(vertex == vertices[0] for vertex in vertices): raise ValueError("A polyline needs distinct vertices.")

    source = CRS.from_user_input(record.get("crs", ""))
    color = record.get("color", "#c54326" if kind == "point" else "#176e96")
    fill = record.get("fill", "#c54326")
    valid_colors = isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color) and isinstance(fill, str) and (fill == "none" or re.fullmatch(r"#[0-9a-fA-F]{6}", fill))
    width = record.get("width", 2)
    valid_width = isinstance(width, (int, float)) and not isinstance(width, bool) and isfinite(width) and 1 <= width <= 12

    if not valid_colors or not valid_width: raise ValueError("Use hex colors and a line width from 1 to 12.")

    if not isinstance(record.get("visible", True), bool): raise ValueError("Feature visibility must be true or false.")

    xs, ys = transform(source, "EPSG:4326", [vertex[0] for vertex in vertices], [vertex[1] for vertex in vertices])

    if not all(isfinite(value) for value in [*xs, *ys]): raise ValueError("Feature is outside its coordinate system.")

    clean = {"id": record["id"], "type": kind, "name": record["name"].strip(), "groupId": record["groupId"], "coordinates": vertices[0] if kind == "point" else vertices, "crs": source.to_string(), "visible": record.get("visible", True), "color": color, "fill": fill, "width": width}
    bounds = [min(xs), max(xs), min(ys), max(ys)]

    return clean, bounds


def create_feature_schema(connection):

    connection.execute("CREATE TABLE IF NOT EXISTS features (key INTEGER PRIMARY KEY, document_id TEXT NOT NULL, id TEXT NOT NULL, kind TEXT NOT NULL, group_id TEXT NOT NULL, visible INTEGER NOT NULL, data TEXT NOT NULL, UNIQUE(document_id,id))")
    connection.execute("CREATE INDEX IF NOT EXISTS features_layer ON features(document_id,group_id,kind,key)")
    connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS feature_bounds USING rtree(key,west,east,south,north)")
    connection.execute("CREATE TRIGGER IF NOT EXISTS features_deleted AFTER DELETE ON features BEGIN DELETE FROM feature_bounds WHERE key=old.key; END")


def put_feature(connection, identity, record, group_ids):

    clean, bounds = validate_feature(record, group_ids)
    data = json.dumps(clean, allow_nan=False)
    connection.execute("INSERT INTO features(document_id,id,kind,group_id,visible,data) VALUES (?,?,?,?,?,?) ON CONFLICT(document_id,id) DO UPDATE SET group_id=excluded.group_id,visible=excluded.visible,data=excluded.data", (identity, clean["id"], clean["type"], clean["groupId"], clean["visible"], data))
    key = connection.execute("SELECT key FROM features WHERE document_id=? AND id=?", (identity, clean["id"])).fetchone()[0]
    connection.execute("INSERT OR REPLACE INTO feature_bounds VALUES (?,?,?,?,?)", (key, *bounds))

    return clean


def feature_summary(connection, identity):

    rows = connection.execute("SELECT group_id,kind,count(*) AS total,sum(visible) AS visible FROM features WHERE document_id=? GROUP BY group_id,kind", (identity,)).fetchall()

    return [{"groupId": row[0], "type": row[1], "count": row[2], "visible": row[3]} for row in rows]


def project_feature(record, definition):

    vertices = [record["coordinates"]] if record["type"] == "point" else record["coordinates"]
    xs, ys = transform(record["crs"], definition, [vertex[0] for vertex in vertices], [vertex[1] for vertex in vertices])

    if not all(isfinite(value) for value in [*xs, *ys]): raise ValueError("Feature cannot be displayed in this projection.")

    return {**record, "positions": list(map(list, zip(xs, ys)))}


def query_features(connection, identity, arguments):

    if arguments.get("selectionSummary") == "1":

        selection = json.loads(arguments.get("selection", "{}"))
        where, parameters = selection_where(identity, selection)
        rows = connection.execute(f"SELECT group_id,kind,count(*) FROM features WHERE {where} GROUP BY group_id,kind", parameters)

        return {"groups": [{"groupId": row[0], "type": row[1], "count": row[2]} for row in rows]}

    if arguments.get("styleSummary") == "1":

        selection = json.loads(arguments.get("selection", "{}"))
        where, parameters = selection_where(identity, selection)

        return selected_styles(connection, where, parameters)

    page = int(arguments.get("page", 1))
    page_size = int(arguments.get("pageSize", 25))

    if page < 1 or not 1 <= page_size <= 500: raise ValueError("Invalid feature page or page size (1–500).")

    clauses = ["f.document_id=?"]
    parameters = [identity]

    if arguments.get("groups") is not None:

        groups = json.loads(arguments["groups"])

        if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups): raise ValueError("Invalid visible layer list.")

        placeholders = ",".join("?" for group in groups) or "NULL"
        clauses.append(f"f.group_id IN ({placeholders})")
        parameters.extend(groups)

    for argument, column in [("group", "f.group_id"), ("kind", "f.kind")]:

        if arguments.get(argument):

            clauses.append(f"{column}=?")
            parameters.append(arguments[argument])

    viewport = arguments.get("bbox")
    join = ""

    if arguments.get("extent") == "1":

        where = " AND ".join([*clauses, "f.visible=1"])
        extent = connection.execute(f"SELECT min(b.west),min(b.south),max(b.east),max(b.north) FROM features f JOIN feature_bounds b ON b.key=f.key WHERE {where}", parameters).fetchone()
        bounds = None if extent[0] is None else list(transform_bounds("EPSG:4326", arguments.get("crs", "EPSG:4326"), *extent, densify_pts=21))

        return {"bounds": bounds}

    if viewport:

        bounds = [float(value) for value in viewport.split(",")]
        valid_bounds = len(bounds) == 4 and all(isfinite(value) for value in bounds) and bounds[0] <= bounds[2] and bounds[1] <= bounds[3]

        if not valid_bounds: raise ValueError("Invalid viewport bounds.")

        west, south, east, north = transform_bounds(arguments.get("crs", "EPSG:4326"), "EPSG:4326", *bounds, densify_pts=21)

        if east < west: west, east = -180, 180

        join = " JOIN feature_bounds b ON b.key=f.key"
        clauses.extend(["b.east>=?", "b.west<=?", "b.north>=?", "b.south<=?", "f.visible=1"])
        parameters.extend([west, east, south, north])

    where = " AND ".join(clauses)
    overview = viewport and arguments.get("lod") == "1"
    clusters = []
    tolerance = float(arguments.get("resolution", "0")) if overview else 0

    if not isfinite(tolerance) or tolerance < 0: raise ValueError("Invalid display resolution.")

    if overview:

        points = connection.execute(f"SELECT count(*) FROM features f{join} WHERE {where} AND f.kind='point'", parameters).fetchone()[0]

        if points > 1500:

            layers = connection.execute(f"SELECT count(DISTINCT f.group_id) FROM features f{join} WHERE {where}", parameters).fetchone()[0]
            columns = max(1, int((400 / max(1, layers)) ** .5))
            if layers <= 400:

                clusters = cluster_points(connection, join, where, parameters, [west,south,east,north], arguments.get("crs", "EPSG:4326"), columns)
                where += " AND f.kind!='point'"


    total = connection.execute(f"SELECT count(*) FROM features f{join} WHERE {where}", parameters).fetchone()[0]
    pages = max(1, (total + page_size - 1) // page_size)
    page = min(page, pages)
    offset = (page - 1) * page_size
    cursor = int(arguments.get("after", "0")) if viewport else None

    if cursor is not None and cursor < 0: raise ValueError("Invalid feature cursor.")

    cursor_clause = " AND f.key>?" if cursor is not None else ""
    query_parameters = [*parameters, cursor] if cursor is not None else parameters
    include_clusters = int(arguments.get("after", "0")) == 0
    record_limit = max(1, page_size - (len(clusters) if include_clusters else 0))
    rows = connection.execute(f"SELECT f.key,f.data FROM features f{join} WHERE {where}{cursor_clause} ORDER BY f.key LIMIT ? OFFSET ?", [*query_parameters, record_limit, 0 if viewport else offset]).fetchall()
    records = []
    vertices = len(clusters) if include_clusters else 0
    payload_bytes = len(json.dumps(clusters).encode("utf-8")) if include_clusters else 0
    next_cursor = None

    for row in rows:

        record = json.loads(row[1])

        if arguments.get("crs") or overview: record = project_feature(record, arguments.get("crs", "EPSG:4326"))

        if overview:

            if record["type"] == "polyline": record["positions"] = simplify_positions(record["positions"], tolerance)

            record.pop("coordinates", None)

        count = len(record["positions"]) if overview else 1 if record["type"] == "point" else len(record["coordinates"])
        size = len(json.dumps(record).encode("utf-8"))
        over_budget = viewport and (vertices + count > 20000 or payload_bytes + size > 2_000_000)

        if over_budget and records: break

        if over_budget: raise ValueError("Feature exceeds the map geometry budget; reduce its vertex count.")

        records.append(record)
        vertices += count
        payload_bytes += size
        next_cursor = row[0]

    has_more = bool(viewport and next_cursor is not None and connection.execute(f"SELECT 1 FROM features f{join} WHERE {where} AND f.key>? LIMIT 1", [*parameters, next_cursor]).fetchone())

    include_clusters = int(arguments.get("after", "0")) == 0
    return {"items": [*(clusters if include_clusters else []), *records], "page": page, "pageSize": page_size, "pages": pages, "total": total, "nextCursor": next_cursor if has_more else None, "hasMore": has_more, "vertices": vertices, "geometryBytes": payload_bytes, "overview": bool(overview)}


def selection_where(identity, operation, group_ids=None):

    if not isinstance(operation, dict): raise ValueError("Invalid feature selection.")

    scope = operation.get("scope")
    identities = operation.get("ids", [])
    excluded = operation.get("excludedIds", [])
    kind = operation.get("kind")

    if scope is not None and (not isinstance(scope, str) or (group_ids is not None and scope != "document" and scope not in group_ids)): raise ValueError("Unknown source layer.")

    if not isinstance(identities, list) or not all(isinstance(value, str) for value in identities): raise ValueError("Invalid feature selection.")

    if not isinstance(excluded, list) or not all(isinstance(value, str) for value in excluded): raise ValueError("Invalid excluded feature selection.")

    if kind is not None and (not isinstance(kind, str) or kind not in KINDS): raise ValueError("Unknown selected feature type.")

    explicit = "id IN (SELECT value FROM json_each(?))"
    selection = explicit
    parameters = [json.dumps(identities)]

    if scope is not None:

        scoped = "1" if scope == "document" else "group_id=?"
        scope_parameters = [] if scope == "document" else [scope]

        if kind is not None:

            scoped += " AND kind=?"
            scope_parameters.append(kind)

        selection = f"(({scoped}) OR {explicit})"
        parameters = [*scope_parameters, json.dumps(identities)]

    where = f"document_id=? AND ({selection}) AND id NOT IN (SELECT value FROM json_each(?))"
    parameters = [identity, *parameters, json.dumps(excluded)]

    return where, parameters


def mutate_selection(connection, identity, action, operation, group_ids):

    where, parameters = selection_where(identity, operation, group_ids)
    target = operation.get("groupId")

    if action == "move" and target not in group_ids: raise ValueError("Unknown destination layer.")

    if action == "delete":

        connection.execute(f"DELETE FROM features WHERE {where}", parameters)

    elif action == "style":

        update_styles(connection, where, parameters, operation.get("styles"))

    else:

        connection.execute(f"UPDATE features SET group_id=?, data=json_set(data,'$.groupId',?) WHERE {where}", [target, target, *parameters])
