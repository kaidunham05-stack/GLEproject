"""
Verify persistent cache reuse, revision isolation and bounded eviction.
"""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from aerial_viewer.tile_cache import TileCache


class TileCacheTests(unittest.TestCase):
    """
    Small budgets exercise the same policy as the five GB production cache.
    """

    def setUp(self):

        self.temporary = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_restart_reuses_bytes_and_source_revision_changes_miss(self):

        render = Mock(return_value=b"opaque tile")
        cache = TileCache(self.root)
        cache.get_or_create("source", "v1", "tile", render)
        restarted = TileCache(self.root)
        self.assertEqual(restarted.get_or_create("source", "v1", "tile", render), b"opaque tile")
        self.assertEqual(render.call_count, 1)
        restarted.get_or_create("source", "v2", "tile", render)
        self.assertEqual(render.call_count, 2)
        self.assertEqual(cache.usage()["budget"], 5_000_000_000)

    def test_obsolete_versions_then_lru_are_evicted_to_eighty_percent(self):

        cache = TileCache(self.root, budget=100)
        cache.get_or_create("source", "old", "one", lambda: b"a"*30)
        cache.get_or_create("source", "new", "two", lambda: b"b"*30)
        cache.get_or_create("other", "v1", "three", lambda: b"c"*30)
        cache.get_or_create("source", "old", "one", lambda: self.fail("Unexpected cache miss"))
        cache.get_or_create("other", "v1", "four", lambda: b"d"*30)
        self.assertEqual(cache.usage()["bytes"], 60)
        self.assertEqual(cache.usage()["tiles"], 2)
        self.assertLessEqual(sum(path.stat().st_size for path in self.root.glob("*.png")), 80)
        cache.clear()
        self.assertEqual(cache.usage()["bytes"], 0)
        self.assertEqual(list(self.root.glob("*.png")), [])

    def test_concurrent_same_tile_renders_once_and_oversize_is_not_stored(self):

        cache = TileCache(self.root, budget=100)
        render = Mock(return_value=b"bytes")

        with ThreadPoolExecutor(max_workers=8) as executor:

            results = list(executor.map(lambda index: cache.get_or_create("source", "v1", "one", render), range(16)))

        self.assertEqual(results, [b"bytes"]*16)
        self.assertEqual(render.call_count, 1)
        cache.get_or_create("source", "v1", "large", lambda: b"x"*101)
        self.assertEqual(cache.usage()["tiles"], 1)
