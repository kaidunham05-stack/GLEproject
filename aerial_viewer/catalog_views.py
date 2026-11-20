"""
Materialize projected catalog metadata once; browse/query it without full transfers.
"""

from contextlib import closing
import json
from math import isfinite
import sqlite3
from threading import RLock


class CatalogViews:
    """
    Disposable spatial metadata indexes are rebuilt after catalog changes.
    """

    def __init__(self):

        self.ready = set()
        self.lock = RLock()

    def clear(self):

        with self.lock:

            self.ready.clear()

    def query(self, catalog, projection, build, arguments):

        identity = (str(catalog.database), projection["id"] if projection else "none")
        path = catalog.database.with_suffix(".views.sqlite3")

        with self.lock, closing(sqlite3.connect(path, timeout=30)) as connection, connection:

            connection.execute("CREATE TABLE IF NOT EXISTS entries (key INTEGER PRIMARY KEY, projection TEXT, image_id INTEGER, data TEXT)")
            connection.execute("CREATE INDEX IF NOT EXISTS projected_images ON entries(projection,image_id)")
            connection.execute("CREATE VIRTUAL TABLE IF NOT EXISTS bounds USING rtree(key,west,east,south,north)")
            token = identity[1]

            if identity not in self.ready:

                connection.execute("DELETE FROM bounds WHERE key IN (SELECT key FROM entries WHERE projection=?)", (token,))
                connection.execute("DELETE FROM entries WHERE projection=?", (token,))

                for record in catalog.records():

                    entry = build(record)
                    key = connection.execute("INSERT INTO entries(projection,image_id,data) VALUES (?,?,?)", (token,entry["id"],json.dumps(entry))).lastrowid

                    if entry.get("bounds"):

                        west,south,east,north = entry["bounds"]
                        connection.execute("INSERT INTO bounds VALUES (?,?,?,?,?)", (key,west,east,south,north))

                connection.commit()
                self.ready.add(identity)

            clauses = ["e.projection=?"]
            parameters = [token]
            join = " LEFT JOIN bounds b ON b.key=e.key"

            if arguments.get("ids"):

                clauses.append("e.image_id IN (SELECT value FROM json_each(?))")
                parameters.append(arguments["ids"])

            if arguments.get("id"):

                clauses.append("e.image_id=?")
                parameters.append(int(arguments["id"]))

            if arguments.get("bbox"):

                west,south,east,north = [float(value) for value in arguments["bbox"].split(",")]
                if not all(isfinite(value) for value in [west,south,east,north]) or west > east or south > north: raise ValueError("Invalid viewport bounds.")

                clauses.extend(["b.east>=?","b.west<=?","b.north>=?","b.south<=?"])
                parameters.extend([west,east,south,north])

            where = " AND ".join(clauses)
            extent = connection.execute(f"SELECT min(b.west),min(b.south),max(b.east),max(b.north) FROM entries e{join} WHERE {where}", parameters).fetchone()
            bounds = list(extent) if extent[0] is not None else None

            if arguments.get("extent"): return {"bounds":bounds}

            if arguments.get("manifest"):

                rows = connection.execute(f"SELECT data FROM entries e{join} WHERE {where} ORDER BY image_id", parameters).fetchall()
                images = [{name:entry.get(name) for name in ["id","name","path","status","error"]} for entry in [json.loads(row[0]) for row in rows]]

                return {"images":images,"bounds":bounds}

            page_size = min(100,max(1,int(arguments.get("pageSize",25))))
            total = connection.execute(f"SELECT count(*) FROM entries e{join} WHERE {where}", parameters).fetchone()[0]
            pages = max(1,(total+page_size-1)//page_size)
            page = min(pages,max(1,int(arguments.get("page",1))))
            rows = connection.execute(f"SELECT data FROM entries e{join} WHERE {where} ORDER BY image_id LIMIT ? OFFSET ?", [*parameters,page_size,(page-1)*page_size]).fetchall()

            return {"images":[json.loads(row[0]) for row in rows],"page":page,"pages":pages,"total":total,"bounds":bounds}
