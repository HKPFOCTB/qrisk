#!/usr/bin/env python3
"""v0.2 兼容入口：批量逻辑已迁移到 `qrisk/batch.py`（任务 36）。

保留本脚本是为了旧命令不被破坏：参数、逐行 CSV 结构、进度输出与
`qrisk batch` 完全同源（直接调用同一个 main）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk.batch import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
