"""
Exercise geometry-free selection style reads and transactional bulk writes.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aerial_viewer.documents import DocumentStore
from aerial_viewer.web import create_app


class FeatureStyleTests(unittest.TestCase):
    """
    Style hidden and unloaded features without changing geometry or other documents.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        images = root / "images"
        images.mkdir()
        self.database = root / "documents.sqlite3"
        self.client = create_app(images, root / "catalog.sqlite3", root / "settings.json", self.database).test_client()
        self.document = self.client.post("/api/documents", json={"name": "Styles"}).json
        self.url = f'/api/documents/{self.document["id"]}/features'
        self.points = [{"id": f"point-{index}", "type": "point", "name": f"Point {index}", "groupId": "background", "coordinates": [-89 + index * .001, 43, index], "crs": "EPSG:4326", "visible": index % 2 == 0, "color": "#123456" if index else "#abcdef", "fill": "none", "width": 2} for index in range(40)]
        self.line = {"id": "polyline-one", "type": "polyline", "name": "Line", "groupId": "background", "coordinates": [[-89, 43, 9], [-88.99, 43, 10]], "crs": "EPSG:4326", "color": "#176e96", "width": 3}
        self.document = self.write({"items": [*self.points, self.line]}).json

    def write(self, operation):

        return self.client.post(self.url, json={"revision": self.document["revision"], **operation})

    def styles(self, selection):

        return self.client.get(self.url, query_string={"styleSummary": 1, "selection": json.dumps(selection)})

    def test_mixed_style_summary_counts_hidden_and_unloaded_selection(self):

        result = self.styles({"scope": "background", "excludedIds": ["point-39"]})
        self.assertEqual(result.status_code, 200)
        point = next(style for style in result.json["styles"] if style["type"] == "point")
        self.assertEqual(point["count"], 39)
        self.assertIsNone(point["color"])
        self.assertEqual(point["width"], 2)
        self.assertNotIn("coordinates", point)
        self.assertEqual(self.styles({"ids": ["point-0"]}).json["styles"][0]["color"], "#abcdef")

    def test_type_scoped_style_update_leaves_other_geometry_unchanged(self):

        selection = {"scope": "document", "kind": "point", "excludedIds": ["point-39"]}
        summary = self.styles(selection).json["styles"]
        self.assertEqual([(entry["type"], entry["count"]) for entry in summary], [("point", 39)])
        response = self.write({"action": "style", **selection, "styles": [{"type": "point", "patch": {"width": 6}}, {"type": "polyline", "patch": {"color": "#ff0000"}}]})
        self.assertEqual(response.status_code, 200)
        items = DocumentStore(self.database).get(self.document["id"])["state"]["items"]
        line = next(item for item in items if item["type"] == "polyline")
        self.assertEqual(line["color"], "#176e96")

    def test_scoped_partial_style_writes_preserve_source_geometry_and_index(self):

        store = DocumentStore(self.database)

        with store.connect() as connection:

            bounds = [tuple(row) for row in connection.execute("SELECT * FROM feature_bounds ORDER BY key")]

        response = self.write({"action": "style", "scope": "document", "excludedIds": ["point-39"], "styles": [{"type": "point", "patch": {"width": 6, "fill": "#00ff00"}}, {"type": "polyline", "patch": {"color": "#ff0000"}}]})
        self.assertEqual(response.status_code, 200, response.json)
        items = store.get(self.document["id"])["state"]["items"]

        for item in items:

            original = self.line if item["type"] == "polyline" else self.points[int(item["id"].split("-")[1])]
            self.assertEqual(item["coordinates"], original["coordinates"])
            self.assertEqual(item["crs"], original["crs"])

            if item["type"] == "point": self.assertEqual(item["width"], 2 if item["id"] == "point-39" else 6)

        with store.connect() as connection:

            self.assertEqual([tuple(row) for row in connection.execute("SELECT * FROM feature_bounds ORDER BY key")], bounds)

        other = self.client.post("/api/documents", json={"name": "Other"}).json
        self.assertEqual(self.client.get(f'/api/documents/{other["id"]}/features', query_string={"styleSummary": 1, "selection": '{"scope":"document"}'}).json, {"styles": []})

    def test_invalid_patch_rolls_back_whole_operation_and_revision(self):

        operation = {"action": "style", "scope": "document", "styles": [{"type": "point", "patch": {"color": "#ff0000"}}, {"type": "polyline", "patch": {"width": 99}}]}
        response = self.write(operation)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.styles({"ids": ["point-0"]}).json["styles"][0]["color"], "#abcdef")
        self.assertEqual(DocumentStore(self.database).get(self.document["id"])["revision"], self.document["revision"])
        operation["styles"] = [{"type": "point", "patch": {"coordinates": [0, 0, 0]}}]
        self.assertEqual(self.write(operation).status_code, 400)

    def test_invalid_selection_and_stale_revision_are_rejected(self):

        for selection in [[], {"ids": "point-0"}, {"scope": []}, {"excludedIds": [False]}]:

            self.assertEqual(self.styles(selection).status_code, 400)

        operation = {"action": "style", "ids": ["point-0"], "styles": [{"type": "point", "patch": {"width": 5}}]}
        self.assertEqual(self.write(operation).status_code, 200)
        self.assertEqual(self.write(operation).status_code, 409)
