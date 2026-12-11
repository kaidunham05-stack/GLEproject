"""
Check Rational Method, Tc and IDF calculations against hand-computed examples.
"""

from math import exp, log
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aerial_viewer.culvert.design import design_rational
from aerial_viewer.culvert.geometry import polygon_area_m2
from aerial_viewer.culvert.hydraulics import Barrel, analyze_culvert, channel_normal_depth
from aerial_viewer.culvert.noaa import fetch_rainfall
from aerial_viewer.culvert.rainfall import UnitsRequired, parse_idf_text, read_idf_file
from aerial_viewer.culvert.rational import composite_runoff_coefficient, parse_land_cover, rational_peak_flow, us_unit_factor
from aerial_viewer.culvert.reference import load_reference_tables
from aerial_viewer.culvert.sizing import size_culvert
from aerial_viewer.culvert.time_of_concentration import channel_flow, shallow_concentrated_flow, sheet_flow, time_of_concentration
from aerial_viewer.culvert.units import DisplayUnits, METERS_PER_FOOT, MILLIMETERS_PER_INCH, SQUARE_METERS_PER_ACRE


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RAINFALL = PROJECT_ROOT / "sample-project" / "data" / "rainfall" / "synthetic_idf.csv"
REFERENCE = load_reference_tables(PROJECT_ROOT / "reference")
TIDY_TABLE = """duration_min,return_period_yr,intensity_in_per_hr
5,10,6.0
15,10,4.0
30,10,2.8
60,10,1.8
5,2,4.0
60,2,1.2
1440,2,0.12
"""
NOAA_TABLE = """Point precipitation frequency estimates (inches/hour)
NOAA Atlas 14 Volume 8 Version 2
Data type: Precipitation intensity
Time series type: Partial duration

PRECIPITATION FREQUENCY ESTIMATES
by duration for ARI (years):, 1,2,5,10,25,50,100,200,500,1000
5-min:, 3.70,4.40,5.50,6.40,7.70,8.70,9.70,10.7,12.1,13.1
10-min:, 2.70,3.20,4.00,4.70,5.60,6.30,7.10,7.80,8.80,9.60
15-min:, 2.20,2.60,3.30,3.80,4.60,5.20,5.80,6.40,7.20,7.80
30-min:, 1.50,1.80,2.20,2.60,3.20,3.60,4.00,4.50,5.10,5.50
60-min:, 0.95,1.10,1.40,1.70,2.10,2.40,2.70,3.00,3.50,3.80
2-hr:, 0.57,0.68,0.86,1.03,1.28,1.48,1.70,1.92,2.24,2.49
24-hr:, 0.10,0.12,0.15,0.17,0.21,0.24,0.27,0.31,0.36,0.40

Date/time (GMT):  Mon Jan 01 00:00:00 2026
"""


