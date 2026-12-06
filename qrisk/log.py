"""轻量日志分级：normal / verbose / quiet。

不引入 logging 配置的复杂度，仅用一个全局级别 + 三个打印函数。
默认 normal：只输出报告正文与关键错误；
verbose：额外输出请求端点、缓存命中、证据提取过程（stderr，不污染 JSON/报告）；
quiet：抑制所有非错误输出（错误始终到 stderr）。
"""
from __future__ import annotations

import sys

LEVEL = "normal"  # normal | verbose | quiet


def set_level(level: str) -> None:
    global LEVEL
    if level not in ("normal", "verbose", "quiet"):
        raise ValueError(f"未知日志级别: {level}")
    LEVEL = level


def get_level() -> str:
    return LEVEL


def debug(msg: str) -> None:
    """仅 verbose 输出到 stderr。"""
    if LEVEL == "verbose":
        print(f"[DEBUG] {msg}", file=sys.stderr)


def info(msg: str) -> None:
    """normal / verbose 输出到 stderr（区别于 stdout 的报告正文）。"""
    if LEVEL != "quiet":
        print(msg, file=sys.stderr)


def warn(msg: str) -> None:
    """警告始终输出，quiet 下也不抑制（安全相关）。"""
    print(f"[WARN] {msg}", file=sys.stderr)


def error(msg: str) -> None:
    """错误始终输出到 stderr。"""
    print(f"[ERROR] {msg}", file=sys.stderr)
