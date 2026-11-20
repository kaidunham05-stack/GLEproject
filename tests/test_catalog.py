"""
Exercise catalog persistence, rescanning, CRS assignment, and tile endpoints.
"""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from math import floor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import sqlite3
from unittest.mock import patch

import numpy as np
from PIL import Image
import rasterio
from rasterio.transform import Affine
from rasterio.warp import transform

from aerial_viewer.catalog import ImageCatalog
from aerial_viewer.web import create_app


class CatalogTests(unittest.TestCase):
    """
    Keep generated fixtures separate from the user's image collection.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(prefix="catalog-test-", dir=Path(__file__).resolve().parent)
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.images = self.directory / "images"
        self.images.mkdir()
        self.database = self.directory / "catalog.sqlite3"

    def write_image(self, name="flight.tif", crs="EPSG:26916", placement=None, alpha=None):

        path = self.images / name
        path.parent.mkdir(parents=True, exist_ok=True)
        placement = placement if placement is not None else Affine(1, 0, 500000, 0, -1, 4400000)
        colors = (80, 140, 190) if alpha is None else (80, 140, 190, alpha)
        pixels = np.broadcast_to(np.array(colors, dtype=np.uint8)[:, None, None], (len(colors), 32, 32))

        with rasterio.open(path, "w", driver="GTiff", width=32, height=32, count=len(colors), dtype="uint8", crs=crs, transform=placement, photometric="RGB", alpha="YES" if alpha is not None else "UNSPECIFIED") as image:

            image.write(pixels)

        return path

    def client(self):

        app = create_app(self.images, self.database, settings_path=self.directory / "settings.json")
        app.config["TESTING"] = True

        return app.test_client()

    def test_fresh_install_uses_relative_sample_folder(self):

        app = create_app(database_path=self.database, settings_path=self.directory / "settings.json")

        client = app.test_client()
        document = client.post("/api/documents", json={"name": "Sample"}).json
        self.assertEqual(document["state"]["root"], "sample-data")
        self.assertEqual(client.get("/api/documents").json["defaultFolder"], "sample-data")
        catalog = client.get("/api/catalog").json
        self.assertTrue(any(image["status"] == "ready" for image in catalog["images"]))

    def center_tile(self, entry, center=None):

        west, south, east, north = entry["bounds"]
        x, y = center if center is not None else ((west + east) / 2, (south + north) / 2)
        column = floor(x / 256)
        row = floor(-y / 256)
        pixel = (floor(x - column * 256), floor(-row * 256 - y))
        url = f'{entry["url"]}/tiles/0/{column}/{row}.png'

        return url, pixel

    def test_spatial_manifest_pages_and_extent_do_not_transfer_full_catalog(self):

        for index in range(28):

            self.write_image(f"{index:02}.tif", placement=Affine(1, 0, 500000+index*100, 0, -1, 4400000))

        client = self.client()
        manifest = client.get("/api/catalog?manifest=1").json
        self.assertEqual(len(manifest["images"]), 28)
        self.assertNotIn("url", manifest["images"][0])
        self.assertNotIn("bounds", manifest["images"][0])
        first = client.get("/api/catalog?page=1").json
        second = client.get("/api/catalog?page=2").json
        self.assertEqual([len(first["images"]),len(second["images"])], [25,3])
        nearby = client.get("/api/catalog?bbox=500000,4399968,500040,4400000").json
        self.assertEqual(nearby["total"], 1)
        identity = nearby["images"][0]["id"]
        extent = client.get("/api/catalog", query_string={"extent":1,"ids":f"[{identity}]"}).json
        self.assertAlmostEqual(extent["bounds"][2],500032,delta=.1)
        self.assertEqual(client.get("/api/catalog?bbox=nan,0,1,2").status_code,400)
        self.write_image("new.tif")
        client.post("/api/catalog/scan")
        self.assertEqual(len(client.get("/api/catalog?manifest=1").json["images"]),29)

    def test_catalog_persists_and_unchanged_scan_skips_raster_reads(self):

        self.write_image("nested/flight.TIF")
        client = self.client()
        library = client.get("/api/catalog").json
        entry = library["images"][0]
        self.assertEqual(entry["status"], "ready")
        self.assertEqual(entry["sourceBounds"], [500000, 4399968, 500032, 4400000])
        self.assertEqual(entry["crs"]["label"], "EPSG:26916")

        with patch("aerial_viewer.catalog.inspect_raster", side_effect=AssertionError("An unchanged file was reopened")):

            self.assertEqual(client.post("/api/catalog/scan").json, {"found": 1, "updated": 0, "removed": 0})

        reopened = self.client().get("/api/catalog").json
        self.assertEqual(reopened, library)
        self.assertEqual(ImageCatalog(self.images, self.database).record(entry["id"])["width"], 32)

    def test_changed_sidecar_invalidates_tiles_and_missing_file_leaves_catalog(self):

        path = self.write_image()
        client = self.client()
        before = client.get("/api/catalog").json["images"][0]
        old_tile, _ = self.center_tile(before)
        world = path.with_suffix(".TFW")
        world.write_text("1\n0\n0\n-1\n502000.5\n4399999.5\n")
        self.assertEqual(client.get(old_tile).status_code, 409)
        self.assertEqual(client.post("/api/catalog/scan").json["updated"], 1)
        after = client.get("/api/catalog").json["images"][0]
        self.assertEqual(after["id"], before["id"])
        self.assertEqual(after["bounds"][0], 502000)
        self.assertNotEqual(after["url"], before["url"])
        self.assertEqual(client.get(old_tile).status_code, 409)
        path.unlink()
        self.assertEqual(client.post("/api/catalog/scan").json["removed"], 1)
        self.assertEqual(client.get("/api/catalog").json["images"], [])
        self.assertEqual(client.get(old_tile).status_code, 404)

    def test_renderer_revision_changes_tile_urls_without_changing_source_files(self):

        self.write_image()
        client = self.client()
        before = client.get("/api/catalog").json["images"][0]
        old_tile, _ = self.center_tile(before)
        self.assertEqual(client.get(old_tile).status_code, 200)

        with patch("aerial_viewer.web.TILE_RENDER_VERSION", "updated-renderer"):

            after = client.get("/api/catalog").json["images"][0]
            self.assertEqual(after["id"], before["id"])
            self.assertEqual(after["bounds"], before["bounds"])
            self.assertNotEqual(after["url"], before["url"])
            self.assertEqual(client.get(old_tile).status_code, 409)
            new_tile, pixel = self.center_tile(after)
            response = client.get(new_tile)
            self.assertEqual(response.status_code, 200)

            with Image.open(BytesIO(response.data)) as tile:

                self.assertEqual(tile.getpixel(pixel)[3], 255)

    def test_tile_renders_when_cache_storage_fails(self):

        self.write_image()
        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        url, pixel = self.center_tile(entry)

        with patch("aerial_viewer.tile_cache.TileCache.get_or_create", side_effect=OSError("disk full")):

            response = client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Tile-Cache-Status"], "unavailable")

        with Image.open(BytesIO(response.data)) as tile:

            self.assertEqual(tile.getpixel(pixel)[3], 255)

        def fail_after_render(cache, source, revision, address, render):

            render()
            raise sqlite3.DatabaseError("damaged index")

        with patch("aerial_viewer.tile_cache.TileCache.get_or_create", new=fail_after_render), patch("aerial_viewer.web.tile_png", return_value=b"rendered") as render:

            response = client.get(url)

        self.assertEqual(response.data, b"rendered")
        self.assertEqual(render.call_count, 1)
        self.assertEqual(response.headers["X-Tile-Cache-Status"], "unavailable")

    def test_viewer_starts_when_tile_cache_cannot_initialize(self):

        self.write_image()

        with patch("aerial_viewer.web.TileCache", side_effect=sqlite3.DatabaseError("damaged index")):

            client = self.client()

        entry = client.get("/api/catalog").json["images"][0]
        url, _ = self.center_tile(entry)
        self.assertEqual(client.get("/api/tile-cache").status_code, 503)
        response = client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["X-Tile-Cache-Status"], "unavailable")

    def test_missing_crs_assignment_is_persistent_and_invalid_codes_do_not_save(self):

        self.write_image(crs=None)
        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        self.assertEqual(entry["status"], "needs_crs")
        endpoint = f'/api/catalog/{entry["id"]}/crs'
        self.assertEqual(client.post(endpoint, json={"crs": "EPSG:0"}).status_code, 400)
        self.assertEqual(client.post(endpoint, json={"crs": "26916"}).status_code, 200)
        restored = self.client().get("/api/catalog").json["images"][0]
        self.assertEqual(restored["crs"]["label"], "EPSG:26916")
        self.assertEqual(restored["status"], "ready")

    def test_malformed_tiff_does_not_hide_other_images(self):

        self.write_image()
        (self.images / "broken.tif").write_bytes(b"not a TIFF")
        library = self.client().get("/api/catalog").json
        statuses = {entry["name"]: entry["status"] for entry in library["images"]}
        self.assertEqual(statuses, {"broken.tif": "error", "flight.tif": "ready"})

    def test_native_tiles_preserve_alpha_and_transparent_footprints(self):

        source = self.write_image(alpha=128)
        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        url, pixel = self.center_tile(entry)
        response = client.get(url)
        self.assertEqual(response.status_code, 200)

        with Image.open(BytesIO(response.data)) as image:

            self.assertEqual(image.getpixel(pixel), (80, 140, 190, 128))
            self.assertEqual(image.getpixel((0, 0))[3], 0)

        self.assertTrue(source.is_file())
        self.assertEqual(client.post("/api/maps/example/layers", json={}).status_code, 404)

    def test_zoomed_out_native_tiles_remain_opaque(self):

        self.write_image()
        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        x, y = 500016, 4399984
        span = 2048
        column, row = floor(x / span), floor(-y / span)
        pixel = (floor((x - column * span) / 8), floor((-row * span - y) / 8))
        url = f'{entry["url"]}/tiles/-3/{column}/{row}.png'

        with Image.open(BytesIO(client.get(url).data)) as image:

            self.assertEqual(image.getpixel(pixel), (80, 140, 190, 255))

    def test_mixed_projection_tiles_align_to_the_same_coordinate(self):

        self.write_image()
        x, y = transform("EPSG:26916", "EPSG:3857", [500016], [4399984])
        placement = Affine(1, 0, x[0] - 16, 0, -1, y[0] + 16)
        self.write_image("overlay.tif", crs="EPSG:3857", placement=placement)
        client = self.client()
        entries = client.get("/api/catalog?crs=26916").json["images"]

        for entry in entries:

            url, pixel = self.center_tile(entry, (500016, 4399984))
            response = client.get(url)
            self.assertEqual(response.status_code, 200)

            with Image.open(BytesIO(response.data)) as image:

                self.assertEqual(image.getpixel(pixel), (80, 140, 190, 255))

    def test_rotated_world_file_uses_warped_placement(self):

        source = self.write_image()
        source.with_suffix(".tfw").write_text("1\n0.5\n0.5\n-1\n500000.75\n4399999.75\n")
        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        self.assertEqual(entry["sourceBounds"], [500000, 4399968, 500048, 4400016])
        url, pixel = self.center_tile(entry, (500024, 4399992))
        response = client.get(url)

        with Image.open(BytesIO(response.data)) as image:

            self.assertEqual(image.getpixel(pixel), (80, 140, 190, 255))

    def test_native_window_read_honors_internal_masks(self):

        source = self.write_image()
        mask = np.full((32, 32), 255, dtype=np.uint8)
        mask[:16, :16] = 0

        with rasterio.open(source, "r+") as dataset:

            dataset.write_mask(mask)

        client = self.client()
        entry = client.get("/api/catalog").json["images"][0]
        url, masked_pixel = self.center_tile(entry, (500008, 4399992))
        _, visible_pixel = self.center_tile(entry, (500024, 4399976))

        with Image.open(BytesIO(client.get(url).data)) as image:

            self.assertEqual(image.getpixel(masked_pixel)[3], 0)
            self.assertEqual(image.getpixel(visible_pixel), (80, 140, 190, 255))

    def test_concurrent_scans_keep_stable_ids(self):

        self.write_image()
        catalog = ImageCatalog(self.images, self.database)

        with ThreadPoolExecutor(max_workers=3) as executor:

            results = list(executor.map(lambda _index: catalog.scan(), range(3)))

        self.assertEqual(sum(result["updated"] for result in results), 1)
        self.assertEqual(len(catalog.records()), 1)

    def test_paths_cannot_escape_image_folder(self):

        catalog = ImageCatalog(self.images, self.database)

        with self.assertRaises(ValueError):

            catalog.path_for("../outside.tif")

    def test_folder_switch_uses_separate_catalog_and_saves_selection(self):

        self.write_image()
        client = self.client()
        original = client.get("/api/catalog").json
        second = self.directory / "other-images"
        second.mkdir()
        (second / "other.tif").write_bytes((self.images / "flight.tif").read_bytes())
        changed = client.post("/api/catalog/folder", json={"folder": str(second)})
        self.assertEqual(changed.status_code, 200)
        selected = client.get("/api/catalog").json
        self.assertEqual(selected["root"], str(second.resolve()))
        self.assertEqual([image["name"] for image in selected["images"]], ["other.tif"])
        self.assertNotEqual(selected["images"][0]["url"], original["images"][0]["url"])
        self.assertIn(str(second.resolve()).replace("\\", "\\\\"), (self.directory / "settings.json").read_text())
        client.post("/api/catalog/folder", json={"folder": str(self.images)})
        restored = client.get("/api/catalog").json
        self.assertEqual([image["name"] for image in restored["images"]], ["flight.tif"])

    def test_relative_folder_is_project_relative_and_remembered_per_document(self):

        self.write_image()
        client = self.client()
        first = client.post("/api/documents", json={"name": "First"}).json
        second = self.directory / "relative-images"
        second.mkdir()
        (second / "second.tif").write_bytes((self.images / "flight.tif").read_bytes())
        project = Path(__file__).resolve().parents[1]
        relative = os.path.relpath(second, project)
        changed = client.post("/api/catalog/folder", json={"folder": relative})
        self.assertEqual(changed.status_code, 200)
        self.assertTrue(changed.json["changed"])
        self.assertEqual(changed.json["root"], relative)
        self.assertEqual(client.get("/api/documents").json["defaultFolder"], relative)
        document = client.post("/api/documents", json={"name": "Second"}).json
        self.assertEqual(document["state"]["root"], relative)
        self.assertEqual(client.get(f'/api/documents/{first["id"]}').json["state"]["root"], str(self.images.resolve()))
        same = client.post("/api/catalog/folder", json={"folder": str(second.resolve())})
        self.assertFalse(same.json["changed"])
        self.assertEqual(client.post("/api/catalog/folder", json={"folder": relative}).status_code, 200)
        original_cwd = os.getcwd()

        try:

            os.chdir(self.directory)
            restarted = create_app(database_path=self.database, settings_path=self.directory / "settings.json").test_client()

        finally:

            os.chdir(original_cwd)

        self.assertEqual(restarted.get("/api/catalog").json["root"], relative)
        self.assertEqual(restarted.get("/api/catalog").json["images"][0]["name"], "second.tif")
        self.assertEqual(restarted.get(f'/api/documents/{document["id"]}').json["state"]["root"], relative)

    def test_unavailable_folder_keeps_current_catalog(self):

        self.write_image()
        client = self.client()
        original = client.get("/api/catalog").json
        response = client.post("/api/catalog/folder", json={"folder": str(self.directory / "missing")})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(client.get("/api/catalog").json, original)
        self.assertFalse((self.directory / "missing").exists())

    def test_last_selected_catalog_loads_after_app_restart(self):

        self.write_image()
        client = self.client()
        second = self.directory / "remembered"
        second.mkdir()
        (second / "remembered.tif").write_bytes((self.images / "flight.tif").read_bytes())
        self.assertEqual(client.post("/api/catalog/folder", json={"folder": str(second)}).status_code, 200)
        restarted = create_app(database_path=self.database, settings_path=self.directory / "settings.json").test_client()
        library = restarted.get("/api/catalog").json
        self.assertEqual(library["root"], str(second.resolve()))
        self.assertEqual([entry["name"] for entry in library["images"]], ["remembered.tif"])

    def test_folder_browsing_preserves_catalog_until_selection_is_loaded(self):

        self.write_image()
        client = self.client()
        original = client.get("/api/catalog").json

        second = self.directory / "picked"
        second.mkdir()
        (second / "picked.tif").write_bytes((self.images / "flight.tif").read_bytes())

        listing = client.get("/api/catalog/browse", query_string={"folder": str(self.directory)}).json
        self.assertIn({"name": "picked", "path": str(second)}, listing["directories"])
        self.assertEqual(listing["parent"], str(self.directory.parent))
        picked = client.get("/api/catalog/browse", query_string={"folder": str(second)}).json
        self.assertEqual(picked["directories"], [])
        self.assertEqual(client.get("/api/catalog").json, original)
        self.assertEqual(client.post("/api/catalog/folder", json={"folder": picked["folder"]}).status_code, 200)
        self.assertEqual(client.get("/api/catalog").json["root"], str(second.resolve()))

    def test_page_uses_fresh_assets_and_invalid_browse_paths_are_recoverable(self):

        client = self.client()
        page = client.get("/")
        self.assertTrue(page.cache_control.no_store)
        self.assertIn(b"viewer.css?v=", page.data)
        self.assertIn(b"viewer.js?v=", page.data)

        self.assertEqual(client.get("/api/catalog/browse", query_string={"folder": "relative"}).status_code, 400)
        self.assertEqual(client.get("/api/catalog/browse", query_string={"folder": str(self.directory / "missing")}).status_code, 400)
        self.assertEqual(client.get("/api/catalog/browse").status_code, 200)

if __name__ == "__main__": unittest.main()
