"""
Verify server document persistence, workspace isolation, and revision conflicts.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aerial_viewer.web import create_app
from aerial_viewer.documents import DocumentStore


class DocumentTests(unittest.TestCase):
    """
    Keep document databases and image roots isolated from the real collection.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(prefix="document-test-", dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.images = self.root / "images"
        self.images.mkdir()
        self.database = self.root / "documents.sqlite3"
        self.client = self.make_app().test_client()

    def make_app(self):

        return create_app(self.images, self.root / "catalog.sqlite3", self.root / "settings.json", self.database)

    def test_points_survive_reopen_move_visibility_and_removal(self):

        document = self.client.post("/api/documents", json={"name": "Points"}).json
        state = document["state"]
        point = {"id": "point-test", "type": "point", "name": "Point 1", "groupId": "background", "visible": True, "coordinates": [-89.4, 43.1, 0.0], "crs": "EPSG:4326"}
        state["items"] = [point]
        state["groups"].append({"id": "survey", "name": "Survey"})
        endpoint = f'/api/documents/{document["id"]}'
        saved = self.client.put(endpoint, json={"name": "Points", "revision": document["revision"], "state": state})
        self.assertEqual(saved.status_code, 200)
        reopened = self.make_app().test_client().get(endpoint).json
        self.assertEqual({key: reopened["state"]["items"][0][key] for key in point}, point)
        state["items"][0].update(groupId="survey", visible=False)
        moved = self.client.put(endpoint, json={"name": "Points", "revision": reopened["revision"], "state": state}).json
        self.assertEqual(moved["state"]["items"][0]["groupId"], "survey")
        self.assertFalse(moved["state"]["items"][0]["visible"])
        state["items"] = []
        removed = self.client.put(endpoint, json={"name": "Points", "revision": moved["revision"], "state": state})
        self.assertEqual(removed.json["state"]["items"], [])

    def test_point_projection_and_validation(self):

        point = {"id": "point-test", "type": "point", "name": "Point 1", "groupId": "background", "coordinates": [-89.4, 43.1, 0.0], "crs": "EPSG:4326"}
        projected = self.client.post("/api/points/project", json={"points": [point], "crs": "EPSG:3857"})
        self.assertEqual(projected.status_code, 200)
        position = projected.json["points"][0]
        self.assertAlmostEqual(position[0], -9951962.4769, places=3)
        converted = {**point, "coordinates": [*position, 0.0], "crs": "EPSG:3857"}
        restored = self.client.post("/api/points/project", json={"points": [converted], "crs": "EPSG:4326"}).json["points"][0]
        self.assertAlmostEqual(restored[0], -89.4, places=7)
        self.assertAlmostEqual(restored[1], 43.1, places=7)
        document = self.client.post("/api/documents", json={"name": "Invalid point"}).json

        for change in [{"coordinates": [1, 2]}, {"coordinates": [True, 2, 0]}, {"groupId": "missing"}, {"id": 1}, {"crs": "invalid"}]:

            document["state"]["items"] = [{**point, **change}]
            response = self.client.put(f'/api/documents/{document["id"]}', json={"name": "Invalid point", "revision": document["revision"], "state": document["state"]})
            self.assertEqual(response.status_code, 400)

    def test_create_list_and_reopen_after_server_restart(self):

        created = self.client.post("/api/documents", json={"name": "Survey"})
        self.assertEqual(created.status_code, 201)
        document = created.json
        self.assertEqual(document["state"]["root"], str(self.images.resolve()))
        self.assertEqual(document["state"]["groups"][0]["name"], "Background Images")
        self.assertEqual(document["state"]["items"], [])
        restarted = self.make_app().test_client()
        self.assertEqual(restarted.get(f'/api/documents/{document["id"]}').json, document)
        self.assertEqual(restarted.get("/api/documents").json["documents"][0]["name"], "Survey")

    def test_save_preserves_layers_projection_and_future_items_without_touching_another_document(self):

        first = self.client.post("/api/documents", json={"name": "First"}).json
        second = self.client.post("/api/documents", json={"name": "Second"}).json
        state = first["state"]
        state.update(mapCrs="EPSG:7599", layers=[{"id": 1, "path": "flight/a.tif", "visible": False}], memberships={"1": "background"}, items=[{"type": "future-point"}])
        response = self.client.put(f'/api/documents/{first["id"]}', json={"name": "First", "revision": first["revision"], "state": state})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["state"], state)
        self.assertEqual(response.json["revision"], 2)
        self.assertEqual(self.client.get(f'/api/documents/{second["id"]}').json, second)

    def test_conflicting_save_does_not_overwrite(self):

        document = self.client.post("/api/documents", json={"name": "Survey"}).json
        payload = {"name": "Saved", "revision": 1, "state": document["state"]}
        route = f'/api/documents/{document["id"]}'
        self.assertEqual(self.client.put(route, json=payload).status_code, 200)
        payload["name"] = "Stale"
        self.assertEqual(self.client.put(route, json=payload).status_code, 409)
        self.assertEqual(self.client.get(route).json["name"], "Saved")

    def test_operation_receipts_replay_writes_once_and_preserve_conflicts(self):

        document = self.client.post("/api/documents", json={"name": "Survey"}).json
        route = f'/api/documents/{document["id"]}'
        payload = {"name": "Saved", "revision": 1, "state": document["state"], "operationId": "metadata-one"}
        saved = self.client.put(route, json=payload)
        replay = self.make_app().test_client().put(route, json=payload)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(replay.json, saved.json)
        self.assertEqual(replay.json["revision"], 2)
        self.assertEqual(self.client.put(route, json={**payload, "name": "Different"}).status_code, 400)
        point = {"id": "point-one", "type": "point", "name": "Point", "groupId": "background", "visible": True, "coordinates": [-89.4, 43.1, 0], "crs": "EPSG:4326"}
        operation = {"revision": 2, "operationId": "feature-one", "items": [point]}
        endpoint = route + "/features"
        created = self.client.post(endpoint, json=operation)
        repeated = self.client.post(endpoint, json=operation)
        self.assertEqual(created.status_code, 200)
        self.assertEqual(repeated.json, created.json)
        self.assertEqual(repeated.json["revision"], 3)
        self.assertEqual(self.client.put(route, json=payload).status_code, 409)
        self.assertEqual(self.client.post(endpoint, json={**operation, "operationId": "new-operation"}).status_code, 409)

    def test_invalid_inputs_and_unknown_documents(self):

        for payload in [{"name": ""}, [], {"name": "Bad", "state": {"root": "folder"}}]:

            self.assertEqual(self.client.post("/api/documents", json=payload).status_code, 400)

        self.assertEqual(self.client.get("/api/documents/missing").status_code, 404)

    def test_document_can_remain_empty_after_deleting_its_last_layer(self):

        document = self.client.post("/api/documents", json={"name": "Empty"}).json
        state = document["state"]
        state.update(groups=[], layers=[], excludedPaths=["removed.tif"])
        route = f'/api/documents/{document["id"]}'
        saved = self.client.put(route, json={"name": document["name"], "state": state, "revision": document["revision"]})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.make_app().test_client().get(route).json["state"], state)

    def test_recent_five_and_pagination_follow_last_modification(self):

        documents = [self.client.post("/api/documents", json={"name": f"Survey {index}"}).json for index in range(12)]
        store = DocumentStore(self.database)

        with store.connect() as connection:

            for index, document in enumerate(documents):

                timestamp = f"2000-01-{index + 1:02d}T00:00:00.000Z"
                connection.execute("UPDATE documents SET updated_at = ? WHERE id = ?", (timestamp, document["id"]))

        pages = [self.client.get(f"/api/documents?page={page}").json for page in (1, 2, 3)]
        self.assertEqual([len(page["documents"]) for page in pages], [5, 5, 2])
        identities = [document["id"] for page in pages for document in page["documents"]]
        self.assertEqual(identities, [document["id"] for document in reversed(documents)])
        self.assertEqual(pages[0]["total"], 12)
        self.assertEqual(pages[0]["pages"], 3)
        oldest = documents[0]
        self.client.put(f'/api/documents/{oldest["id"]}', json={"name": oldest["name"], "state": oldest["state"], "revision": 1})
        self.assertEqual(self.client.get("/api/documents").json["documents"][0]["id"], oldest["id"])
        self.assertEqual(self.client.get("/api/documents?page=999").json["page"], 3)
        self.assertEqual(self.client.get("/api/documents?page=bad").status_code, 400)
