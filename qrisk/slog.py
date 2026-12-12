"""结构化日志（v0.3 任务 38）：可排查、独立可控、不污染普通报告。

与 `log.py` 的区别：
- `log.py` 管**面向用户的终端输出**（normal / verbose / quiet），行为保持不变；
- 本模块管**机器可读的观测日志**，每条为一行 JSON，含
  `ts / level / event / address / source / ...`。

默认状态：级别 `info`，**不写终端、不写文件**（正常扫描零额外打印）。
只有显式开关才输出：
- `--verbose` → 级别 debug + 结构化日志写 stderr；
- `--log-file PATH` → 追加写入 JSON Lines 文件（显式落盘，文档需提示）。

日志级别：debug / info / warning / error。网络异常、数据源降级、地址校验失败、
缓存命中/失效、Web 内部异常都会带地址与数据源标识。
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LEVELS = {"debug": 10, "info": 20, "warning": 30, "error": 40}


class StructuredLogger:
    """线程安全的 JSON Lines 记录器。"""

    def __init__(self, level: str = "info", *, console: bool = False, path: str | Path | None = None):
        self.level = level if level in _LEVELS else "info"
        self.console = console
        self.path = Path(path) if path else None
        self._lock = threading.Lock()

    def emit(self, level: str, event: str, **fields: Any) -> None:
        if _LEVELS.get(level, 20) < _LEVELS[self.level]:
            return
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "level": level,
            "event": event,
        }
        # address / source 提升为顶层字段，便于按地址与端点检索
        for key in ("address", "source"):
            if fields.get(key):
                record[key] = fields.pop(key)
        record.update(fields)
        line = json.dumps(record, ensure_ascii=False, default=str)
        with self._lock:
            if self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    with self.path.open("a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except OSError:
                    pass  # 观测通道绝不影响主流程
            if self.console:
                print(line, file=sys.stderr)


_LOGGER = StructuredLogger()


def configure(level: str = "info", *, console: bool = False, path: str | Path | None = None) -> StructuredLogger:
    """配置全局结构化日志（由 CLI / Web / batch 入口调用一次）。"""
    global _LOGGER
    _LOGGER = StructuredLogger(level, console=console, path=path)
    return _LOGGER


def get_logger() -> StructuredLogger:
    return _LOGGER


def debug(event: str, **fields: Any) -> None:
    _LOGGER.emit("debug", event, **fields)


def info(event: str, **fields: Any) -> None:
    _LOGGER.emit("info", event, **fields)


def warning(event: str, **fields: Any) -> None:
    _LOGGER.emit("warning", event, **fields)


def error(event: str, **fields: Any) -> None:
    _LOGGER.emit("error", event, **fields)
