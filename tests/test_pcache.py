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
from qrisk.pcache import PersistentCache, PersistentCacheError, default_db_path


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
        self.assertEqual(s["expired"], 0)
        self.assertEqual(s["evictions"], 0)
        self.assertEqual(s["hit_rate"], "50%")
        c.close()

    def test_ttl_expiry(self):
        c = self._cache(ttl=1)
        c.set("k", {"a": 1})
        self.assertEqual(c.get("k"), {"a": 1})
        time.sleep(1.1)
        self.assertIsNone(c.get("k"))
        self.assertEqual(c.stats()["expired"], 1)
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
        self.assertEqual(c.stats()["evictions"], 1)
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

    def test_memorycache_stats_fields(self):
        m = MemoryCache(ttl=1, maxsize=2)
        self.assertEqual(m.stats()["backend"], "memory")
        for k in ("hits", "misses", "expired", "evictions", "entries"):
            self.assertIn(k, m.stats())
        m.set("a", 1); m.set("b", 2); m.set("c", 3)  # 触发 1 次 LRU 淘汰
        self.assertEqual(m.stats()["evictions"], 1)
        time.sleep(1.1)
        self.assertIsNone(m.get("c"))  # c 未被淘汰，触发过期
        self.assertEqual(m.stats()["expired"], 1)

    def test_unknown_backend_rejected(self):
        with self.assertRaises(PersistentCacheError):
            PersistentCache(self.db, backend="redis")

    def test_duckdb_optional(self):
        try:
            import duckdb  # noqa: F401
        except ImportError:
            # 未安装 duckdb：应警告并降级到 sqlite，而不是抛异常中断
            c = PersistentCache(self.db, backend="duckdb")
            self.assertEqual(c.backend, "sqlite")
            self.assertTrue(c.stats()["downgraded"])
            c.set("k", {"v": 1})
            self.assertEqual(c.get("k"), {"v": 1})
            c.close()
            # 沿用默认 .duckdb 路径时，应切到 .sqlite3
            c = PersistentCache(default_db_path("duckdb"), backend="duckdb")
            self.assertTrue(c.db_path.endswith("qrisk-cache.sqlite3"))
            c.close()
        else:
            db = Path(self._tmp.name) / "cache.duckdb"
            c = PersistentCache(db, backend="duckdb", ttl=100)
            self.assertEqual(c.backend, "duckdb")
            self.assertFalse(c.stats()["downgraded"])
            c.set("k", {"v": [1, 2]})
            self.assertEqual(c.get("k"), {"v": [1, 2]})
            c.close()


if __name__ == "__main__":
    unittest.main()