class TimeOfConcentrationTests(unittest.TestCase):
    """
    TR-55 segment travel times by hand in US units.
    """

    def test_sheet_flow_matches_tr55_equation(self):

        # Tt = 0.007 (0.24 × 100)^0.8 / (2.88^0.5 × 0.02^0.4) = 0.2507 h = 15.04 min
        travel = sheet_flow(100 * METERS_PER_FOOT, 0.02, 0.24, 2.88 * MILLIMETERS_PER_INCH)

        self.assertAlmostEqual(travel.minutes, 15.04, places=2)

    def test_shallow_concentrated_flow_unpaved(self):

        # V = 16.1345 × 0.03^0.5 = 2.7946 ft/s; Tt = 800 / 2.7946 / 60 = 4.771 min
        travel = shallow_concentrated_flow(800 * METERS_PER_FOOT, 0.03, "unpaved")

        self.assertAlmostEqual(travel.velocity / METERS_PER_FOOT, 2.7946, places=3)
        self.assertAlmostEqual(travel.minutes, 4.771, places=3)

    def test_channel_flow_uses_manning(self):

        # V = 0.8^(2/3) × 0.01^0.5 / 0.04 = 2.1544 m/s; Tt = 300 / 2.1544 / 60 = 2.321 min
        travel = channel_flow(300, 0.01, 0.04, 0.8)

        self.assertAlmostEqual(travel.velocity, 2.1544, places=3)
        self.assertAlmostEqual(travel.minutes, 2.321, places=3)

    def test_rational_minimum_and_override(self):

        short = time_of_concentration([{"type": "shallow", "length": 30, "slope": 0.05, "surface": "paved"}])

        self.assertTrue(short.minimum_applied)
        self.assertEqual(short.used_minutes, 5.0)

        with self.assertRaisesRegex(ValueError, "reason"):

            time_of_concentration([], override_minutes=12)

        overridden = time_of_concentration([], override_minutes=12, override_reason="Agency value")

        self.assertEqual(overridden.used_minutes, 12)
        self.assertTrue(overridden.overridden)

    def test_long_sheet_flow_warns(self):

        result = time_of_concentration([{"type": "sheet", "length": 60, "slope": 0.02, "n": 0.15}], 70)

        self.assertTrue(any("100 ft" in warning for warning in result.warnings))

    def test_exactly_100_ft_sheet_flow_does_not_warn(self):

        result = time_of_concentration([{"type": "sheet", "length": 100 * METERS_PER_FOOT, "slope": 0.02, "n": 0.15}], 70)

        self.assertEqual(result.warnings, [])


class RationalMethodTests(unittest.TestCase):
    """
    Q = Cf C i A, composite C and frequency factors.
    """

    def test_si_peak_flow(self):

        # Q = 0.5 × 100 mm/h × 2 ha / 360 = 0.2778 m³/s
        peak = rational_peak_flow(0.5, 100, 20000, 1.0)

        self.assertAlmostEqual(peak.Q_peak, 0.27778, places=4)

    def test_us_unit_factor(self):

        self.assertAlmostEqual(us_unit_factor(), 1.00833, places=4)

    def test_frequency_factor_and_cap(self):

        factors = [REFERENCE.frequency_factor(period)["cf"] for period in (2, 10, 25, 50, 100)]

        self.assertEqual(factors, [1.0, 1.0, 1.1, 1.2, 1.25])

        peak = rational_peak_flow(0.9, 100, 10000, 1.25)

        self.assertTrue(peak.capped)
        self.assertEqual(peak.CCf, 1.0)

    def test_composite_coefficient(self):

        entries = parse_land_cover([{"label": "Lawn", "c": 0.2, "percent": 60}, {"label": "Asphalt", "c": 0.83, "percent": 40}])

        self.assertAlmostEqual(composite_runoff_coefficient(entries), 0.452)

    def test_land_cover_must_close_to_100_percent(self):

        with self.assertRaisesRegex(ValueError, "add to 90.0%"):

            parse_land_cover([{"label": "Lawn", "c": 0.2, "percent": 90}])


