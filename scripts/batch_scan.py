#!/usr/bin/env python3
"""CSV 批量地址扫描（qrisk v0.2 feature 1）。

输入：CSV 文件，含一列地址（自动识别列名 address / addr / 地址 / 第一列）。
输出：CSV 结果表：address, chain, address_type, risk, risk_label, has_balance,
       balance_desc, tx_scanned, evidence_incomplete, exposure_count,
       exposure_txids, notes, confidence, confidence_note, migration_tips, error

设计要点：
- 完全复用 scan_btc / scan_eth 的判定逻辑，不重复实现任何风险规则；
- 共享一个 MemoryCache 实例（跨地址复用，避免重复请求）；
- 控制并发（--workers）与每线程请求间隔（--delay），防止触发 429；
- 进度输出到 stderr，不污染 stdout 的 CSV 结果；
- 单行失败（非法地址/网络错误）记录为 error 行，不中断整批。

只读公开数据，不接触私钥，不构造交易。
"""
from __future__ import annotations

import argparse
import csv
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk import __version__ as QRISK_VERSION
from qrisk.btc import scan_btc
from qrisk.cache import MemoryCache
from qrisk.cli import detect_chain
from qrisk.confidence import assess as assess_confidence
from qrisk.eth import scan_eth
from qrisk.log import warn
from qrisk.migration import recommendations
from qrisk.pcache import PersistentCache, default_db_path

FIELDS = [
    "address", "chain", "address_type", "risk", "risk_label", "has_balance",
    "balance_desc", "tx_scanned", "evidence_incomplete", "exposure_count",
    "exposure_txids", "notes", "confidence", "confidence_note",
    "migration_tips", "error",
]


def read_addresses(path: Path) -> list[str]:
    """从 CSV 读取地址列：优先常见列名，否则取第一列。"""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            raise ValueError("CSV 无表头")
        cols = {c.lower().strip(): c for c in reader.fieldnames}
        addr_col = None
        for name in ("address", "addr", "地址", "钱包地址"):
            if name in cols:
                addr_col = cols[name]
                break
        if addr_col is None:
            addr_col = reader.fieldnames[0]  # 回退第一列
            warn(f"未找到地址列，使用第一列 '{addr_col}'")
        return [row[addr_col].strip() for row in reader if row.get(addr_col, "").strip()]


