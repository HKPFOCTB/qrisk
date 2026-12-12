"""进程内内存缓存：避免批量/重复扫描时对同一 URL 反复请求。

设计要点：
- 带 TTL（默认 300 秒）与容量上限（默认 512 条），超出时淘汰最旧条目；
- 只缓存成功的响应，错误/异常不入库；
- 模块级共享实例 CACHE，供 btc / eth 扫描器默认使用；
- 纯内存、不落盘，进程退出即失效；磁盘场景用 pcache.PersistentCache。

统计口径（与 PersistentCache 一致）：
- hits：命中；misses：未命中总数（含过期）；expired：其中因过期失效的次数；
- evictions：因超出容量被 LRU 淘汰的条目数。

本模块不接触私钥、不构造交易。
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict
from typing import Any

from . import slog
from .log import debug


class MemoryCache:
    """线程安全的 LRU + TTL 内存缓存。"""

    def __init__(self, ttl: int = 300, maxsize: int = 512, enabled: bool = True):
        self.ttl = ttl
        self.maxsize = maxsize
        self.enabled = enabled
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0
        self.misses = 0
        self.expired = 0
        self.evictions = 0

    def get(self, key: str) -> Any | None:
        if not self.enabled:
            return None
        with self._lock:
            item = self._store.get(key)
            source = key.split("|", 1)[0]
            if item is None:
                self.misses += 1
                debug(f"缓存未命中: {key[:90]}")
                slog.debug("cache_miss", source=source, key=key[:120])
                return None
            ts, value = item
            if time.time() - ts > self.ttl:
                del self._store[key]
                self.misses += 1
                self.expired += 1
                debug(f"缓存过期: {key[:90]}")
                slog.debug("cache_expired", source=source, key=key[:120])
                return None
            self._store.move_to_end(key)
            self.hits += 1
            debug(f"缓存命中: {key[:90]}")
            slog.debug("cache_hit", source=source, key=key[:120])
            return value

    def set(self, key: str, value: Any) -> None:
        if not self.enabled:
            return
        with self._lock:
            debug(f"缓存写入: {key[:90]}")
            slog.debug("cache_set", source=key.split("|", 1)[0], key=key[:120])
            self._store[key] = (time.time(), value)
            self._store.move_to_end(key)
            while len(self._store) > self.maxsize:
                self._store.popitem(last=False)
                self.evictions += 1

    def clear(self) -> None:
        with self._lock:
            self._store.clear()
            self.hits = 0
            self.misses = 0
            self.expired = 0
            self.evictions = 0

    def stats(self) -> dict:
        with self._lock:
            total = self.hits + self.misses
            return {
                "backend": "memory",
                "enabled": self.enabled,
                "entries": len(self._store),
                "hits": self.hits,
                "misses": self.misses,
                "expired": self.expired,
                "evictions": self.evictions,
                "hit_rate": f"{self.hits / total:.0%}" if total else "n/a",
            }


# 全局共享实例：同一进程内的多次扫描复用
CACHE = MemoryCache()


def cache_key(base: str, path: str = "", params: dict | None = None) -> str:
    """由端点 + 路径 + 排序后的参数生成稳定 key。"""
    parts = [base.rstrip("/"), path]
    if params:
        parts.append("&".join(f"{k}={v}" for k, v in sorted(params.items())))
    return "|".join(parts)
