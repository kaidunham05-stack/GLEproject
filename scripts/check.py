"""
Choose focused checks from explicit changed paths, falling back to all tests for unknown code.
"""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parent.parent
PYTHON_CONTRACTS = {
    "app.py": {"tests/test_development.py"},
    "aerial_viewer/development.py": {"tests/test_development.py"},
    "scripts/check.py": {"tests/test_check.py"},
    "aerial_viewer/features.py": {"tests/test_features.py", "tests/test_documents.py", "tests/test_feature_styles.py"},
    "aerial_viewer/documents.py": {"tests/test_documents.py", "tests/test_features.py", "tests/test_feature_styles.py"},
    "aerial_viewer/feature_styles.py": {"tests/test_feature_styles.py"},
    "aerial_viewer/points.py": {"tests/test_documents.py"},
    "aerial_viewer/point_exports.py": {"tests/test_point_exports.py"},
    "aerial_viewer/tile_cache.py": {"tests/test_tile_cache.py", "tests/test_catalog.py"},
    "aerial_viewer/catalog_views.py": {"tests/test_catalog.py"},
    "aerial_viewer/vector_lod.py": {"tests/test_features.py"},
    "aerial_viewer/catalog.py": {"tests/test_catalog.py"},
    "aerial_viewer/imagery.py": {"tests/test_catalog.py"},
    "aerial_viewer/culvert_routes.py": {"tests/test_culvert.py", "tests/test_land_cover.py", "tests/test_elevation.py"},
    "aerial_viewer/culvert_landcover.py": {"tests/test_land_cover.py"},
    "aerial_viewer/culvert/elevation.py": {"tests/test_elevation.py"},
    "aerial_viewer/culvert/storm_drain.py": {"tests/test_storm_drain.py"},
    "reference/storm_drains/pipe_sizes.csv": {"tests/test_storm_drain.py"},
    "reference/criteria/storm_drain_criteria.csv": {"tests/test_storm_drain.py"},
    "aerial_viewer/culvert/dnr_elevation.py": {"tests/test_elevation.py"},
    "aerial_viewer/culvert/landcover.py": {"tests/test_land_cover.py"},
    "reference/hydrology/curve_numbers.csv": {"tests/test_land_cover.py"},
    "reference/hydrology/land_cover_recognition.csv": {"tests/test_land_cover.py"},
    "aerial_viewer/culvert_imagery.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/__init__.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/units.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/rainfall.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/time_of_concentration.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/rational.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/geometry.py": {"tests/test_culvert.py"},
    "aerial_viewer/culvert/design.py": {"tests/test_culvert.py", "tests/test_land_cover.py", "tests/test_elevation.py", "tests/test_storm_drain.py"},
    "aerial_viewer/culvert/project.py": {"tests/test_culvert.py", "tests/test_elevation.py"},
    "aerial_viewer/culvert/figures.py": {"tests/test_culvert.py", "tests/test_land_cover.py"},
    "aerial_viewer/culvert/report.py": {"tests/test_culvert.py", "tests/test_land_cover.py", "tests/test_elevation.py", "tests/test_storm_drain.py"},
    "aerial_viewer/culvert/reference.py": {"tests/test_culvert.py", "tests/test_land_cover.py", "tests/test_storm_drain.py"},
    "reference/hydrology/runoff_coefficients.csv": {"tests/test_culvert.py", "tests/test_land_cover.py"},
    "reference/criteria/frequency_factors.csv": {"tests/test_culvert.py"},
    "reference/criteria/design_criteria.csv": {"tests/test_culvert.py"},
    "sample-project/data/rainfall/synthetic_idf.csv": {"tests/test_culvert.py"},
}
UI_CONTRACTS = {
    "static/features.js": {"tests/feature-editor.test.mjs", "tests/feature-viewport.test.mjs", "tests/feature-selection.test.mjs", "tests/map-selection.test.mjs", "tests/selection-properties.test.mjs"},
    "static/viewer.js": {"tests/feature-editor.test.mjs", "tests/application-menu.test.mjs", "tests/documents-ui.test.mjs", "tests/item-selection.test.mjs", "tests/drawing-tools.test.mjs", "tests/point-export.test.mjs", "tests/map-selection.test.mjs", "tests/selection-properties.test.mjs"},
    "templates/index.html": {"tests/application-menu.test.mjs", "tests/feature-editor.test.mjs", "tests/point-export.test.mjs", "tests/selection-properties.test.mjs"},
    "static/viewer.css": set(),
    "static/culvert-panel.js": {"tests/culvert-units.test.mjs", "tests/culvert-messages.test.mjs"},
    "static/land-cover-panel.js": {"tests/land-cover-rows.test.mjs", "tests/culvert-messages.test.mjs"},
    "static/land-cover-rows.js": {"tests/land-cover-rows.test.mjs"},
}