def scan_one(
    address: str,
    cache: MemoryCache,
    args: argparse.Namespace,
    rate_lock: threading.Lock,
    state: dict,
) -> dict:
    """扫描单个地址，返回一行结果 dict。"""
    # 全局节奏控制：所有线程共享上次请求时间，保证最小间隔
    with rate_lock:
        now = time.monotonic()
        wait = args.delay - (now - state["last"])
        if wait > 0:
            time.sleep(wait)
        state["last"] = time.monotonic()

    base = {
        "address": address, "chain": "", "address_type": "", "risk": "",
        "risk_label": "", "has_balance": "", "balance_desc": "", "tx_scanned": "",
        "evidence_incomplete": "", "exposure_count": "", "exposure_txids": "",
        "notes": "", "confidence": "", "confidence_note": "",
        "migration_tips": "", "error": "",
    }
    try:
        chain = detect_chain(address)
        if chain == "btc":
            result = scan_btc(
                address, esplora=args.esplora, timeout=args.timeout,
                max_tx=args.max_tx, cache=cache,
            )
        else:
            result = scan_eth(
                address, rpc=args.rpc, timeout=args.timeout,
                max_tx=min(args.max_tx, 100), cache=cache,
            )
        conf = assess_confidence(result)
        base.update({
            "chain": result.chain,
            "address_type": result.address_type,
            "risk": result.risk.value,
            "risk_label": result.risk.label,
            "has_balance": result.has_balance,
            "balance_desc": result.balance_desc,
            "tx_scanned": result.tx_scanned,
            "evidence_incomplete": result.evidence_incomplete,
            "exposure_count": len(result.exposures),
            "exposure_txids": "|".join(e.txid for e in result.exposures[:5]),
            "notes": " || ".join(result.notes),
            "confidence": conf.level,
            "confidence_note": conf.summary,
            "migration_tips": " || ".join(
                f"[{t.priority}] {t.title}" for t in recommendations(result)
            ),
        })
    except Exception as exc:
        base["error"] = f"{type(exc).__name__}: {exc}"
    return base


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="batch_scan.py",
        description="qrisk CSV 批量地址扫描（复用单地址判定逻辑，控制并发防限流）",
        epilog="结果写 stdout（CSV），进度/警告写 stderr；不接触私钥、不构造交易。",
    )
    p.add_argument("input", help="输入 CSV 路径（含地址列）")
    p.add_argument("-o", "--output", help="输出 CSV 路径（默认 stdout）")
    p.add_argument("--workers", type=int, default=2, help="并发线程数（默认 2，建议 ≤ 3）")
    p.add_argument("--delay", type=float, default=0.5, help="每线程最小请求间隔秒（默认 0.5）")
    p.add_argument("--max-tx", type=int, default=100, help="每地址最多扫描交易数（默认 100）")
    p.add_argument("--timeout", type=int, default=25, help="单次请求超时秒（默认 25）")
    p.add_argument("--cache-ttl", type=int, default=300, help="缓存 TTL 秒（默认 300）")
    p.add_argument("--cache-size", type=int, default=512, help="缓存最大条目（默认 512）")
    p.add_argument(
        "--persist-cache", action="store_true",
        help="启用磁盘持久缓存（跨进程复用结果；默认 SQLite）",
    )
    p.add_argument(
        "--cache-db", metavar="PATH", default="",
        help="持久缓存数据库路径（默认 ~/.cache/qrisk/ 下，按后端命名）",
    )
    p.add_argument(
        "--cache-backend", choices=["sqlite", "duckdb"], default="sqlite",
        help="持久缓存后端（默认 sqlite；duckdb 需 pip install duckdb）",
    )
    p.add_argument("--rpc", help="ETH RPC 端点")
    p.add_argument("--esplora", help="BTC Esplora 端点")
    p.add_argument("--version", action="version", version=f"qrisk batch {QRISK_VERSION}")
    return p


def main() -> int:
    args = build_parser().parse_args()
    from qrisk.btc import DEFAULT_ESPLORA
    from qrisk.eth import DEFAULT_RPC
    args.rpc = args.rpc or DEFAULT_RPC
    args.esplora = args.esplora or DEFAULT_ESPLORA

    try:
        addresses = read_addresses(Path(args.input))
    except Exception as exc:
        warn(f"读取输入失败: {exc}")
        return 2

    total = len(addresses)
    print(f"[批量扫描] 共 {total} 个地址，并发 {args.workers}，间隔 {args.delay}s", file=sys.stderr)
    if not total:
        warn("无有效地址")
        return 2

    try:
        if args.persist_cache:
            db_path = args.cache_db or default_db_path(args.cache_backend)
            cache = PersistentCache(
                db_path, backend=args.cache_backend,
                ttl=args.cache_ttl, maxsize=args.cache_size,
            )
        else:
            cache = MemoryCache(ttl=args.cache_ttl, maxsize=args.cache_size)
    except Exception as exc:
        warn(f"缓存初始化失败: {exc}")
        return 2
    rate_lock = threading.Lock()
    state = {"last": 0.0}
    rows: list[dict] = []
    done = 0

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {
            pool.submit(scan_one, a, cache, args, rate_lock, state): a for a in addresses
        }
        for fut in as_completed(futures):
            rows.append(fut.result())
            done += 1
            if done % 10 == 0 or done == total:
                print(f"[批量扫描] 进度 {done}/{total}", file=sys.stderr)

    # 保持输入顺序
    index = {a: i for i, a in enumerate(addresses)}
    rows.sort(key=lambda r: index.get(r["address"], 1 << 30))

    out = open(args.output, "w", newline="", encoding="utf-8") if args.output else sys.stdout
    try:
        writer = csv.DictWriter(out, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    finally:
        if args.output:
            out.close()

    errs = sum(1 for r in rows if r["error"])
    print(f"[批量扫描] 完成：{total} 地址，{errs} 失败；缓存 {cache.stats()}", file=sys.stderr)
    if isinstance(cache, PersistentCache):
        cache.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