class RainfallTests(unittest.TestCase):
    """
    IDF parsing, unit handling and log–log interpolation.
    """

    def test_tidy_table_log_log_interpolation(self):

        table = parse_idf_text(TIDY_TABLE, "tidy.csv")
        expected_in_hr = exp(log(4.0) + (log(20) - log(15)) / (log(30) - log(15)) * (log(2.8) - log(4.0)))
        interpolated = table.intensity(10, 20)

        self.assertAlmostEqual(expected_in_hr, 3.4496, places=3)
        self.assertAlmostEqual(interpolated.intensity / MILLIMETERS_PER_INCH, expected_in_hr, places=6)
        self.assertEqual(interpolated.lower[0], 15)
        self.assertEqual(interpolated.upper[0], 30)

    def test_outside_table_and_missing_period_are_rejected(self):

        table = parse_idf_text(TIDY_TABLE, "tidy.csv")

        with self.assertRaisesRegex(ValueError, "outside the rainfall table"):

            table.intensity(10, 120)

        with self.assertRaisesRegex(ValueError, "no 100-year"):

            table.intensity(100, 10)

    def test_unstated_units_require_confirmation(self):

        text = "duration_min,return_period_yr,intensity\n5,10,6\n10,10,5\n"

        with self.assertRaises(UnitsRequired):

            parse_idf_text(text, "plain.csv")

        table = parse_idf_text(text, "plain.csv", "mm/hr")

        self.assertEqual(table.intensity(10, 5).intensity, 6)

    def test_noaa_pfds_csv(self):

        table = parse_idf_text(NOAA_TABLE, "noaa.csv")

        self.assertEqual(table.units, "in/hr")
        self.assertEqual(table.durations, [5, 10, 15, 30, 60, 120, 1440])
        self.assertAlmostEqual(table.intensity(25, 60).intensity, 2.10 * MILLIMETERS_PER_INCH)
        self.assertAlmostEqual(table.depth_mm(2, 1440), 0.12 * 24 * MILLIMETERS_PER_INCH)

    def test_depth_table_converts_to_intensity(self):

        text = "duration_min,return_period_yr,depth_mm\n30,10,20\n60,10,30\n"
        table = parse_idf_text(text, "depth.csv")

        self.assertAlmostEqual(table.intensity(10, 30).intensity, 40)


class GeometryTests(unittest.TestCase):
    """
    Planar polygon area in projected CRS units.
    """

    def test_metre_and_us_foot_crs(self):

        square = [[0, 0], [100, 0], [100, 100], [0, 100]]

        self.assertAlmostEqual(polygon_area_m2(square, "EPSG:3857"), 10000)
        self.assertAlmostEqual(polygon_area_m2(square, "EPSG:2229"), 10000 * (1200 / 3937) ** 2)

    def test_edge_lengths_follow_vertex_order(self):

        from aerial_viewer.culvert.geometry import edge_lengths_m

        lengths = edge_lengths_m([[0, 0], [300, 0], [300, 400]], "EPSG:3857")

        self.assertEqual([round(length) for length in lengths], [300, 400, 500])

    def test_site_imagery_is_rendered_for_the_measured_extent(self):

        from aerial_viewer.culvert_imagery import render_extent
        from aerial_viewer.web import create_app

        with TemporaryDirectory(dir=Path(__file__).parent) as folder:

            root = Path(folder)
            app = create_app(PROJECT_ROOT / "sample-data", root / "catalog.sqlite3", root / "settings.json", root / "documents.sqlite3")
            rendered = render_extent(app.config["IMAGE_CATALOG"], "EPSG:3857", [100, 100, 400, 400])

        self.assertIsNotNone(rendered)

        image, covered = rendered

        self.assertTrue(image.startswith(b"\x89PNG"))
        self.assertLessEqual(covered[0], 100)
        self.assertGreaterEqual(covered[2], 400)

    def test_geographic_crs_is_rejected(self):

        with self.assertRaisesRegex(ValueError, "projected"):

            polygon_area_m2([[0, 0], [1, 0], [1, 1]], "EPSG:4326")