def javascript_dependencies(path, visited=None):

    visited = set() if visited is None else visited

    if path in visited: return visited

    visited.add(path)

    if not path.is_file(): return visited

    for reference in re.findall(r'(?:from\s*|import\s*(?:\(\s*)?)[\'\"](\.[^\'\"]+)[\'\"]', path.read_text(encoding="utf-8")):

        javascript_dependencies((path.parent / reference).resolve(), visited)

    return visited


def select_checks(paths, full=False):

    all_tests = {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").glob("*test.mjs")} | {path.relative_to(ROOT).as_posix() for path in (ROOT / "tests").glob("test_*.py")}
    selected = set()
    syntax = set()
    browser = False

    for name in paths:

        path = Path(name.replace("\\", "/"))
        relative = path.resolve().relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix().removeprefix("./")
        absolute = (ROOT / relative).resolve()

        if relative.endswith(".md"): continue

        if relative.endswith(".js"): syntax.add(relative)

        if relative in all_tests:

            selected.add(relative)
            continue

        if relative in PYTHON_CONTRACTS:

            selected.update(PYTHON_CONTRACTS[relative])
            continue

        if relative in UI_CONTRACTS:

            selected.update(UI_CONTRACTS[relative])
            browser = True
            continue

        if relative.startswith("static/") and relative.endswith(".js"):

            matched = {test for test in all_tests if test.endswith(".mjs") and absolute in javascript_dependencies(ROOT / test)}

            if matched:

                selected.update(matched)
                browser = browser or relative in {"static/feature-editor.js", "static/vertex-editor.js", "static/application-menu.js", "static/selection-properties.js", "static/draggable-window.js"}
                continue

        full = True

    if full:

        selected = all_tests
        syntax = {path.relative_to(ROOT).as_posix() for path in (ROOT / "static").glob("*.js")}

    return sorted(selected), sorted(syntax), browser


def main():

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="*", help="Changed paths relative to the project root; quote paths with spaces.")
    parser.add_argument("--all", action="store_true", help="Run all available tests and syntax checks.")
    parser.add_argument("--list", action="store_true", help="Print selection without executing checks.")
    parser.add_argument("--require-javascript", action="store_true", help="Fail if selected JavaScript checks cannot run.")
    arguments = parser.parse_args()

    if not arguments.paths and not arguments.all: parser.error("Provide changed paths or --all; no implicit Git diff is assumed.")

    tests, syntax, browser = select_checks(arguments.paths, arguments.all)
    javascript = [path for path in tests if path.endswith(".mjs")]
    python = [path for path in tests if path.endswith(".py")]
    node = shutil.which("node")
    missing_javascript = not node and bool(syntax or javascript)
    commands = [[node, "--check", path] for path in syntax] if node else []

    if javascript and node: commands.append([node, "--test", *javascript])

    if python: commands.append([sys.executable, "-B", "-m", "unittest", *["tests/" + Path(path).name for path in python], "-v"])

    print("Selected test files:", ", ".join(tests) or "none (documentation/style-only)", flush=True)

    if browser: print("UI boundary: verify the affected interaction in the built-in browser.", flush=True)

    if missing_javascript:

        print("SKIPPED: JavaScript tests and syntax checks need Node.js; they were not verified. Run the Python checks and test affected behavior in a browser.", flush=True)

    for command in commands:

        print(subprocess.list2cmdline(command), flush=True)

        if not arguments.list: subprocess.run(command, cwd=ROOT, check=True)

    if missing_javascript and arguments.require_javascript: sys.exit(1)


if __name__ == "__main__": main()
