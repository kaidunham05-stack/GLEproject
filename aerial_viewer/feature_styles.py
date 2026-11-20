"""
Summarize and update selected styles without loading or rewriting feature geometry.
"""

from math import isfinite
import re


STYLE_FIELDS = {"point": {"color", "width", "fill"}, "polyline": {"color", "width"}}


def selected_styles(connection, where, parameters):

    columns = ",".join(f"min(json_extract(data,'$.{field}')),max(json_extract(data,'$.{field}'))" for field in ["color", "width", "fill"])
    rows = connection.execute(f"SELECT kind,count(*),{columns} FROM features WHERE {where} GROUP BY kind", parameters)
    result = []

    for row in rows:

        style = {"type": row[0], "count": row[1]}

        for index, field in enumerate(["color", "width", "fill"]):

            minimum, maximum = row[2 + index * 2:4 + index * 2]
            style[field] = minimum if minimum == maximum else None

        result.append(style)

    return {"styles": result}


def update_styles(connection, where, parameters, styles):

    if not isinstance(styles, list) or not 1 <= len(styles) <= 2: raise ValueError("Choose point or polyline styles to change.")

    for style in styles:

        if not isinstance(style, dict) or style.get("type") not in STYLE_FIELDS: raise ValueError("Unknown style type.")

        kind = style["type"]
        patch = style.get("patch")

        if not isinstance(patch, dict) or not patch or not set(patch) <= STYLE_FIELDS[kind]: raise ValueError("Invalid style fields.")

        values = []
        assignments = []

        for field, value in patch.items():

            valid = isinstance(value, str) and bool(re.fullmatch(r"#[0-9a-fA-F]{6}", value))

            if field == "fill" and value == "none": valid = True

            if field == "width": valid = isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and 1 <= value <= 12

            if not valid: raise ValueError("Use hex colors and a width from 1 to 12.")

            assignments.append(f"'$.{field}',?")
            values.append(value)

        updates = ",".join(assignments)
        connection.execute(f"UPDATE features SET data=json_set(data,{updates}) WHERE {where} AND kind=?", [*values, *parameters, kind])
