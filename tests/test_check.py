"""
Verify focused selection stays narrow and unknown changes fall back safely.
"""

import importlib.util
from io import StringIO
from pathlib import Path
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location("project_checks", Path(__file__).resolve().parents[1] / "scripts/check.py")
CHECKS = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKS)


class CheckSelectionTests(unittest.TestCase):
    """
    Protect the test selection contract as modules are added.
    """

    def test_editor_change_selects_only_editor_contract(self):

        tests, syntax, browser = CHECKS.select_checks(["static/feature-editor.js"])
        self.assertEqual(tests, ["tests/feature-editor.test.mjs"])
        self.assertEqual(syntax, ["static/feature-editor.js"])
        self.assertTrue(browser)

    def test_menu_change_selects_only_menu_contract(self):

        tests, _, _ = CHECKS.select_checks(["static/application-menu.js"])
        self.assertEqual(tests, ["tests/application-menu.test.mjs"])

    def test_vertex_editor_change_selects_its_owner_and_draft_contracts(self):

        tests, syntax, browser = CHECKS.select_checks(["static/vertex-editor.js"])
        self.assertEqual(tests, ["tests/feature-editor.test.mjs", "tests/vertex-editor.test.mjs"])
        self.assertEqual(syntax, ["static/vertex-editor.js"])
        self.assertTrue(browser)

    def test_viewport_and_python_changes_choose_related_contracts(self):

        tests, _, _ = CHECKS.select_checks(["static/feature-viewport.js", "aerial_viewer/features.py"])
        self.assertEqual(set(tests), {"tests/feature-viewport.test.mjs", "tests/map-selection.test.mjs", "tests/test_features.py", "tests/test_documents.py", "tests/test_feature_styles.py"})

    def test_docs_need_no_tests_and_unknown_code_runs_all(self):

        self.assertEqual(CHECKS.select_checks(["README.md"])[0], [])
        tests, _, _ = CHECKS.select_checks(["new_module.py"])
        self.assertIn("tests/test_catalog.py", tests)
        self.assertIn("tests/application-menu.test.mjs", tests)

    def test_missing_node_runs_python_checks_and_reports_skipped_javascript(self):

        with patch.object(CHECKS.shutil, "which", return_value=None), patch.object(CHECKS.sys, "argv", ["check.py", "--all"]), patch.object(CHECKS.subprocess, "run") as run, patch("sys.stdout", new_callable=StringIO) as output:

            CHECKS.main()

        self.assertIn("SKIPPED: JavaScript", output.getvalue())
        self.assertEqual(run.call_count, 1)
        self.assertIn("unittest", run.call_args.args[0])

    def test_strict_javascript_check_fails_if_node_is_missing(self):

        with patch.object(CHECKS.shutil, "which", return_value=None), patch.object(CHECKS.sys, "argv", ["check.py", "--require-javascript", "static/application-menu.js"]), patch("sys.stdout", new_callable=StringIO):

            with self.assertRaises(SystemExit) as error:

                CHECKS.main()

        self.assertEqual(error.exception.code, 1)

    def test_available_node_runs_selected_javascript_checks(self):

        with patch.object(CHECKS.shutil, "which", return_value="node-test"), patch.object(CHECKS.sys, "argv", ["check.py", "static/application-menu.js"]), patch.object(CHECKS.subprocess, "run") as run, patch("sys.stdout", new_callable=StringIO) as output:

            CHECKS.main()

        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args_list[0].args[0], ["node-test", "--check", "static/application-menu.js"])
        self.assertEqual(run.call_args_list[1].args[0], ["node-test", "--test", "tests/application-menu.test.mjs"])
        self.assertNotIn("SKIPPED", output.getvalue())