class WorkedExampleTests(unittest.TestCase):
    """
    The README worked example, using the synthetic sample IDF table.

    A = 10.0 ac; C = 0.70 × 0.20 + 0.30 × 0.85 = 0.395; 10-year storm, Cf = 1.0.
    Tc: 1,200 ft unpaved shallow flow at 4%: V = 16.1345 × 0.2 = 3.2269 ft/s,
    Tt = 1200 / 3.2269 / 60 = 6.198 min.
    i: between 5 min (5.993 in/h) and 10 min (4.761 in/h) on log–log axes,
    ln i = ln 5.993 + (ln 6.198 − ln 5) / ln 2 × (ln 4.761 − ln 5.993) → i = 5.581 in/h.
    Q = 1.0083 × 0.395 × 5.581 × 10.0 = 22.2 ft³/s (0.63 m³/s).
    """

    def test_worked_example(self):

        inputs = {
            "project": {"name": "Worked example", "unitSystem": "US", "roadType": "local"},
            "watershed": {"source": "manual", "area": 10.0},
            "landCover": [{"key": "Lawns, heavy soil: average, 2-7%", "c": 0.20, "percent": 70}, {"key": "Roofs", "c": 0.85, "percent": 30}],
            "flowPath": {"segments": [{"type": "shallow", "length": 1200, "slope": 0.04, "surface": "unpaved"}]},
            "storm": {"returnPeriod": 10, "returnPeriodReason": "Worked example"},
        }
        design = design_rational(inputs, read_idf_file(SAMPLE_RAINFALL), REFERENCE)

        self.assertAlmostEqual(design["landCover"]["C"], 0.395)
        self.assertAlmostEqual(design["tc"]["used"], 6.198, places=3)
        self.assertAlmostEqual(design["storm"]["intensity"], 5.581, places=3)
        self.assertEqual(design["peak"]["QText"], "22.2 ft³/s")
        self.assertAlmostEqual(design["watershed"]["areaSI"], 10 * SQUARE_METERS_PER_ACRE)

        inputs["project"]["unitSystem"] = "SI"
        inputs["watershed"]["area"] = 10 * SQUARE_METERS_PER_ACRE / 10000
        inputs["flowPath"]["segments"][0]["length"] = 1200 * METERS_PER_FOOT
        metric = design_rational(inputs, read_idf_file(SAMPLE_RAINFALL), REFERENCE)

        self.assertAlmostEqual(metric["peak"]["QSI"], design["peak"]["QSI"])
        self.assertEqual(metric["peak"]["QText"], "0.63 m³/s")

    def test_large_area_warns_and_missing_rainfall_blocks(self):

        inputs = {
            "project": {"unitSystem": "SI"},
            "watershed": {"source": "manual", "area": 120},
            "landCover": [{"label": "Park", "c": 0.2, "percent": 100}],
            "flowPath": {"overrideMinutes": 30, "overrideReason": "Test"},
            "storm": {"returnPeriod": 25, "intensityOverride": 50, "intensityOverrideReason": "Agency value"},
        }
        design = design_rational(inputs, reference=REFERENCE)

        self.assertTrue(any("200 ac" in warning for warning in design["warnings"]))

        del inputs["storm"]["intensityOverride"]

        with self.assertRaisesRegex(ValueError, "No rainfall table"):

            design_rational(inputs, reference=REFERENCE)

        with self.assertRaisesRegex(ValueError, "Reference tables are missing"):

            design_rational(inputs)

    def test_placeholder_criteria_and_edited_coefficients_warn(self):

        inputs = {
            "project": {"unitSystem": "US", "roadType": "Local road"},
            "watershed": {"source": "manual", "area": 5},
            "landCover": [{"key": "Roofs", "c": 0.70, "percent": 100}],
            "flowPath": {"overrideMinutes": 10, "overrideReason": "Test"},
            "storm": {"returnPeriod": 25, "intensityOverride": 4, "intensityOverrideReason": "Test"},
        }
        with TemporaryDirectory() as folder:

            root = Path(folder) / "reference"
            copytree(PROJECT_ROOT / "reference", root)
            criteria = root / "criteria" / "design_criteria.csv"
            criteria.write_text("road_class,design_return_period_yr,check_return_period_yr,max_hw_over_d,min_freeboard_ft,max_outlet_velocity_fps,source\nLocal road,25,100,PLACEHOLDER,PLACEHOLDER,15,Test\n", encoding="utf-8")
            inputs["culvert"] = {"length": 60}
            design = design_rational(inputs, reference=load_reference_tables(root))

        self.assertIn("PLACEHOLDER", design["culvert"]["error"])

        self.assertTrue(any("PLACEHOLDER" in warning for warning in design["warnings"]))
        self.assertTrue(any("outside the cited range" in warning for warning in design["warnings"]))
        self.assertIn("reference/criteria/design_criteria.csv: Local road", design["placeholders"])


