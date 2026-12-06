"""PersistentCache 单元测试：序列化、TTL、LRU、跨进程持久化与后端可选项。

运行：python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk.cache import MemoryCache
from qrisk.pcache import PersistentCache, PersistentCacheError


class PersistentCacheTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "cache.sqlite3"

    def tearDown(self):
        self._tmp.cleanup()

    def _cache(self, **kw):
        return PersistentCache(self.db, backend="sqlite", **kw)

    def test_set_get_roundtrip(self):
        c = self._cache()
        payload = {"data": [{"txid": "abc", "v": 3}], "中文": "值"}
        c.set("k1", payload)
        self.assertEqual(c.get("k1"), payload)
        c.close()

    def test_miss_and_stats(self):
        c = self._cache()
        self.assertIsNone(c.get("nope"))
        c.set("k", 1)
        self.assertEqual(c.get("k"), 1)
        s = c.stats()
        self.assertEqual(s["backend"], "persistent:sqlite")
        self.assertEqual(s["entries"], 1)
        self.assertEqual(s["hits"], 1)
        self.assertEqual(s["misses"], 1)
        self.assertEqual(s["hit_rate"], "50%")
        c.close()

    def test_ttl_expiry(self):
        c = self._cache(ttl=1)
        c.set("k", {"a": 1})
        self.assertEqual(c.get("k"), {"a": 1})
        time.sleep(1.1)
        self.assertIsNone(c.get("k"))
        c.close()

    def test_lru_eviction(self):
        c = self._cache(maxsize=2, ttl=100)
        c.set("a", 1)
        c.set("b", 2)
        c.get("a")  # a 最近使用，b 应被淘汰
        c.set("c", 3)
        self.assertEqual(c.get("a"), 1)
        self.assertIsNone(c.get("b"))
        self.assertEqual(c.get("c"), 3)
        c.close()

    def test_clear(self):
        c = self._cache()
        c.set("a", 1)
        c.set("b", 2)
        c.clear()
        self.assertIsNone(c.get("a"))
        self.assertEqual(c.stats()["entries"], 0)
        c.close()

    def test_cross_instance_persistence(self):
        c1 = self._cache()
        c1.set("persist", {"ok": True})
        c1.close()
        c2 = self._cache()
        self.assertEqual(c2.get("persist"), {"ok": True})
        c2.close()

    def test_disabled(self):
        c = PersistentCache(self.db, enabled=False)
        c.set("k", 1)
        self.assertIsNone(c.get("k"))
        self.assertFalse(c.stats()["enabled"])
        c.close()

    def test_same_interface_as_memorycache(self):
        for method in ("get", "set", "clear", "stats"):
            self.assertTrue(hasattr(PersistentCache, method), method)
            self.assertTrue(hasattr(MemoryCache, method), method)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(PersistentCacheError):
            PersistentCache(self.db, backend="redis")

    def test_duckdb_optional(self):
        try:
            import duckdb  # noqa: F401
        except ImportError:
            with self.assertRaises(PersistentCacheError) as ctx:
                PersistentCache(self.db, backend="duckdb")
            self.assertIn("pip install duckdb", str(ctx.exception))
        else:
            db = Path(self._tmp.name) / "cache.duckdb"
            c = PersistentCache(db, backend="duckdb", ttl=100)
            c.set("k", {"v": [1, 2]})
            self.assertEqual(c.get("k"), {"v": [1, 2]})
            c.close()


if __name__ == "__main__":
    unittest.main()
