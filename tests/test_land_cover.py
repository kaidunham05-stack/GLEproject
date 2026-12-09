"""
Check land cover recognition, editing and composite curve numbers.

Recognition is tested on small synthetic 4-band images whose surfaces have the
spectral signatures of the Dane County RGBN orthoimagery.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np
import rasterio
from rasterio.transform import from_origin

from aerial_viewer.culvert.design import design_rational
from aerial_viewer.culvert.landcover import LandCoverGrid, apply_recognition, composite_curve_number, drainage_grid, paint, pick, polygons, recognize, replace, summarize
from aerial_viewer.culvert.reference import load_reference_tables


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = load_reference_tables(PROJECT_ROOT / "reference")
SAMPLE_RAINFALL = PROJECT_ROOT / "sample-project" / "data" / "rainfall" / "synthetic_idf.csv"
METERS_PER_FOOT = 0.3048
# Typical 8-bit red, green, blue and near-infrared values measured on the 2024 Dane County imagery.
LAWN = (95, 105, 80, 190)
PAVEMENT = (170, 172, 168, 165)
WATER = (8, 20, 24, 3)


def synthetic_bands(height, width, regions):
    """
    Bands filled with pavement, then each ``(rows, columns, pixel)`` region painted over it.
    """

    bands = {name: np.full((height, width), value, dtype=np.float32) for name, value in zip(("red", "green", "blue", "nir"), PAVEMENT)}

    for rows, columns, pixel in regions:

        for name, value in zip(("red", "green", "blue", "nir"), pixel):

            bands[name][rows, columns] = value

    return bands


def square(size):

    return [[0, 0], [size, 0], [size, size], [0, size]]


class RecognitionTests(unittest.TestCase):
    """
    Vegetation, water and pavement are told apart; small specks are absorbed.
    """

    def test_lawn_pavement_and_water_are_recognized(self):

        grid = drainage_grid(square(200), METERS_PER_FOOT)
        height, width = grid.codes.shape
        half = width // 2
        bands = synthetic_bands(height, width, [(slice(None), slice(0, half), LAWN), (slice(0, height // 2), slice(half, None), WATER)])
        cell_meters = grid.cell * METERS_PER_FOOT
        classes, warnings = recognize(bands, grid.inside, cell_meters)

        self.assertEqual(warnings, [])
        self.assertEqual(classes[height // 2, half // 2], 2)
        self.assertEqual(classes[height - 2, width - 2], 1)

        # The water patch is about a third of an acre, below the one-acre minimum, so it is not called water.
        self.assertEqual(classes[2, width - 2], 1)

    def test_large_dark_area_is_water_and_needs_a_land_cover(self):

        grid = drainage_grid(square(600), METERS_PER_FOOT)
        height, width = grid.codes.shape
        bands = synthetic_bands(height, width, [(slice(0, height // 2), slice(None), WATER)])
        classes, _ = recognize(bands, grid.inside, grid.cell * METERS_PER_FOOT)
        apply_recognition(grid, classes, REFERENCE.recognition_defaults())
        summary = summarize(grid, REFERENCE, "B", METERS_PER_FOOT)

        self.assertIn("", grid.names)
        self.assertIsNone(summary["compositeCN"])
        self.assertTrue(any(text.startswith("Unassigned") for text in summary["missing"]))

    def test_without_near_infrared_only_grass_is_separated(self):

        grid = drainage_grid(square(100), METERS_PER_FOOT)
        bands = synthetic_bands(*grid.codes.shape, [])
        bands["nir"] = None
        _, warnings = recognize(bands, grid.inside, grid.cell * METERS_PER_FOOT)

        self.assertTrue(any("near-infrared" in text for text in warnings))

    def test_cells_without_imagery_are_left_unassigned(self):

        grid = drainage_grid(square(200), METERS_PER_FOOT)
        bands = synthetic_bands(*grid.codes.shape, [])
        bands["red"][:, :10] = np.nan
        classes, warnings = recognize(bands, grid.inside, grid.cell * METERS_PER_FOOT)

        self.assertEqual(classes[5, 2], 0)
        self.assertTrue(any("no imagery" in text for text in warnings))


class EditingTests(unittest.TestCase):
    """
    Painting, clicking and renaming keep land cover inside the drainage area without overlaps.
    """

    def setUp(self):

        self.grid = drainage_grid(square(100), 1.0)
        self.grid.codes[self.grid.inside] = self.grid.code_for("Lawns, heavy soil: average, 2-7%")
        self.grid.compact()

    def test_painted_polygon_is_trimmed_to_the_drainage_area(self):

        result = paint(self.grid, [[50, 50], [150, 50], [150, 150], [50, 150]], "Roofs")
        summary = summarize(self.grid, REFERENCE, "B", 1.0)
        roofs = next(row for row in summary["rows"] if row["landCover"] == "Roofs")

        self.assertGreater(result["trimmed"], 0)
        self.assertAlmostEqual(roofs["percent"], 25, delta=2)
        self.assertAlmostEqual(sum(row["percent"] for row in summary["rows"]), 100)

    def test_newer_polygon_replaces_the_older_one_where_they_overlap(self):

        paint(self.grid, [[0, 0], [60, 0], [60, 100], [0, 100]], "Roofs")
        paint(self.grid, [[40, 0], [100, 0], [100, 100], [40, 100]], "Pavement, asphalt")
        shares = {row["landCover"]: row["percent"] for row in summarize(self.grid, REFERENCE, "B", 1.0)["rows"]}

        self.assertEqual(set(shares), {"Roofs", "Pavement, asphalt"})
        self.assertAlmostEqual(shares["Roofs"], 40, delta=2)

    def test_clicking_a_patch_changes_only_that_patch(self):

        paint(self.grid, [[5, 5], [25, 5], [25, 25], [5, 25]], "Roofs")
        paint(self.grid, [[70, 70], [90, 70], [90, 90], [70, 90]], "Roofs")
        pick(self.grid, [15, 15], "Pavement, concrete")
        names = {row["landCover"] for row in summarize(self.grid, REFERENCE, "B", 1.0)["rows"]}

        self.assertEqual(names, {"Lawns, heavy soil: average, 2-7%", "Roofs", "Pavement, concrete"})

        with self.assertRaises(ValueError):

            pick(self.grid, [500, 500], "Roofs")

    def test_rename_changes_a_land_cover_everywhere(self):

        replace(self.grid, "Lawns, heavy soil: average, 2-7%", "Rural, wooded: loam soil")

        self.assertEqual(self.grid.names, ["Rural, wooded: loam soil"])

    def test_encoded_grid_round_trips(self):

        paint(self.grid, [[5, 5], [25, 5], [25, 25], [5, 25]], "Roofs")
        restored = LandCoverGrid.decode(self.grid.encode())

        self.assertEqual(restored.names, self.grid.names)
        self.assertTrue(np.array_equal(restored.codes, self.grid.codes))
        self.assertEqual(restored.transform, self.grid.transform)

        with self.assertRaises(ValueError):

            LandCoverGrid.decode({"shape": [2, 2], "cell": 1, "origin": [0, 0], "names": [], "codes": "not base64!"})

    def test_polygons_have_one_color_per_land_cover(self):

        paint(self.grid, [[5, 5], [25, 5], [25, 25], [5, 25]], "Roofs")
        traced = polygons(self.grid)
        colors = {polygon["landCover"]: polygon["color"] for polygon in traced}

        self.assertEqual(len(traced), 2)
        self.assertNotEqual(colors["Roofs"], colors["Lawns, heavy soil: average, 2-7%"])


class CurveNumberTests(unittest.TestCase):
    """
    Composite CN by hand, and CN values from the cited TR-55 table.
    """

    def test_composite_curve_number_is_area_weighted(self):

        # 40% impervious (98) and 60% open space in good condition, soil group B (61).
        self.assertAlmostEqual(composite_curve_number([(98, 40), (61, 60)]), 75.8)

    def test_reference_curve_numbers_follow_tr55(self):

        self.assertEqual(REFERENCE.curve_number("Roofs", "D")["cn"], 98)
        self.assertEqual(REFERENCE.curve_number("Rural, wooded: loam soil", "B")["cn"], 55)
        self.assertEqual(REFERENCE.curve_number("Lawns, heavy soil: average, 2-7%", "C")["cn"], 74)
        self.assertIsNone(REFERENCE.curve_number("Playgrounds", "B"))
        self.assertIsNone(REFERENCE.curve_number("Roofs", "E"))

    def test_every_curve_number_row_matches_a_runoff_coefficient_row(self):

        coefficients = {entry["land_cover"] for entry in REFERENCE.runoff_coefficients}

        for entry in REFERENCE.curve_numbers:

            self.assertIn(entry["land_cover"], coefficients)

        for land_cover in REFERENCE.recognition_defaults().values():

            if land_cover: self.assertIn(land_cover, coefficients)

    def test_design_reports_composite_cn_for_the_soil_group(self):

        inputs = {
            "project": {"unitSystem": "US", "roadType": "Local road"},
            "watershed": {"source": "manual", "area": 10, "hsg": "B"},
            "landCover": [{"key": "Roofs", "c": 0.85, "percent": 40}, {"key": "Lawns, heavy soil: average, 2-7%", "c": 0.2, "percent": 60}],
            "storm": {"returnPeriod": 25, "intensityOverride": 4.0, "intensityOverrideReason": "test"},
            "flowPath": {"overrideMinutes": 10, "overrideReason": "test"},
        }
        design = design_rational(inputs, None, REFERENCE)

        self.assertAlmostEqual(design["landCover"]["CN"], 75.8)
        self.assertEqual(design["landCover"]["rows"][0]["cn"], 98)

        inputs["watershed"]["hsg"] = None
        without_group = design_rational(inputs, None, REFERENCE)

        self.assertIsNone(without_group["landCover"]["CN"])
        self.assertTrue(without_group["landCover"]["cnMissing"])


class LandCoverApiTests(unittest.TestCase):
    """
    The endpoint reads a 4-band image, recognizes land cover and applies edits statelessly.
    """

    def setUp(self):

        from aerial_viewer.web import create_app

        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        images = root / "images"
        images.mkdir()
        size = 400
        pixels = np.zeros((4, size, size), dtype=np.uint8)

        for band, (lawn, pavement) in enumerate(zip(LAWN, PAVEMENT)):

            pixels[band, :, : size // 2] = lawn
            pixels[band, :, size // 2:] = pavement

        profile = {"driver": "GTiff", "width": size, "height": size, "count": 4, "dtype": "uint8", "crs": "EPSG:7599", "transform": from_origin(820000, 484000, 0.5, 0.5), "photometric": "RGB", "alpha": "UNSPECIFIED"}

        with rasterio.open(images / "site.tif", "w", **profile) as image:

            image.write(pixels)

        self.app = create_app(images, root / "catalog.sqlite3", root / "settings.json", root / "documents.sqlite3")
        self.app.config["IMAGE_CATALOG"].scan()
        self.client = self.app.test_client()
        self.drainage = {"polygon": [[820010, 483810], [820190, 483810], [820190, 483990], [820010, 483990]], "crs": "EPSG:7599"}

    def post(self, **payload):

        response = self.client.post("/api/culvert/landcover", json={"drainage": self.drainage, "hsg": "B", **payload})

        return response.status_code, response.get_json()

    def test_recognize_then_paint_then_rename(self):

        status, result = self.post(action="recognize")

        self.assertEqual(status, 200, result)

        shares = {row["landCover"]: row["percent"] for row in result["summary"]["rows"]}

        self.assertAlmostEqual(shares["Lawns, heavy soil: average, 2-7%"], 50, delta=3)
        self.assertAlmostEqual(shares["Pavement, asphalt"], 50, delta=3)
        self.assertAlmostEqual(result["summary"]["compositeCN"], (61 + 98) / 2, delta=1.5)

        status, painted = self.post(action="paint", state=result["state"], landCover="Roofs", ring=[[820150, 483900], [820250, 483900], [820250, 483950], [820150, 483950]])

        self.assertEqual(status, 200, painted)
        self.assertIn("trimmed", painted["messages"][0])

        status, renamed = self.post(action="replace", state=painted["state"], previous="Roofs", landCover="Pavement, concrete")

        self.assertEqual(status, 200, renamed)
        self.assertIn("Pavement, concrete", {row["landCover"] for row in renamed["summary"]["rows"]})

    def test_edits_for_another_drainage_area_are_refused(self):

        _, result = self.post(action="recognize")
        self.drainage = {**self.drainage, "polygon": [[820010, 483810], [820100, 483810], [820100, 483990]]}
        status, refused = self.post(action="pick", state=result["state"], landCover="Roofs", point=[820050, 483900])

        self.assertEqual(status, 400)
        self.assertIn("changed", refused["error"])


if __name__ == "__main__":

    unittest.main()