class ReferenceTableTests(unittest.TestCase):
    """
    Coefficients come only from the reference CSVs, with checked columns.
    """

    def test_repository_tables_load_with_sources(self):

        roofs = REFERENCE.coefficient("Roofs")

        self.assertEqual((roofs["c"], roofs["low"], roofs["high"]), (0.85, 0.75, 0.95))
        self.assertIn("HEC-22", roofs["source"])
        self.assertEqual(REFERENCE.criteria("Collector")["design_return_period_yr"], 50)

    def test_missing_file_and_column_are_reported(self):

        with TemporaryDirectory() as folder:

            root = Path(folder)

            with self.assertRaisesRegex(ValueError, "Missing reference table reference/hydrology/runoff_coefficients.csv"):

                load_reference_tables(root)

            (root / "hydrology").mkdir(parents=True)
            (root / "hydrology" / "runoff_coefficients.csv").write_text("land_cover,c_value,source\nRoofs,0.85,Test\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "missing column\\(s\\): hsg"):

                load_reference_tables(root)


class RainfallFileTests(unittest.TestCase):
    """
    NOAA header location, distance warning and the separate depth table.
    """

    def test_depth_table_supplies_p2_and_far_point_warns(self):

        depth_text = NOAA_TABLE.replace("inches/hour", "inches").replace("Precipitation intensity", "Precipitation depth")
        depth = parse_idf_text(depth_text, "depth_in.csv")
        intensity = parse_idf_text(NOAA_TABLE.replace("Data type", "Latitude: 43.0747 Degree\nLongitude: -89.3841 Degree\nData type"), "intensity_in_per_hr.csv")

        self.assertEqual(depth.units, "in")
        self.assertEqual(intensity.latitude, 43.0747)

        inputs = {
            "project": {"unitSystem": "US", "roadType": "Local road"},
            "watershed": {"source": "manual", "area": 5},
            "outlet": {"x": -89.0, "y": 43.0747, "crs": "EPSG:4326"},
            "landCover": [{"key": "Roofs", "c": 0.85, "percent": 100}],
            "flowPath": {"segments": [{"type": "sheet", "length": 100, "slope": 0.02, "n": 0.24}]},
            "storm": {"returnPeriod": 25},
        }
        design = design_rational(inputs, intensity, REFERENCE, depth)

        # P2 = 0.12 in (24-hr depth table value for 2 yr, read as a depth)
        self.assertAlmostEqual(design["tc"]["P2"], 0.12, places=6)
        self.assertEqual(design["tc"]["P2Source"], "NOAA Atlas 14 Volume 8 Version 2 (depth_in.csv), 2-year 24-hour")
        self.assertTrue(any("miles from the NOAA rainfall point" in warning for warning in design["warnings"]))


class NoaaDownloadTests(unittest.TestCase):
    """
    Downloads are checked before saving; no test contacts NOAA.
    """

    def test_both_tables_are_saved(self):

        depth = NOAA_TABLE.replace("inches/hour", "inches").replace("Precipitation intensity", "Precipitation depth")

        with TemporaryDirectory() as folder:

            names = fetch_rainfall(folder, 43.076, -89.3908, lambda latitude, longitude, data: depth if data == "depth" else NOAA_TABLE)
            self.assertEqual(names, ["intensity_in_per_hr.csv", "depth_in.csv"])
            self.assertEqual(read_idf_file(Path(folder) / "data" / "rainfall" / "depth_in.csv").units, "in")

    def test_error_page_keeps_existing_files(self):

        with TemporaryDirectory() as folder:

            with self.assertRaisesRegex(ValueError, "no rainfall data"):

                fetch_rainfall(folder, 0, 0, lambda latitude, longitude, data: "Error 3.0: not within a project area")

            self.assertFalse((Path(folder) / "data").exists())

    def test_shipped_madison_tables(self):

        folder = SAMPLE_RAINFALL.parent
        intensity = read_idf_file(folder / "intensity_in_per_hr.csv")
        self.assertAlmostEqual(intensity.intensity(25, 15).intensity / MILLIMETERS_PER_INCH, 5.06)
        self.assertAlmostEqual(read_idf_file(folder / "depth_in.csv").depth_mm(2, 1440) / MILLIMETERS_PER_INCH, 2.83)


class CulvertHydraulicsTests(unittest.TestCase):
    """
    HDS-5 results against the WisDOT FDM 13-15-10.3 worked examples (190 ft³/s, 200 ft).

    The manual reads nomographs, so its headwaters agree to about 0.2 ft.
    """

    def analyze(self, material, edge, diameter, n, slope, tailwater=0):

        _, inlet = REFERENCE.inlet(material, edge)

        return analyze_culvert(Barrel("circular", diameter, diameter, n), inlet, 190, 1, 200, slope, tailwater)

    def test_inlet_control_examples(self):

        concrete = self.analyze("RCP", "Groove end projecting", 5, 0.012, 0.02)
        metal = self.analyze("CMP", "Projecting", 5.5, 0.024, 0.02)
        self.assertEqual((concrete["control"], metal["control"]), ("Inlet", "Inlet"))
        self.assertAlmostEqual(concrete["hw"], 6.5, delta=0.2)
        self.assertAlmostEqual(metal["hw"], 6.9, delta=0.2)

    def test_outlet_control_examples(self):

        metal = self.analyze("CMP", "Projecting", 7, 0.024, 0.002, 3)
        concrete = self.analyze("RCP", "Groove end projecting", 5, 0.012, 0.002, 3)
        self.assertEqual((concrete["control"], metal["control"]), ("Outlet", "Outlet"))
        self.assertAlmostEqual(metal["hw"], 6.3, delta=0.2)
        self.assertAlmostEqual(metal["criticalDepth"], 3.6, delta=0.05)
        self.assertAlmostEqual(metal["velocity"], 9.7, delta=0.2)
        self.assertAlmostEqual(concrete["hw"], 6.8, delta=0.2)

    def test_box_critical_and_channel_normal_depth(self):

        # dc = (q²/g)^(1/3) = (10² / 32.2)^(1/3) = 1.459 ft
        self.assertAlmostEqual(Barrel("box", 5, 4, 0.013).critical_depth(50), 1.459, places=3)
        # Rectangular 10 ft channel, y = 2: Q = 1.486/0.03 × 20 × (20/14)^(2/3) × 0.005^0.5 = 88.85
        self.assertAlmostEqual(channel_normal_depth(88.85, 10, 0, 0.005, 0.03), 2.0, places=2)


class CulvertSizingTests(unittest.TestCase):
    """
    Automatic selection, barrels, limits and unit systems.
    """

    def setUp(self):

        self.culvert = {"length": 60, "slope": 0.01, "inletInvert": 900, "roadElevation": 908, "material": "RCP", "inletEdge": "Groove end with headwall", "barrels": 1, "size": "auto"}

    def size(self, flow=60, system="US", **changes):

        culvert = {**self.culvert, **changes}

        return size_culvert(culvert, flow * 0.028316846592, [(50, None), (100, flow * 1.3 * 0.028316846592)], DisplayUnits(system), REFERENCE.criteria("Local road"), REFERENCE)

    def test_smallest_passing_size_is_selected(self):

        result = self.size()
        index = [row["key"] for row in result["candidates"]].index(result["selected"]["key"])
        self.assertTrue(result["passes"])
        self.assertTrue(index > 0)
        self.assertFalse(any(row["passes"] for row in result["candidates"][:index]))
        self.assertLessEqual(result["selected"]["hwOverD"], 1.5)

    def test_barrels_boxes_and_chosen_sizes(self):

        single = self.size()
        double = self.size(barrels=2)
        self.assertLess(double["selected"]["span"], single["selected"]["span"])
        self.assertEqual(double["selected"]["flowPerBarrel"], single["selected"]["flowPerBarrel"] / 2)
        box = self.size(material="RCB", inletEdge="Wingwalls flared 30 to 75 degrees")
        self.assertTrue(box["passes"])
        undersized = self.size(size="24x24")
        self.assertFalse(undersized["passes"])
        self.assertFalse(undersized["automatic"])

    def test_low_road_and_bad_inputs(self):

        self.assertIsNone(self.size(roadElevation=901.5)["selected"])

        for changes in ({"slope": 1}, {"length": ""}, {"roadElevation": 899}, {"barrels": 1.5}, {"inletEdge": "Projecting"}, {"inletInvert": "nan"}):

            with self.subTest(changes=changes), self.assertRaises(ValueError):

                self.size(**changes)

    def test_metric_inputs_give_the_same_culvert(self):

        customary = self.size()
        metric = self.size(system="SI", length=60 * METERS_PER_FOOT, inletInvert=900 * METERS_PER_FOOT, roadElevation=908 * METERS_PER_FOOT)
        self.assertEqual(metric["selected"]["key"], customary["selected"]["key"])
        self.assertAlmostEqual(metric["selected"]["hw"], customary["selected"]["hw"] * METERS_PER_FOOT)


class CulvertApiTests(unittest.TestCase):
    """
    Endpoints require confirmed rainfall units, write the PDF and guard output paths.
    """

    def setUp(self):

        from aerial_viewer.web import create_app

        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        images = root / "images"
        images.mkdir()
        self.project = root / "project"
        rainfall = self.project / "data" / "rainfall"
        rainfall.mkdir(parents=True)
        (rainfall / "idf.csv").write_text(SAMPLE_RAINFALL.read_text(encoding="utf-8"), encoding="utf-8")
        self.app = create_app(images, root / "catalog.sqlite3", root / "settings.json", root / "documents.sqlite3")
        self.client = self.app.test_client()
        self.inputs = {
            "project": {"name": "API test", "unitSystem": "US", "roadType": "Local road", "preparedBy": "Tester"},
            "watershed": {"source": "measured", "polygon": [[0, 0], [400, 0], [400, 300], [0, 300]], "crs": "EPSG:26916"},
            "outlet": {"x": 200, "y": 0, "crs": "EPSG:26916"},
            "landCover": [{"key": "Lawns, heavy soil: average, 2-7%", "c": 0.2, "percent": 100}],
            "flowPath": {"segments": [{"type": "sheet", "length": 100, "slope": 0.02, "n": 0.24}, {"type": "shallow", "length": 900, "slope": 0.03, "surface": "unpaved"}]},
            "storm": {"returnPeriod": 25, "rainfallFile": "idf.csv", "rainfallUnits": "in/hr", "rainfallUnitsConfirmed": True},
        }

    def test_project_inspection_lists_rainfall(self):

        project = self.client.get("/api/culvert/project", query_string={"folder": str(self.project)}).json
        rainfall = next(dataset for dataset in project["datasets"] if dataset["key"] == "rainfall")

        self.assertEqual(rainfall["status"], "Loaded")
        self.assertIsNone(project["referenceError"])
        self.assertTrue(project["reference"]["roadClasses"])
        self.assertEqual(project["rainfallFiles"][0]["units"], "in/hr")

    def test_project_inspection_counts_images(self):

        images = self.project / "images"
        images.mkdir()
        (images / "tile.tif").write_bytes(b"")
        response = self.client.get("/api/culvert/project", query_string={"folder": str(self.project)})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["datasets"][0]["files"], ["1 image(s)"])

    def test_rainfall_download_needs_a_site(self):

        response = self.client.post("/api/culvert/rainfall", json={"folder": str(self.project), "inputs": {}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("step 2", response.json["error"])

    def test_units_must_be_confirmed(self):

        self.inputs["storm"]["rainfallUnitsConfirmed"] = False
        response = self.client.post("/api/culvert/rational", json={"folder": str(self.project), "inputs": self.inputs})

        self.assertEqual(response.status_code, 400)
        self.assertIn("Confirm the rainfall", response.json["error"])

    def test_report_is_written_and_matches_calculation(self):

        calculated = self.client.post("/api/culvert/rational", json={"folder": str(self.project), "inputs": self.inputs}).json
        response = self.client.post("/api/culvert/report", json={"folder": str(self.project), "inputs": self.inputs})

        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["design"]["peak"]["QText"], calculated["peak"]["QText"])

        names = {file["kind"]: file["name"] for file in response.json["files"]}
        pdf = self.project / "output" / names["pdf"]

        self.assertRegex(pdf.name, r"^API_test_culvert_report_\d{4}-\d{2}-\d{2}\.pdf$")
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        self.assertTrue((self.project / "output" / "watershed.geojson").is_file())

        results = (self.project / "output" / "results.csv").read_text(encoding="utf-8").splitlines()

        self.assertTrue(results[0].startswith("crossing,drainage_area_ac,composite_c"))
        self.assertIn(f',{calculated["peak"]["QText"].split()[0]},', results[1])

        download = self.client.get("/api/culvert/output", query_string={"folder": str(self.project), "name": pdf.name})

        self.assertEqual(download.mimetype, "application/pdf")
        download.close()

    def test_traced_flow_path_and_culvert_result_reach_the_site_map(self):

        self.inputs["flowPath"]["segments"][0]["path"] = [[50, 250], [120, 200]]
        self.inputs["flowPath"]["segments"][1]["path"] = [[120, 200], ["bad", 0]]
        self.inputs["culvert"] = {"length": 60, "slope": 0.01, "inletInvert": 900, "roadElevation": 908, "material": "RCP", "inletEdge": "Groove end with headwall", "barrels": 1, "size": "auto"}
        calculated = self.client.post("/api/culvert/rational", json={"folder": str(self.project), "inputs": self.inputs}).json

        self.assertEqual(calculated["tc"]["paths"], [{"kind": "sheet", "path": [[50.0, 250.0], [120.0, 200.0]]}])

        drawn = {}

        def capture(*arguments):

            drawn["arguments"] = arguments

            return None

        with patch("aerial_viewer.culvert.report.location_map", capture):

            response = self.client.post("/api/culvert/report", json={"folder": str(self.project), "inputs": self.inputs})

        self.assertEqual(response.status_code, 200, response.json)
        flow_paths, flow_label, culvert_text = drawn["arguments"][-3:]
        self.assertEqual(len(flow_paths), 1)
        self.assertRegex(flow_label, r"^Flow path \(Tc = \d+\.\d min\)$")
        self.assertIn(calculated["culvert"]["label"], culvert_text)
        self.assertIn("PASS" if calculated["culvert"]["passes"] else "FAIL", culvert_text)
        self.assertIn("HW/D = ", culvert_text)

    def test_site_map_draws_flow_path_and_culvert_label(self):

        from aerial_viewer.culvert.figures import location_map

        polygon = [[0, 0], [400, 0], [400, 300], [0, 300]]
        png = location_map(polygon, [200, 0], None, None, "foot", "US", "EPSG:7599", "A = 2.75 ac", None, [{"kind": "sheet", "path": [[50, 250], [120, 200], [200, 10]]}], "Flow path (Tc = 19.0 min)", "27 in RCP  ·  PASS\nQ25 = 26.2 cfs  ·  HW/D = 1.43")

        self.assertTrue(png.startswith(b"\x89PNG"))

    def test_long_footer_text_is_shortened_to_fit(self):

        from aerial_viewer.culvert.report import fit_text

        width = lambda text: 5 * len(text)

        self.assertEqual(fit_text("Short", 100, width), "Short")
        self.assertEqual(fit_text("A very long author list", 50, width), "A very lo…")
        self.assertLessEqual(width(fit_text("A very long author list", 50, width)), 50)

    def test_output_and_rainfall_paths_cannot_escape(self):

        escaped = self.client.get("/api/culvert/output", query_string={"folder": str(self.project), "name": "../data/rainfall/idf.csv"})

        self.assertEqual(escaped.status_code, 400)

        self.inputs["storm"]["rainfallFile"] = "../../idf.csv"
        response = self.client.post("/api/culvert/rational", json={"folder": str(self.project), "inputs": self.inputs})

        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":

    unittest.main()
