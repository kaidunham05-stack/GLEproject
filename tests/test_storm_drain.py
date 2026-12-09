"""
Check storm drain sizing by Manning's equation against hand calculations.

Full-flow capacity in US units is Q = (0.463 / n) D^(8/3) S^(1/2) with D in feet and
Q in ft³/s; the tests compare the SI implementation with that classic form.
"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aerial_viewer.culvert.design import design_rational
from aerial_viewer.culvert.reference import load_reference_tables
from aerial_viewer.culvert.storm_drain import full_flow, minimum_slope, partial_flow, required_diameter, size_storm_drain
from aerial_viewer.culvert.units import CUBIC_METERS_PER_CUBIC_FOOT, METERS_PER_FOOT, DisplayUnits


PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = load_reference_tables(PROJECT_ROOT / "reference")
CFS = CUBIC_METERS_PER_CUBIC_FOOT
INCH = 0.0254


def us_capacity(diameter_ft, n, slope):

    return 0.463 / n * diameter_ft ** (8 / 3) * slope ** 0.5


class ManningTests(unittest.TestCase):
    """
    Full flow, required diameter, partial flow and minimum slope.
    """

    def test_full_flow_matches_the_us_formula(self):

        capacity, velocity = full_flow(18 * INCH, 0.013, 0.005)

        self.assertAlmostEqual(capacity / CFS, us_capacity(1.5, 0.013, 0.005), delta=0.01)
        self.assertAlmostEqual(velocity / METERS_PER_FOOT, capacity / CFS / (3.14159265 * 1.5 ** 2 / 4), delta=0.01)

    def test_required_diameter_inverts_full_flow(self):

        capacity, _ = full_flow(24 * INCH, 0.013, 0.01)

        self.assertAlmostEqual(required_diameter(capacity, 0.013, 0.01) / INCH, 24, places=6)

    def test_half_full_pipe_carries_half_the_full_flow(self):

        capacity, velocity = full_flow(18 * INCH, 0.013, 0.005)
        depth, half_velocity = partial_flow(18 * INCH, 0.013, 0.005, capacity / 2)

        self.assertAlmostEqual(depth / (18 * INCH), 0.5, places=6)
        self.assertAlmostEqual(half_velocity, velocity, places=6)

    def test_flow_above_gravity_capacity_has_no_normal_depth(self):

        capacity, _ = full_flow(12 * INCH, 0.013, 0.005)

        self.assertIsNone(partial_flow(12 * INCH, 0.013, 0.005, capacity * 1.2))

    def test_minimum_slope_matches_wisdot_table(self):

        # WisDOT FDM 13-25-35.6.1: 12 in. concrete at 3.0 ft/s needs 0.0044.
        self.assertAlmostEqual(minimum_slope(12 * INCH, 0.013, 3 * METERS_PER_FOOT), 0.0044, delta=0.0001)


class SizingTests(unittest.TestCase):
    """
    Size selection follows the criteria table and reports why smaller pipes fail.
    """

    def setUp(self):

        self.units = DisplayUnits("US")
        self.criteria = REFERENCE.storm_drain_role("Trunk lateral")

    def test_smallest_pipe_that_meets_the_criteria(self):

        # 10 ft³/s at 1%: D = (Q n / (0.463 S^½))^(3/8) = 1.473 ft = 17.7 in, so 15 in. is too small
        # and 18 in. (full capacity 10.5 ft³/s) carries it about 0.77 full.
        result = size_storm_drain({"material": "RCP", "slope": 0.01}, 10 * CFS, [], self.units, self.criteria, REFERENCE.pipe_sizes)

        self.assertAlmostEqual(result["requiredDiameterIn"], 17.67, delta=0.05)
        self.assertEqual(result["selected"]["diameterIn"], 18)
        self.assertTrue(result["selected"]["passes"])
        self.assertLess(result["selected"]["depthRatio"], 0.8)
        self.assertIn("full-flow capacity is less than the design flow", next(row for row in result["rows"] if row["diameterIn"] == 15)["reasons"])
        self.assertIn("below the 15 in. minimum for a trunk lateral", result["rows"][0]["reasons"])

    def test_minimum_diameter_governs_small_flows(self):

        result = size_storm_drain({"material": "RCP", "slope": 0.01}, 0.5 * CFS, [], self.units, REFERENCE.storm_drain_role("Trunk line"), REFERENCE.pipe_sizes)

        self.assertEqual(result["selected"]["diameterIn"], 24)

    def test_flat_pipe_warns_about_low_velocity(self):

        result = size_storm_drain({"material": "RCP", "slope": 0.0006, "diameter": 24}, 2 * CFS, [], self.units, self.criteria, REFERENCE.pipe_sizes)

        self.assertFalse(result["selected"]["passes"])
        self.assertTrue(any("velocity" in text for text in result["warnings"]))

    def test_check_storm_surcharge_is_reported(self):

        result = size_storm_drain({"material": "RCP", "slope": 0.01}, 10 * CFS, [(25, 30 * CFS)], self.units, self.criteria, REFERENCE.pipe_sizes)

        self.assertIn("surcharges", result["checks"][0]["status"])
        self.assertTrue(any("25-year" in text for text in result["warnings"]))

    def test_missing_slope_is_explained(self):

        with self.assertRaises(ValueError):

            size_storm_drain({"material": "RCP"}, 1 * CFS, [], self.units, self.criteria, REFERENCE.pipe_sizes)


class DesignTests(unittest.TestCase):
    """
    The design result carries the storm drain instead of the culvert when chosen.
    """

    def test_storm_drain_design_and_report(self):

        inputs = {
            "project": {"name": "PipeTest", "unitSystem": "US", "roadType": "Local road"},
            "watershed": {"source": "manual", "area": 5},
            "landCover": [{"key": "Roofs", "label": "Roofs", "c": 0.85, "percent": 100}],
            "storm": {"returnPeriod": 10, "intensityOverride": 4.0, "intensityOverrideReason": "test"},
            "flowPath": {"overrideMinutes": 10, "overrideReason": "test"},
            "structure": "stormDrain",
            "stormDrain": {"role": "Trunk lateral", "material": "RCP", "slope": 0.008},
        }
        design = design_rational(inputs, None, REFERENCE)

        self.assertIsNone(design["culvert"])
        self.assertEqual(design["structure"], "stormDrain")
        self.assertTrue(design["stormDrain"]["selected"]["passes"])

        from aerial_viewer.culvert.report import build_report

        with TemporaryDirectory() as folder:

            written = build_report(design, Path(folder))
            results = written["csv"].read_text(encoding="utf-8").splitlines()

        self.assertIn("structure", results[0])
        self.assertIn("Storm drain", results[1])


if __name__ == "__main__":

    unittest.main()
