"""
Verify vector pagination, spatial loading, validation, and revision safety.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aerial_viewer.documents import DocumentStore
from aerial_viewer.web import create_app


class FeatureTests(unittest.TestCase):
    """
    Exercise feature APIs using disposable documents and catalogs.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(prefix="feature-test-", dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.images = self.root / "images"
        self.images.mkdir()
        self.database = self.root / "documents.sqlite3"
        self.app = create_app(self.images, self.root / "catalog.sqlite3", self.root / "settings.json", self.database)
        self.client = self.app.test_client()
        self.document = self.client.post("/api/documents", json={"name": "Vectors"}).json
        self.url = f'/api/documents/{self.document["id"]}/features'
        self.state = self.document["state"]
        self.state["groups"].append({"id": "survey", "name": "Survey"})
        self.save_metadata()

    def point(self, index, **changes):

        return {"id": f"point-{index}", "type": "point", "name": f"Point {index}", "groupId": "background", "coordinates": [-89 + index * 0.001, 43, 0], "crs": "EPSG:4326", **changes}

    def save_metadata(self):

        response = self.client.put(self.url.removesuffix("/features"), json={"name": "Vectors", "revision": self.document["revision"], "state": self.state})
        self.assertEqual(response.status_code, 200, response.json)
        self.document = response.json

    def mutate(self, **operation):

        response = self.client.post(self.url, json={"revision": self.document["revision"], **operation})
        self.assertEqual(response.status_code, 200, response.json)
        self.document = response.json

        return response.json

    def test_display_clusters_and_simplification_preserve_editor_geometry(self):

        for offset in range(0,1600,400):

            self.mutate(items=[self.point(index,coordinates=[-89+(index%40)*.0001,43+(index//40)*.0001,0]) for index in range(offset,offset+400)])

        coordinates = [[-89+index*.00001,43,0] for index in range(100)]
        self.mutate(items=[{"id":"polyline-lod","type":"polyline","name":"Survey line","groupId":"background","coordinates":coordinates,"crs":"EPSG:4326"}])
        overview = self.client.get(self.url,query_string={"bbox":"-90,42,-88,44","crs":"EPSG:4326","lod":1,"resolution":.001,"pageSize":500}).json
        clusters = [item for item in overview["items"] if item["type"] == "cluster"]
        self.assertEqual(sum(item["clusterCount"] for item in clusters),1600)
        self.assertLessEqual(len(clusters),400)
        line = next(item for item in overview["items"] if item["id"] == "polyline-lod")
        self.assertEqual(len(line["positions"]),2)
        self.assertNotIn("coordinates",line)
        default_crs = self.client.get(self.url,query_string={"bbox":"-90,42,-88,44","lod":1,"resolution":.001,"pageSize":500})
        self.assertEqual(default_crs.status_code,200,default_crs.json)
        self.assertEqual(self.client.get(self.url,query_string={"bbox":"0,0,1,1","lod":1,"resolution":"nan"}).status_code,400)
        exact = self.client.get(self.url,query_string={"kind":"polyline"}).json["items"][0]
        self.assertEqual(exact["coordinates"],coordinates)
        close = self.client.get(self.url,query_string={"bbox":"-89.00001,42.99999,-88.99985,43.00015","crs":"EPSG:4326","lod":1,"resolution":.000001}).json
        self.assertTrue(any(item["type"] == "point" for item in close["items"]))
        self.assertFalse(any(item["type"] == "cluster" for item in close["items"]))

    def test_metadata_does_not_download_vectors_and_table_pages_are_bounded(self):

        self.mutate(items=[self.point(index) for index in range(61)])
        self.assertEqual(self.document["state"]["items"], [])
        self.assertEqual(self.document["featureSummary"][0]["count"], 61)
        counts = []
        identities = []

        for page in [1, 2, 3]:

            result = self.client.get(self.url, query_string={"page": page, "pageSize": 25, "group": "background", "kind": "point"}).json
            counts.append(len(result["items"]))
            identities.extend(item["id"] for item in result["items"])

        self.assertEqual(counts, [25, 25, 11])
        self.assertEqual(len(set(identities)), 61)
        reopened = self.client.get(self.url.removesuffix("/features") + "?features=external").json
        self.assertEqual(reopened["state"]["items"], [])
        self.state = reopened["state"]
        self.state["mapCrs"] = "EPSG:3857"
        self.save_metadata()
        self.assertEqual(self.client.get(self.url).json["total"], 61)

    def test_spatial_filter_excludes_far_hidden_and_other_layer_features(self):

        self.mutate(items=[self.point(0), self.point(1), self.point(200), self.point(2, visible=False), self.point(3, groupId="survey")])
        result = self.client.get(self.url, query_string={"bbox": "-89.01,42.9,-88.99,43.1", "crs": "EPSG:4326", "groups": '["background"]'}).json
        self.assertEqual({item["id"] for item in result["items"]}, {"point-0", "point-1"})
        self.assertEqual(result["items"][0]["positions"], [[-89, 43]])
        extent = self.client.get(self.url, query_string={"extent": 1, "crs": "EPSG:4326", "groups": '["background"]'}).json["bounds"]
        self.assertLessEqual(extent[0], -89)
        self.assertGreaterEqual(extent[2], -88.8)

    def test_edit_move_delete_and_conflict_do_not_require_downloading_all_features(self):

        first_revision = self.document["revision"]
        self.mutate(items=[self.point(1), self.point(2)])
        stale = self.client.post(self.url, json={"revision": first_revision, "action": "delete", "scope": "document"})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.client.get(self.url).json["total"], 2)
        self.mutate(items=[self.point(1, name="Survey marker", coordinates=[-88.5, 43.2, 12], color="#123456", fill="none")])
        self.mutate(action="move", scope="background", groupId="survey")
        page = self.client.get(self.url, query_string={"group": "survey"}).json
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["items"][0]["name"], "Survey marker")
        self.assertEqual(page["items"][0]["fill"], "none")
        self.mutate(action="delete", scope="survey")
        self.assertEqual(self.client.get(self.url).json["total"], 0)
        with DocumentStore(self.database).connect() as connection:

            self.assertEqual(connection.execute("SELECT count(*) FROM feature_bounds").fetchone()[0], 0)

    def test_polylines_project_and_validate_with_atomic_failure(self):

        line = {"id": "polyline-one", "type": "polyline", "name": "Boundary", "groupId": "survey", "coordinates": [[-89, 43, 0], [-88.9, 43.1, 1]], "crs": "EPSG:4326", "width": 4, "color": "#00aabb"}
        self.mutate(items=[line])
        result = self.client.get(self.url, query_string={"kind": "polyline", "crs": "EPSG:3857"}).json
        self.assertEqual(len(result["items"][0]["positions"]), 2)
        self.assertEqual(result["items"][0]["width"], 4)

        for change in [{"width": 0}, {"color": "red"}, {"coordinates": [[1, 2, 0]]}, {"coordinates": [[1, 2, 0], [1, 2, 0]]}, {"groupId": "missing"}]:

            invalid = {**line, **change}
            response = self.client.post(self.url, json={"revision": self.document["revision"], "items": [self.point(9), invalid]})
            self.assertEqual(response.status_code, 400, response.json)
            self.assertEqual(self.client.get(self.url).json["total"], 1)

    def test_feature_records_survive_restart_and_layer_deletion_cascades(self):

        self.mutate(items=[self.point(4)])
        store = DocumentStore(self.database)
        restored = store.get(self.document["id"], external=True)
        self.assertEqual(restored["state"]["items"], [])
        self.assertEqual(restored["featureSummary"][0]["count"], 1)
        self.state = restored["state"]
        self.state["groups"] = []
        self.save_metadata()
        self.assertEqual(self.client.get(self.url).json["total"], 0)

    def test_invalid_queries_and_document_isolation(self):

        self.mutate(items=[self.point(1)])
        other = self.client.post("/api/documents", json={"name": "Other"}).json
        self.assertEqual(self.client.get(f'/api/documents/{other["id"]}/features').json["total"], 0)

        for query in [{"page": 0}, {"pageSize": 501}, {"bbox": "1,2,3"}, {"groups": "bad"}]:

            self.assertEqual(self.client.get(self.url, query_string=query).status_code, 400)

    def test_scope_exclusions_and_targeted_sql_preserve_index_and_identity(self):

        self.mutate(items=[self.point(index) for index in range(70)])
        self.mutate(action="move", scope="background", excludedIds=["point-1", "point-69"], groupId="survey")
        self.assertEqual(self.client.get(self.url, query_string={"group":"survey"}).json["total"], 68)
        self.mutate(action="delete", scope="document", excludedIds=["point-69"])
        result = self.client.get(self.url).json
        self.assertEqual([item["id"] for item in result["items"]], ["point-69"])
        with DocumentStore(self.database).connect() as connection:

            self.assertEqual(connection.execute("SELECT count(*) FROM feature_bounds").fetchone()[0],1)

    def test_type_scoped_selection_summarizes_and_moves_only_matching_features(self):

        points = [self.point(index, visible=index != 0) for index in range(35)]
        line = {"id": "polyline-one", "type": "polyline", "name": "Line", "groupId": "background", "coordinates": [[-89, 43, 0], [-88, 44, 0]], "crs": "EPSG:4326"}
        other_line = {**line, "id": "polyline-two", "groupId": "survey"}
        self.mutate(items=[*points, line, other_line])
        selection = {"scope": "document", "kind": "point", "excludedIds": ["point-34"], "ids": ["polyline-two"]}
        summary = self.client.get(self.url, query_string={"selectionSummary": 1, "selection": json.dumps(selection)})
        counts = {(entry["groupId"], entry["type"]): entry["count"] for entry in summary.json["groups"]}
        self.assertEqual(counts, {("background", "point"): 34, ("survey", "polyline"): 1})
        self.mutate(action="move", groupId="survey", **selection)
        result = self.client.get(self.url, query_string={"group": "background", "pageSize": 100}).json["items"]
        self.assertEqual({item["id"] for item in result}, {"point-34", "polyline-one"})
        self.mutate(action="delete", scope="document", kind="polyline")
        remaining = self.client.get(self.url, query_string={"pageSize": 100}).json["items"]
        self.assertEqual(len(remaining), 35)
        self.assertTrue(all(item["type"] == "point" for item in remaining))
        invalid = self.client.post(self.url, json={"revision": self.document["revision"], "action": "delete", "scope": "document", "kind": []})
        self.assertEqual(invalid.status_code, 400)

    def test_viewport_geometry_budget_uses_continuation_cursor_without_skips(self):

        records = [{"id":f"polyline-{index}","type":"polyline","name":"Long line","groupId":"background","crs":"EPSG:4326","coordinates":[[-89 + vertex * .0000001,43,0] for vertex in range(10000)]} for index in range(5)]
        self.mutate(items=records)
        query = {"bbox":"-90,42,-88,44","crs":"EPSG:4326","pageSize":500}
        identities = []

        while True:

            response = self.client.get(self.url,query_string=query).json
            self.assertLessEqual(response["vertices"],20000)
            self.assertLessEqual(response["geometryBytes"],2000000)
            identities.extend(record["id"] for record in response["items"])

            if not response["hasMore"]: break

            query["after"] = response["nextCursor"]

        self.assertEqual(len(set(identities)),5)
        self.assertEqual(len(identities),5)
