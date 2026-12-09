"""
Check DEM sampling, culvert elevations from LiDAR and the DNR elevation download.

The DEMs are small synthetic GeoTIFFs in EPSG:7599 (feet), shaped like the WI DNR
``exportImage`` output (float32, -9999 for no data), so the expected values can be
worked out by hand.
"""

from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
import unittest
from urllib.parse import parse_qs

import numpy as np
import rasterio
from rasterio.transform import from_bounds, from_origin

from aerial_viewer.culvert.design import design_rational
from aerial_viewer.culvert.dnr_elevation import fetch_elevation, request_box
from aerial_viewer.culvert.elevation import ElevationModel, culvert_elevations, suggest_culvert
from aerial_viewer.culvert.reference import load_reference_tables
from aerial_viewer.culvert.units import METERS_PER_FOOT


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = load_reference_tables(PROJECT_ROOT / "reference")
US_SURVEY_FOOT = 1200 / 3937
WEST, NORTH = 820000.0, 484000.0
CELL = 2.0
SIZE = 200


def plane(rows, columns):
    """
    Ground falling 1 ft per 100 ft eastward from 900 ft, sampled at pixel centres.
    """

    x = WEST + (np.arange(columns) + 0.5) * CELL

    return np.tile(900.0 - 0.01 * (x - WEST), (rows, 1)).astype(np.float32)


def write_dem(path, values, west=WEST, north=NORTH, cell=CELL, sidecar=None):

    profile = {"driver": "GTiff", "width": values.shape[1], "height": values.shape[0], "count": 1, "dtype": "float32", "crs": "EPSG:7599", "transform": from_origin(west, north, cell, cell), "nodata": -9999.0}

    with rasterio.open(path, "w", **profile) as dataset:

        dataset.write(values, 1)

    if sidecar: path.with_suffix(".json").write_text(json.dumps(sidecar), encoding="utf-8")


class ElevationModelTests(unittest.TestCase):
    """
    Bilinear sampling, profiles and drainage-area statistics in metres.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        write_dem(self.folder / "plane.tif", plane(SIZE, SIZE), sidecar={"verticalUnits": "US survey foot", "verticalDatum": "NAVD88", "source": "test DEM"})
        self.model = ElevationModel([self.folder])

    def test_bilinear_sample_on_a_plane_is_exact(self):

        elevations = self.model.sample([[WEST + 100, NORTH - 100], [WEST + 250.5, NORTH - 30]], "EPSG:7599")

        self.assertAlmostEqual(elevations[0] / US_SURVEY_FOOT, 899.0, places=3)
        self.assertAlmostEqual(elevations[1] / US_SURVEY_FOOT, 897.495, places=3)

    def test_points_outside_the_dem_have_no_elevation(self):

        self.assertEqual(self.model.sample([[WEST - 50, NORTH - 50]], "EPSG:7599"), [None])

    def test_sampling_works_from_another_map_crs(self):

        from rasterio.warp import transform

        xs, ys = transform("EPSG:7599", "EPSG:3857", [WEST + 100], [NORTH - 100])
        elevation = self.model.sample([[xs[0], ys[0]]], "EPSG:3857")[0]

        self.assertAlmostEqual(elevation / US_SURVEY_FOOT, 899.0, places=2)

    def test_drainage_area_relief(self):

        square = [[WEST + 20, NORTH - 20], [WEST + 220, NORTH - 20], [WEST + 220, NORTH - 220], [WEST + 20, NORTH - 220]]
        statistics = self.model.polygon_statistics(square, "EPSG:7599")

        self.assertAlmostEqual(statistics["max"] / US_SURVEY_FOOT, 899.8, delta=0.05)
        self.assertAlmostEqual(statistics["min"] / US_SURVEY_FOOT, 897.8, delta=0.05)
        self.assertEqual(statistics["datum"], "NAVD88")

    def test_vertical_units_default_to_the_crs_units_without_a_sidecar(self):

        write_dem(self.folder / "bare.tif", plane(10, 10), west=WEST + 1000)
        model = ElevationModel([self.folder])
        tile = next(tile for tile in model.tiles if tile.path.name == "bare.tif")

        self.assertAlmostEqual(tile.to_meters, US_SURVEY_FOOT)


class CulvertElevationTests(unittest.TestCase):
    """
    Length, slope, inverts and road crest for a culvert drawn across an embankment.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        folder = Path(self.temporary.name)
        values = plane(SIZE, SIZE)
        # A road embankment 10 ft high running north–south between x = 180 and 220 ft.
        values[:, 90:110] += 10.0
        write_dem(folder / "road.tif", values)
        self.model = ElevationModel([folder])

    def test_culvert_across_the_road(self):

        inlet = [WEST + 100, NORTH - 200]
        outlet = [WEST + 300, NORTH - 200]
        result = culvert_elevations(self.model, inlet, outlet, "EPSG:7599")

        self.assertAlmostEqual(result["length"], 200 * US_SURVEY_FOOT, places=6)
        self.assertAlmostEqual(result["inletGround"] / US_SURVEY_FOOT, 899.0, places=2)
        self.assertAlmostEqual(result["outletGround"] / US_SURVEY_FOOT, 897.0, places=2)
        self.assertAlmostEqual(result["slope"], 0.01, places=4)
        self.assertAlmostEqual(result["roadCrest"] / US_SURVEY_FOOT, 908.1, delta=0.2)
        self.assertEqual(result["warnings"], [])

    def test_drawing_the_culvert_backwards_is_flagged(self):

        result = culvert_elevations(self.model, [WEST + 300, NORTH - 200], [WEST + 100, NORTH - 200], "EPSG:7599")

        self.assertTrue(any("inlet (upstream)" in text for text in result["warnings"]))

    def test_ends_outside_the_dem_are_refused(self):

        with self.assertRaises(ValueError):

            culvert_elevations(self.model, [WEST - 100, NORTH - 200], [WEST + 300, NORTH - 200], "EPSG:7599")


