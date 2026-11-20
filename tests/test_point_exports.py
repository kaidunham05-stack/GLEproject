"""
Verify complete, document-isolated exports with exact source coordinates and selections.
"""

import csv
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aerial_viewer.web import create_app


class PointExportTests(unittest.TestCase):
    """
    Use more than a map/table batch; exports must include unloaded and hidden points.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        images = root / "images"
        images.mkdir()
        self.app = create_app(images, root / "catalog.sqlite3", root / "settings.json", root / "documents.sqlite3")
        self.client = self.app.test_client()
        self.document = self.client.post("/api/documents", json={"name": "Survey export"}).json
        self.base = f'/api/documents/{self.document["id"]}'
        self.document["state"]["groups"].append({"id": "survey", "name": "Survey, north", "visible": False})
        self.document = self.client.put(self.base, json={"name": self.document["name"], "revision": self.document["revision"], "state": self.document["state"]}).json

        for offset in [0, 500]:

            records = [{"id": f"point-{index}", "name": f"Pôle, {index}\nSurvey", "type": "point", "groupId": "background", "crs": "EPSG:4326", "coordinates": [-89 + index * .00001, 43, index * .1], "visible": index != 0} for index in range(offset, min(offset + 500, 601))]
            self.mutate(records)

        self.mutate([{"id": "point-survey", "name": "=Untrusted label", "type": "point", "groupId": "survey", "crs": "EPSG:3857", "coordinates": [111319.49079327357, 0, 17.25]}, {"id": "polyline-line", "name": "Line", "type": "polyline", "groupId": "background", "crs": "EPSG:4326", "coordinates": [[-89, 43, 0], [-88, 44, 0]]}])
        self.url = self.base + "/points/export"

    def mutate(self, items):

        response = self.client.post(self.base + "/features", json={"revision": self.document["revision"], "items": items})
        self.assertEqual(response.status_code, 200, response.json)
        self.document = response.json

    def test_layer_csv_contains_all_batches_hidden_points_and_exact_source_fields(self):

        revision = self.document["revision"]

        with self.client.post(self.url, json={"format": "csv", "layer": "background"}) as response:

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["X-Point-Count"], "601")
            self.assertIn("attachment", response.headers["Content-Disposition"])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            rows = list(csv.DictReader(StringIO(response.data.decode("utf-8-sig"))))

        self.assertEqual(len(rows), 601)
        self.assertEqual(rows[0]["label"], "Pôle, 0\nSurvey")
        self.assertEqual(rows[0]["visible"], "False")
        self.assertEqual(float(rows[-1]["x"]), -89 + 600 * .00001)
        self.assertEqual(float(rows[-1]["z"]), 60)
        self.assertEqual(rows[-1]["crs"], "EPSG:4326")
        self.assertEqual(self.client.get(self.base + "?features=external").json["revision"], revision)

    def test_selected_geojson_reprojects_xy_and_preserves_source_z_and_styling(self):

        selection = {"ids": ["point-0", "point-survey", "polyline-line", "point-missing"], "scope": None, "excludedIds": ["point-0"]}

        with self.client.post(self.url, json={"format": "geojson", "selection": selection}) as response:

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "application/geo+json")
            data = response.json

        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual(len(data["features"]), 1)
        feature = data["features"][0]
        self.assertEqual(feature["geometry"]["type"], "Point")
        self.assertAlmostEqual(feature["geometry"]["coordinates"][0], 1)
        self.assertAlmostEqual(feature["geometry"]["coordinates"][1], 0)
        self.assertEqual(len(feature["geometry"]["coordinates"]), 2)
        properties = feature["properties"]
        self.assertEqual(properties["z"], 17.25)
        self.assertEqual(properties["crs"], "EPSG:3857")
        self.assertEqual(properties["layer_name"], "Survey, north")
        self.assertEqual(properties["label"], "=Untrusted label")
        self.assertEqual(properties["fill"], "#c54326")

    def test_type_scoped_selection_exports_only_selected_points(self):

        segments = {"scope": "document", "kind": "polyline", "ids": [], "excludedIds": []}

        with self.client.post(self.url, json={"format": "csv", "selection": segments}) as response:

            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["X-Point-Count"], "0")

        segments["ids"] = ["point-0"]

        with self.client.post(self.url, json={"format": "csv", "selection": segments}) as response:

            self.assertEqual(response.headers["X-Point-Count"], "1")

    def test_scoped_selection_respects_exclusions_explicit_other_layer_ids_and_document_isolation(self):

        other = self.client.post("/api/documents", json={"name": "Other"}).json
        record = {"id": "point-foreign", "name": "Foreign", "type": "point", "groupId": "background", "crs": "EPSG:4326", "coordinates": [0, 0, 0]}
        self.client.post(f'/api/documents/{other["id"]}/features', json={"revision": other["revision"], "items": [record]})
        selection = {"scope": "background", "ids": ["point-survey", "point-foreign"], "excludedIds": ["point-0"]}

        with self.client.post(self.url, json={"format": "csv", "selection": selection}) as response:

            rows = list(csv.DictReader(StringIO(response.data.decode("utf-8-sig"))))

        self.assertEqual(len(rows), 601)
        self.assertNotIn("point-0", [row["id"] for row in rows])
        self.assertNotIn("point-foreign", [row["id"] for row in rows])
        self.assertEqual(rows[-1]["id"], "point-survey")
        self.assertEqual(rows[-1]["label"], "'=Untrusted label")
        self.assertEqual(rows[-1]["layer_name"], "Survey, north")

        with self.client.post(self.url, json={"format": "geojson", "selection": {"scope": "document"}}) as response:

            self.assertEqual(len(response.json["features"]), 602)

    def test_invalid_and_empty_requests_have_clear_behavior(self):

        invalid = [None, {"format": []}, {"format": "csv"}, {"format": "csv", "layer": "missing"}, {"format": "csv", "layer": "background", "selection": {}}, {"format": "geojson", "selection": {"scope": []}}, {"format": "csv", "selection": {"ids": "point-0"}}]

        for payload in invalid:

            with self.client.post(self.url, json=payload) as response:

                self.assertIn(response.status_code, [400, 415])

        with self.client.post(self.url, json={"format": "geojson", "selection": {"ids": []}}) as response:

            self.assertEqual(response.json["features"], [])

        with self.client.post("/api/documents/missing/points/export", json={"format": "csv", "layer": "background"}) as response:

            self.assertEqual(response.status_code, 404)
