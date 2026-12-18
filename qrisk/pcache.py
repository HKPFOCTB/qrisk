"""磁盘持久缓存：跨进程复用链上查询结果（qrisk v0.2）。

设计要点：
- 接口与 MemoryCache 完全一致（get / set / clear / stats / enabled），
  可直接替换传入 scan_btc / scan_eth 的 cache 参数，扫描器无需改动；
- 缓存值以 JSON 落盘（现有缓存值均为 Esplora / RPC / Blockchair 的
  JSON 响应，天然可序列化）；
- 语义对齐 MemoryCache：TTL 过期失效、按.last_access 的 LRU 容量淘汰；
- 默认 SQLite 后端（Python 标准库，零新增依赖），可选 DuckDB 后端
  （需另行 pip install duckdb；未安装时警告并自动降级到 SQLite，不中断扫描）；
- 线程安全：所有数据库访问由一把可重入锁串行化，连接以
  check_same_thread=False 打开，供批量扫描的线程池共享。

统计口径（与 MemoryCache 一致）：
- hits：命中；misses：未命中总数（含过期）；expired：其中因过期失效的次数；
- evictions：因超出容量被 LRU 淘汰的条目数。

本模块不接触私钥、不构造交易。
"""
from __future__ import annotations

from .errors import QRiskError

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .log import debug, warn


class PersistentCacheError(QRiskError, RuntimeError):
    """持久缓存初始化或后端不可用。"""


def default_db_path(backend: str = "sqlite") -> str:
    """按后端返回默认数据库路径（用户目录，避免污染仓库）。"""
    ext = "sqlite3" if backend == "sqlite" else "duckdb"
    return str(Path.home() / ".cache" / "qrisk" / f"qrisk-cache.{ext}")


class PersistentCache:
    """基于 SQLite / DuckDB 的磁盘缓存，接口对齐 MemoryCache。"""

    _TABLE = "qrisk_cache"

    def __init__(
        self,
        db_path: str | Path,
        backend: str = "sqlite",
        ttl: int = 300,
        maxsize: int = 512,
        enabled: bool = True,
    ):
        if backend not in ("sqlite", "duckdb"):
            raise PersistentCacheError(f"未知缓存后端：{backend!r}（仅支持 sqlite / duckdb）")
        self.backend = backend
        self.ttl = ttl
        self.maxsize = maxsize
        self.enabled = enabled
        self.hits = 0
        self.misses = 0
        self.expired = 0
        self.evictions = 0
        self._lock = threading.RLock()
        self._downgraded = False

        path = Path(db_path).expanduser()

        # DuckDB 是可选依赖：未安装时警告并降级到 SQLite，不中断扫描。
        if backend == "duckdb":
            try:
                import duckdb  # noqa: F401
            except ImportError:
                warn(
                    "DuckDB 未安装（pip install duckdb），已自动降级到 SQLite 后端；扫描继续。"
                )
                backend = "sqlite"
                self._downgraded = True
                # 仅当用户沿用了默认 .duckdb 路径时，才同步切到 .sqlite3，
                # 避免把 SQLite 数据库写进名为 .duckdb 的文件造成困惑。
                if path.name == "qrisk-cache.duckdb":
                    path = path.with_name("qrisk-cache.sqlite3")
        self.backend = backend

        if not enabled:
            self.db_path = str(path)
            self._conn = None
            return

        path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = str(path)

        if backend == "sqlite":
            self._conn = sqlite3.connect(str(path), check_same_thread=False)
        else:
            import duckdb
            self._conn = duckdb.connect(str(path))

        self._create_table()

    def _ddl(self) -> str:
        # DuckDB 的 REAL 是单精度，秒级时间戳精度不足，必须用 DOUBLE
        if self.backend == "duckdb":
            types = ("VARCHAR", "VARCHAR", "DOUBLE", "DOUBLE")
        else:
            types = ("TEXT", "TEXT", "REAL", "REAL")
        return (
            f"CREATE TABLE IF NOT EXISTS {self._TABLE} ("
            f"key {types[0]} PRIMARY KEY, value {types[1]} NOT NULL, "
            f"ts {types[2]} NOT NULL, last_access {types[3]} NOT NULL)"
        )

    def _create_table(self) -> None:
        with self._lock:
            self._conn.execute(self._ddl())
            self._conn.commit()

    def _execute(self, sql: str, params: tuple = ()) -> Any:
        return self._conn.execute(sql, params)

    def get(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        with self._lock:
            row = self._execute(
                f"SELECT value, ts FROM {self._TABLE} WHERE key = ?", (key,)
            ).fetchone()
            if row is None:
                self.misses += 1
                debug(f"持久缓存未命中: {key[:90]}")
                return None
            value_s, ts = row
            if time.time() - ts > self.ttl:
                self._execute(f"DELETE FROM {self._TABLE} WHERE key = ?", (key,))
                self._conn.commit()
                self.misses += 1
                self.expired += 1
                debug(f"持久缓存过期: {key[:90]}")
                return None
            self._execute(
                f"UPDATE {self._TABLE} SET last_access = ? WHERE key = ?",
                (time.time(), key),
            )
            self._conn.commit()
            self.hits += 1
            debug(f"持久缓存命中: {key[:90]}")
            return json.loads(value_s)

    def set(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        with self._lock:
            debug(f"持久缓存写入: {key[:90]}")
            value_s = json.dumps(value, ensure_ascii=False)
            now = time.time()
            # DELETE + INSERT 对 SQLite / DuckDB 均兼容，避免 UPSERT 方言差异
            self._execute(f"DELETE FROM {self._TABLE} WHERE key = ?", (key,))
            self._execute(
                f"INSERT INTO {self._TABLE} (key, value, ts, last_access) VALUES (?, ?, ?, ?)",
                (key, value_s, now, now),
            )
            # LRU 容量淘汰
            count = self._execute(f"SELECT COUNT(*) FROM {self._TABLE}").fetchone()[0]
            if count > self.maxsize:
                excess = count - self.maxsize
                victims = self._execute(
                    f"SELECT key FROM {self._TABLE} ORDER BY last_access ASC LIMIT ?",
                    (excess,),
                ).fetchall()
                for (victim,) in victims:
                    self._execute(f"DELETE FROM {self._TABLE} WHERE key = ?", (victim,))
                self.evictions += len(victims)
            self._conn.commit()

    def clear(self) -> None:
        if not self.enabled:
            return
        with self._lock:
            self._execute(f"DELETE FROM {self._TABLE}")
            self._conn.commit()
            self.hits = 0
            self.misses = 0
            self.expired = 0
            self.evictions = 0

    def stats(self) -> dict:
        with self._lock:
            entries = 0
            if self.enabled:
                entries = self._execute(f"SELECT COUNT(*) FROM {self._TABLE}").fetchone()[0]
            total = self.hits + self.misses
            return {
                "backend": f"persistent:{self.backend}",
                "db_path": self.db_path,
                "downgraded": self._downgraded,
                "enabled": self.enabled,
                "entries": entries,
                "hits": self.hits,
                "misses": self.misses,
                "expired": self.expired,
                "evictions": self.evictions,
                "hit_rate": f"{self.hits / total:.0%}" if total else "n/a",
            }

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None