class SuggestionTests(unittest.TestCase):
    """
    The suggested culvert starts at the drainage area's lowest ground and points downhill out of it.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        folder = Path(self.temporary.name)
        write_dem(folder / "plane.tif", plane(SIZE, SIZE))
        self.model = ElevationModel([folder])
        # Ground falls eastward, so water leaves this square through its east side.
        self.square = [[WEST + 50, NORTH - 50], [WEST + 200, NORTH - 50], [WEST + 200, NORTH - 200], [WEST + 50, NORTH - 200]]

    def test_inlet_at_lowest_ground_and_outlet_downhill_outside(self):

        result = suggest_culvert(self.model, self.square, "EPSG:7599")

        self.assertGreater(result["inlet"][0], WEST + 195)
        self.assertGreater(result["outlet"][0], result["inlet"][0] + 60)
        self.assertAlmostEqual(result["lowGround"] / US_SURVEY_FOOT, 898.0, delta=0.05)

    def test_without_elevation_the_suggestion_explains(self):

        with TemporaryDirectory() as empty, self.assertRaises(ValueError):

            suggest_culvert(ElevationModel([empty]), self.square, "EPSG:7599")


def fake_service(calls):
    """
    Stand-in for the DNR exportImage request: a plane DEM of the requested size.
    """

    def fetch(parameters):

        calls.append(parameters)
        width, height = (int(value) for value in parameters["size"].split(","))
        west, south, east, north = (float(value) for value in parameters["bbox"].split(","))
        values = np.full((height, width), 905.0, dtype=np.float32)
        values[0, 0] = -9999.0
        buffer = BytesIO()
        profile = {"driver": "GTiff", "width": width, "height": height, "count": 1, "dtype": "float32", "crs": "EPSG:7599", "transform": from_bounds(west, south, east, north, width, height), "nodata": -9999.0}

        with rasterio.MemoryFile() as memory:

            with memory.open(**profile) as dataset:

                dataset.write(values, 1)

            buffer.write(memory.read())

        return buffer.getvalue()

    return fetch


class DnrDownloadTests(unittest.TestCase):
    """
    The request is in EPSG:7599 at about 1 m cells and the saved tile has its sidecar.
    """

    def test_request_box_uses_dem_resolution_and_caps_size(self):

        box, width, height = request_box([WEST, NORTH - 500, WEST + 1000, NORTH], "EPSG:7599")

        self.assertEqual((width, height), (305, 153))
        self.assertLess(box[0] - WEST, 1e-6)

        _, width, height = request_box([WEST, NORTH - 100000, WEST + 100000, NORTH], "EPSG:7599")

        self.assertLessEqual(max(width, height), 4000)

    def test_download_saves_a_readable_tile(self):

        calls = []

        with TemporaryDirectory() as folder:

            name = fetch_elevation(folder, [WEST, NORTH - 300, WEST + 300, NORTH], "EPSG:7599", fetch=fake_service(calls))
            model = ElevationModel([Path(folder) / "data" / "elevation"])
            elevation = model.sample([[WEST + 150, NORTH - 150]], "EPSG:7599")[0]
            sidecar = json.loads((Path(folder) / "data" / "elevation" / name).with_suffix(".json").read_text())

        self.assertEqual(calls[0]["imageSR"], 7599)
        self.assertEqual(calls[0]["f"], "image")
        self.assertAlmostEqual(elevation / US_SURVEY_FOOT, 905.0, places=3)
        self.assertEqual(sidecar["verticalDatum"], "NAVD88")
        self.assertEqual(model.tiles[0].datum, "NAVD88")

    def test_service_without_lidar_is_reported(self):

        def empty(parameters):

            width, height = (int(value) for value in parameters["size"].split(","))
            profile = {"driver": "GTiff", "width": width, "height": height, "count": 1, "dtype": "float32", "transform": from_origin(0, 0, 1, 1)}

            with rasterio.MemoryFile() as memory:

                with memory.open(**profile) as dataset:

                    dataset.write(np.full((height, width), -9999.0, dtype=np.float32), 1)

                return memory.read()

        with TemporaryDirectory() as folder, self.assertRaises(ValueError):

            fetch_elevation(folder, [WEST, NORTH - 100, WEST + 100, NORTH], "EPSG:7599", fetch=empty)


class ElevationApiTests(unittest.TestCase):
    """
    The culvert endpoint downloads elevation when needed and returns display-unit values.
    """

    def setUp(self):

        from aerial_viewer.web import create_app

        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        (root / "images").mkdir()
        self.project = root / "project"
        self.project.mkdir()
        self.app = create_app(root / "images", root / "catalog.sqlite3", root / "settings.json", root / "documents.sqlite3")
        self.client = self.app.test_client()

    def test_culvert_elevations_download_then_fill(self):

        calls = []
        real_fetch = fetch_elevation
        patched = lambda folder, extent, crs: real_fetch(folder, extent, crs, fetch=fake_service(calls))

        with mock.patch("aerial_viewer.culvert_routes.fetch_elevation", patched):

            response = self.client.post("/api/culvert/elevation/culvert", json={"folder": str(self.project), "inlet": [WEST + 10, NORTH - 10], "outlet": [WEST + 60, NORTH - 10], "crs": "EPSG:7599", "unitSystem": "US", "download": True})

        result = response.get_json()

        self.assertEqual(response.status_code, 200, result)
        self.assertEqual(len(calls), 1)
        self.assertAlmostEqual(result["inletInvert"], 905.0 * US_SURVEY_FOOT / METERS_PER_FOOT, places=2)
        self.assertAlmostEqual(result["length"], 50 * US_SURVEY_FOOT / METERS_PER_FOOT, places=3)
        self.assertIn("NAVD88", result["source"])
        self.assertTrue((self.project / "data" / "elevation" / result["downloaded"]).is_file())

        sample = self.client.post("/api/culvert/elevation/sample", json={"folder": str(self.project), "points": [[WEST + 30, NORTH - 10]], "crs": "EPSG:7599", "unitSystem": "US"}).get_json()

        self.assertAlmostEqual(sample["elevations"][0], 905.0 * US_SURVEY_FOOT / METERS_PER_FOOT, places=2)

    def test_suggestion_downloads_for_the_drainage_area(self):

        calls = []
        real_fetch = fetch_elevation
        patched = lambda folder, extent, crs: real_fetch(folder, extent, crs, fetch=fake_service(calls))
        watershed = {"polygon": [[WEST + 50, NORTH - 50], [WEST + 200, NORTH - 50], [WEST + 200, NORTH - 200], [WEST + 50, NORTH - 200]], "crs": "EPSG:7599"}

        with mock.patch("aerial_viewer.culvert_routes.fetch_elevation", patched):

            response = self.client.post("/api/culvert/elevation/suggest", json={"folder": str(self.project), "inputs": {"watershed": watershed}, "unitSystem": "US", "download": True})

        result = response.get_json()

        self.assertEqual(response.status_code, 200, result)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["crs"], "EPSG:7599")
        self.assertTrue(result["notes"])

    def test_suggestion_needs_a_drainage_area(self):

        response = self.client.post("/api/culvert/elevation/suggest", json={"folder": str(self.project), "inputs": {}})

        self.assertEqual(response.status_code, 400)
        self.assertIn("Trace the drainage area", response.get_json()["error"])

    def test_without_elevation_and_without_download_explains_what_to_do(self):

        response = self.client.post("/api/culvert/elevation/culvert", json={"folder": str(self.project), "inlet": [WEST + 10, NORTH - 10], "outlet": [WEST + 60, NORTH - 10], "crs": "EPSG:7599"})

        self.assertEqual(response.status_code, 400)
        self.assertIn("Download elevation", response.get_json()["error"])


class DesignElevationTests(unittest.TestCase):
    """
    The design result carries the drainage area's relief from the DEM.
    """

    def test_watershed_relief_in_display_units(self):

        with TemporaryDirectory() as folder:

            write_dem(Path(folder) / "plane.tif", plane(SIZE, SIZE))
            model = ElevationModel([folder])
            inputs = {
                "project": {"unitSystem": "US", "roadType": "Local road"},
                "watershed": {"source": "measured", "polygon": [[WEST + 20, NORTH - 20], [WEST + 220, NORTH - 20], [WEST + 220, NORTH - 220], [WEST + 20, NORTH - 220]], "crs": "EPSG:7599"},
                "landCover": [{"key": "Roofs", "c": 0.85, "percent": 100}],
                "storm": {"returnPeriod": 25, "intensityOverride": 4.0, "intensityOverrideReason": "test"},
                "flowPath": {"overrideMinutes": 10, "overrideReason": "test"},
            }
            relief = design_rational(inputs, None, REFERENCE, None, model)["watershed"]["elevation"]

        self.assertAlmostEqual(relief["relief"], 2.0 * US_SURVEY_FOOT / METERS_PER_FOOT, delta=0.05)


if __name__ == "__main__":

    unittest.main()
