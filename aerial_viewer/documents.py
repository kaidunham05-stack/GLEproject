"""
Persist versioned document metadata and workspace snapshots without image pixels.
"""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .points import validate_points
from .features import KINDS, create_feature_schema, feature_summary, put_feature, query_features, mutate_selection


class DocumentStore:
    """
    Use short transactions and revision checks to prevent silent overwrites.
    """

    def __init__(self, path):

        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

        with self.connect() as connection:

            connection.execute("CREATE TABLE IF NOT EXISTS documents (id TEXT PRIMARY KEY, name TEXT NOT NULL, schema_version INTEGER NOT NULL DEFAULT 1, revision INTEGER NOT NULL DEFAULT 1, state TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')))")
            connection.execute("CREATE TABLE IF NOT EXISTS document_operations (document_id TEXT NOT NULL, operation_id TEXT NOT NULL, digest TEXT NOT NULL, revision INTEGER NOT NULL, PRIMARY KEY(document_id, operation_id))")
            create_feature_schema(connection)

    @contextmanager
    def connect(self):

        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row

        try:

            with connection:

                yield connection

        finally:

            connection.close()

    def list(self, page=1):

        with self.connect() as connection:

            total = connection.execute("SELECT count(*) FROM documents").fetchone()[0]
            pages = max(1, (total + 4) // 5)
            page = max(1, min(page, pages))
            offset = (page - 1) * 5
            rows = connection.execute("SELECT id, name, revision, updated_at FROM documents ORDER BY updated_at DESC, rowid DESC LIMIT 5 OFFSET ?", (offset,)).fetchall()

        return {"documents": [dict(row) for row in rows], "total": total, "page": page, "pageSize": 5, "pages": pages}

    def get(self, identity, external=False):

        with self.connect() as connection:

            row = connection.execute("SELECT * FROM documents WHERE id = ?", (identity,)).fetchone()

            if row is None: return None

            summary = feature_summary(connection, identity)
            vectors = [] if external else [json.loads(entry[0]) for entry in connection.execute("SELECT data FROM features WHERE document_id=? ORDER BY key", (identity,))]

        if row is None: return None

        result = dict(row)
        result["state"] = json.loads(result["state"])
        result["state"]["items"] = [item for item in result["state"].get("items", []) if item.get("type") not in KINDS] + vectors
        result["featureSummary"] = summary

        if external: result["state"]["featureStorage"] = "server"

        return result

    def operation_digest(self, operation_id, payload):

        if operation_id is None: return None

        if not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 128: raise ValueError("Invalid operation ID.")

        return sha256(json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()

    def operation_applied(self, connection, identity, operation_id, digest):

        if operation_id is None: return False

        receipt = connection.execute("SELECT digest,revision FROM document_operations WHERE document_id=? AND operation_id=?", (identity, operation_id)).fetchone()

        if receipt is None: return False

        if receipt["digest"] != digest: raise ValueError("Operation ID was reused with different content.")

        row = connection.execute("SELECT revision FROM documents WHERE id=?", (identity,)).fetchone()

        if row is None or row["revision"] != receipt["revision"]: raise LookupError("The previous operation succeeded, but the document has since changed elsewhere. Reopen before saving.")

        return True

    def record_operation(self, connection, identity, operation_id, digest, revision):

        if operation_id is None: return

        connection.execute("INSERT INTO document_operations VALUES (?,?,?,?)", (identity, operation_id, digest, revision))
        connection.execute("DELETE FROM document_operations WHERE document_id=? AND rowid NOT IN (SELECT rowid FROM document_operations WHERE document_id=? ORDER BY rowid DESC LIMIT 128)", (identity, identity))

    def save(self, name, state, identity=None, revision=None, operation_id=None):

        digest = self.operation_digest(operation_id, {"kind": "save", "name": name, "state": state, "revision": revision})

        invalid_name = not isinstance(name, str) or not name.strip() or len(name.strip()) > 120

        if invalid_name: raise ValueError("Enter a document name of 1–120 characters.")

        valid_state = isinstance(state, dict) and isinstance(state.get("root"), str) and bool(state["root"].strip()) and isinstance(state.get("groups"), list) and isinstance(state.get("layers"), list)

        if not valid_state: raise ValueError("The document workspace is incomplete.")

        for group in state["groups"]:

            valid_group = isinstance(group, dict) and isinstance(group.get("id"), str) and isinstance(group.get("name"), str)

            if not valid_group: raise ValueError("Invalid document layer.")

        valid_images = all(isinstance(image, dict) and isinstance(image.get("id"), int) for image in state["layers"])

        if not valid_images: raise ValueError("Invalid document image references.")

        if not isinstance(state.get("memberships", {}), dict): raise ValueError("Invalid document memberships.")

        group_ids = {group["id"] for group in state["groups"]}
        validate_points(state.get("items", []), group_ids)
        external = state.get("featureStorage") == "server"
        vectors = [item for item in state.get("items", []) if item.get("type") in KINDS]
        state = {**state, "items": [item for item in state.get("items", []) if item.get("type") not in KINDS]}
        state.pop("featureStorage", None)

        text = json.dumps(state, allow_nan=False)

        if len(text.encode("utf-8")) > 4_000_000: raise ValueError("The document exceeds the demo size limit.")

        with self.connect() as connection:

            connection.execute("BEGIN IMMEDIATE")
            already_applied = identity is not None and self.operation_applied(connection, identity, operation_id, digest)

            if already_applied: return self.get(identity, external)

            if identity is None:

                identity = str(uuid4())
                connection.execute("INSERT INTO documents (id, name, state) VALUES (?, ?, ?)", (identity, name.strip(), text))

            else:

                changed = connection.execute("UPDATE documents SET name = ?, state = ?, revision = revision + 1, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id = ? AND revision = ?", (name.strip(), text, identity, revision)).rowcount

                if not changed: raise LookupError("This document changed elsewhere. Reopen it before saving; your current view has not been closed.")

            if not external: connection.execute("DELETE FROM features WHERE document_id=?", (identity,))

            for item in vectors:

                put_feature(connection, identity, item, group_ids)

            retained_groups = list(group_ids)
            placeholders = ",".join("?" for group in retained_groups) or "NULL"
            if retained_groups:

                connection.execute(f"DELETE FROM features WHERE document_id=? AND group_id NOT IN ({placeholders})", [identity, *retained_groups])

            else:

                connection.execute("DELETE FROM features WHERE document_id=?", (identity,))

            if revision is not None: self.record_operation(connection, identity, operation_id, digest, revision + 1)

        return self.get(identity, external)

    def features(self, identity, arguments):

        with self.connect() as connection:

            return query_features(connection, identity, arguments)

    def mutate_features(self, identity, revision, operation):

        operation_id = operation.get("operationId")
        digest = self.operation_digest(operation_id, {"kind": "features", "operation": operation})

        with self.connect() as connection:

            connection.execute("BEGIN IMMEDIATE")
            already_applied = self.operation_applied(connection, identity, operation_id, digest)

            if already_applied: return self.get(identity, external=True)

            row = connection.execute("SELECT revision,state FROM documents WHERE id=?", (identity,)).fetchone()

            if row is None: raise ValueError("Document not found.")

            if row["revision"] != revision: raise LookupError("This document changed elsewhere. Reopen before editing features.")

            state = json.loads(row["state"])
            group_ids = {group["id"] for group in state["groups"]}
            action = operation.get("action", "upsert")
            identities = operation.get("ids", [])

            if not isinstance(identities, list) or not all(isinstance(value, str) for value in identities): raise ValueError("Invalid feature selection.")

            if action == "upsert":

                records = operation.get("items", [])

                if not isinstance(records, list) or not 1 <= len(records) <= 500: raise ValueError("Save 1–500 features at a time.")

                for item in records:

                    put_feature(connection, identity, item, group_ids)

            elif action in {"delete", "move", "style"}:

                mutate_selection(connection, identity, action, operation, group_ids)

            else:

                raise ValueError("Unknown feature operation.")

            changed = connection.execute("UPDATE documents SET revision=revision+1,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=? AND revision=?", (identity, revision)).rowcount

            if not changed: raise LookupError("Document changed elsewhere; feature edits were not saved.")

            self.record_operation(connection, identity, operation_id, digest, revision + 1)

        return self.get(identity, external=True)
