"""
Check development version scope and endpoint defaults without loading imagery.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from flask import Flask

from aerial_viewer.development import frontend_version, install_reload


class DevelopmentTests(unittest.TestCase):
    """
    Runtime data must not cause browser refresh loops.
    """

    def test_frontend_changes_and_server_instances_change_version_but_data_does_not(self):

        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:

            root = Path(directory)
            (root / "static").mkdir()
            (root / "templates").mkdir()
            initial = frontend_version(root, "one")
            (root / "documents.sqlite3").write_text("data")
            (root / "catalog-settings.json").write_text("settings")
            self.assertEqual(frontend_version(root, "one"), initial)
            path = root / "static" / "component.js"
            path.write_text("code")
            changed = frontend_version(root, "one")
            self.assertNotEqual(initial, changed)
            path.unlink()
            self.assertEqual(initial, frontend_version(root, "one"))
            self.assertNotEqual(initial, frontend_version(root, "two"))

    def test_version_endpoint_is_opt_in_and_not_cached(self):

        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:

            app = Flask(__name__)
            install_reload(app, Path(directory))
            client = app.test_client()
            self.assertFalse(client.get("/api/development/version").json["enabled"])
            app.config["AUTO_RELOAD"] = True
            result = client.get("/api/development/version")
            self.assertTrue(result.json["enabled"])
            self.assertIn("no-store", result.headers["Cache-Control"])
            self.assertTrue(result.json["version"])

