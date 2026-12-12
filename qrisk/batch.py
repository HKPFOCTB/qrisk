"""批量扫描核心（v0.3 任务 36）：`qrisk batch` 与 `scripts/batch_scan.py` 共用。

在 v0.2 基础上增加：
- 并发 / 最小请求间隔可由配置控制（--workers / --delay 显式覆盖）；
- `--state` + `--resume` 断点续扫：状态文件记录已完成地址，中断后接着跑；
- `--summary` / `--summary-md` 汇总风险统计报表（JSON / Markdown）；
- `--failed-csv` 单独输出失败地址与原因。

**兼容性红线**：不指定新参数时，逐行 CSV 的列名、顺序、内容与 v0.2 完全一致；
新增输出都是独立的可选文件，旧脚本按列名或按前 16 列位置读取都不受影响。
判定逻辑完全复用 scan_btc / scan_eth（或 scan_address），不重复实现任何风险规则。
只读公开数据，不接触私钥、不构造交易。
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import __version__ as QRISK_VERSION, slog
from .btc import scan_btc
from .cache import MemoryCache
from .config import ConfigError, load_config
from .confidence import assess as assess_confidence
from .eth import scan_eth
from .log import warn
from .migration import recommendations
from .pcache import PersistentCache, default_db_path
from .ruleset import RULESET_VERSION
from .scan import detect_chain, scan_address
from .sources import EndpointPool

# 任务 37：ruleset_version 追加在末尾，原有 16 列的列名与顺序保持不变
FIELDS = [
    "address", "chain", "address_type", "risk", "risk_label", "has_balance",
    "balance_desc", "tx_scanned", "evidence_incomplete", "exposure_count",
    "exposure_txids", "notes", "confidence", "confidence_note",
    "migration_tips", "error", "ruleset_version",
]

STATE_VERSION = 1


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
    pool: EndpointPool | None = None,
) -> dict:
    """扫描单个地址，返回一行结果 dict（列结构恒定）。"""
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
        "migration_tips": "", "error": "", "ruleset_version": RULESET_VERSION,
    }
    try:
        chain = detect_chain(address)
        if pool is not None and pool.enabled:
            result = scan_address(
                address, chain, timeout=args.timeout, max_tx=args.max_tx,
                cache=cache, pool=pool,
            )
        elif chain == "btc":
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
        slog.warning("batch_row_failed", address=address, error=base["error"])
    return base


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="qrisk batch",
        description="qrisk CSV 批量地址扫描（复用单地址判定逻辑，控制并发防限流）",
        epilog="结果写 stdout（CSV），进度/警告写 stderr；不接触私钥、不构造交易。",
    )
    p.add_argument("input", help="输入 CSV 路径（含地址列）")
    p.add_argument("-o", "--output", help="输出 CSV 路径（默认 stdout）")
    p.add_argument("--workers", type=int, default=None, help="并发线程数（默认取配置 batch.workers）")
    p.add_argument("--delay", type=float, default=None, help="最小请求间隔秒（默认取配置 batch.delay）")
    p.add_argument("--max-tx", type=int, default=100, help="每地址最多扫描交易数（默认 100）")
    p.add_argument("--timeout", type=int, default=None, help="单次请求超时秒（默认取配置 network.timeout）")
    p.add_argument("--cache-ttl", type=int, default=None, help="缓存 TTL 秒（默认取配置 cache.ttl）")
    p.add_argument("--cache-size", type=int, default=None, help="缓存最大条目（默认取配置 cache.size）")
    p.add_argument(
        "--persist-cache", action="store_true",
        help="启用磁盘持久缓存（跨进程复用结果；默认 SQLite）",
    )
    p.add_argument("--cache-db", metavar="PATH", default="", help="持久缓存数据库路径")
    p.add_argument(
        "--cache-backend", choices=["sqlite", "duckdb"], default="sqlite",
        help="持久缓存后端（默认 sqlite；duckdb 需 pip install duckdb）",
    )
    p.add_argument("--rpc", help="ETH RPC 端点（默认取配置）")
    p.add_argument("--esplora", help="BTC Esplora 端点（默认取配置）")
    p.add_argument("--config", metavar="PATH", default="", help="指定 TOML 配置文件")
    # --- v0.3 任务 36 新增（全部为显式开关） ---
    p.add_argument(
        "--state", metavar="PATH", default="",
        help="断点续扫状态文件路径（显式开关；不指定则不写状态文件）",
    )
    p.add_argument("--resume", action="store_true", help="从状态文件续扫，跳过已完成地址")
    p.add_argument("--summary", metavar="PATH", default="", help="汇总统计报表 JSON 路径")
    p.add_argument("--summary-md", metavar="PATH", default="", help="汇总统计报表 Markdown 路径")
    p.add_argument("--failed-csv", metavar="PATH", default="", help="失败地址 CSV 路径")
    p.add_argument("--log-file", metavar="PATH", default="",
                   help="结构化 JSON Lines 日志写入文件（显式开关；默认不落盘）")
    p.add_argument("--version", action="version", version=f"qrisk batch {QRISK_VERSION}")
    return p


def _state_path(args: argparse.Namespace) -> Path | None:
    if args.state:
        return Path(args.state)
    if args.resume and args.output:
        return Path(args.output + ".state.json")
    return None


def _load_state(path: Path | None) -> dict:
    if path is None or not path.is_file():
        return {"version": STATE_VERSION, "done": [], "failed": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != STATE_VERSION:
            raise ValueError("状态文件版本不匹配")
        return {"version": STATE_VERSION,
                "done": list(data.get("done", [])), "failed": list(data.get("failed", []))}
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"读取状态文件 {path} 失败：{exc}") from exc


def _save_state(path: Path, state: dict) -> None:
    """原子替换写状态文件，避免中断时留下半截 JSON（由调用方持锁调用）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def summarize(rows: list[dict]) -> dict:
    """批次汇总统计。分母为成功扫描的地址；错误与 UNKNOWN 单列，不并入暴露率。"""
    risk = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}
    confidence: dict[str, int] = {}
    by_chain: dict[str, int] = {}
    errors = 0
    incomplete = 0
    for row in rows:
        if row.get("error"):
            errors += 1
            continue
        r = (row.get("risk") or "").upper()
        if r in risk:
            risk[r] += 1
        c = row.get("confidence") or "unknown"
        confidence[c] = confidence.get(c, 0) + 1
        chain = row.get("chain") or "unknown"
        by_chain[chain] = by_chain.get(chain, 0) + 1
        if row.get("evidence_incomplete") in (True, "True", "true"):
            incomplete += 1
    succeeded = len(rows) - errors
    return {
        "total_rows": len(rows),
        "succeeded": succeeded,
        "errors": errors,
        "risk": risk,
        "confidence": confidence,
        "by_chain": by_chain,
        "evidence_incomplete": incomplete,
        "exposure_rate": (
            f"{risk['HIGH'] / succeeded:.1%}" if succeeded else "n/a"
        ),
        "ruleset_version": RULESET_VERSION,
        "note": "仅本批次样本统计，不代表全网暴露率；结果以自建全节点索引为准。",
    }


def render_summary_md(summary: dict) -> str:
    lines = [
        "# qrisk 批量扫描汇总报告",
        "",
        "> 本报告仅统计**本批次样本**，抽样偏差自负，不代表全网暴露率；结果以自建全节点索引为准。",
        "",
        "| 项目 | 数值 |",
        "| --- | --- |",
        f"| 总行数 | {summary['total_rows']} |",
        f"| 成功扫描 | {summary['succeeded']} |",
        f"| 失败 | {summary['errors']} |",
        f"| 证据不完整 | {summary['evidence_incomplete']} |",
        f"| 规则版本 | `{summary['ruleset_version']}`（见 ruleset-changes.md） |",
        f"| 高风险占比（分母=成功扫描） | {summary['exposure_rate']} |",
        "",
        "## 风险等级分布",
        "",
        "| 等级 | 数量 |",
        "| --- | --- |",
    ]
    for k, v in summary["risk"].items():
        lines.append(f"| {k} | {v} |")
    lines += ["", "## 置信度分布", "", "| 置信等级 | 数量 |", "| --- | --- |"]
    for k, v in sorted(summary["confidence"].items()):
        lines.append(f"| {k} | {v} |")
    lines += ["", "## 按链分组", "", "| 链 | 数量 |", "| --- | --- |"]
    for k, v in sorted(summary["by_chain"].items()):
        lines.append(f"| {k} | {v} |")
    lines += [
        "",
        "## 免责声明（红线）",
        "",
        "1. 评级描述的是**公钥暴露面**，不是被攻击概率；公钥暴露 ≠ 私钥被盗。",
        "2. 本工具仅用于学术与安全研究，不预测量子计算机上线时间。",
        "3. 输出不是正式安全审计报告，不可单独作为资产处置决策依据。",
        "4. 后量子密码（PQC）本身也有密码假设风险，不存在绝对量子安全。",
        "5. 禁止用于攻击、盗窃、资产劫持等非法用途。",
        "",
    ]
    return "\n".join(lines)


def _write_csv(path: str | None, rows: list[dict], append: bool) -> None:
    """写逐行 CSV；append=True 时不重复写表头（续扫场景）。"""
    out = open(path, "a" if append else "w", newline="", encoding="utf-8") if path else sys.stdout
    try:
        writer = csv.DictWriter(out, fieldnames=FIELDS, extrasaction="ignore")
        if not append:
            writer.writeheader()
        writer.writerows(rows)
    finally:
        if path:
            out.close()


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    slog.configure(level="info", path=args.log_file or None)
    try:
        cfg = load_config(path=args.config or None)
    except ConfigError as exc:
        warn(f"配置加载失败: {exc}")
        return 2
    # 显式参数 > 配置 > 内置默认
    args.workers = args.workers if args.workers is not None else cfg.batch_workers
    args.delay = args.delay if args.delay is not None else cfg.batch_delay
    args.timeout = args.timeout if args.timeout is not None else cfg.timeout
    args.cache_ttl = args.cache_ttl if args.cache_ttl is not None else cfg.cache_ttl
    args.cache_size = args.cache_size if args.cache_size is not None else cfg.cache_size
    args.esplora = args.esplora or cfg.esplora[0]
    args.rpc = args.rpc or cfg.evm_rpc[0]

    if not 1 <= args.workers <= 16 or args.delay < 0:
        warn("并发/间隔参数非法（workers 1-16，delay >= 0）")
        return 2

    try:
        addresses = read_addresses(Path(args.input))
        state_path = _state_path(args)
        state = _load_state(state_path)
    except Exception as exc:
        warn(f"读取输入/状态失败: {exc}")
        return 2

    done = set(state["done"])
    pending = [a for a in addresses if a not in done]
    total = len(addresses)
    print(
        f"[批量扫描] 共 {total} 个地址，已完成 {len(done)}，本次待扫 {len(pending)}，"
        f"并发 {args.workers}，间隔 {args.delay}s",
        file=sys.stderr,
    )
    if not pending:
        print("[批量扫描] 无待扫地址（--resume 全部命中状态文件）", file=sys.stderr)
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
    pool = EndpointPool(cfg, cache=cache) if cfg.multi_source_enabled else None

    rate_lock = threading.Lock()
    state_lock = threading.Lock()
    pace = {"last": 0.0}
    rows: list[dict] = []
    completed = 0

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as executor:
        futures = {
            executor.submit(scan_one, a, cache, args, rate_lock, pace, pool): a
            for a in pending
        }
        for fut in as_completed(futures):
            row = fut.result()
            rows.append(row)
            completed += 1
            with state_lock:
                state["done"].append(row["address"])
                if row["error"]:
                    state["failed"].append(row["address"])
                if state_path is not None:
                    _save_state(state_path, state)
            if completed % 10 == 0 or completed == len(pending):
                print(f"[批量扫描] 进度 {completed}/{len(pending)}", file=sys.stderr)

    index = {a: i for i, a in enumerate(pending)}
    rows.sort(key=lambda r: index.get(r["address"], 1 << 30))

    append = bool(args.resume and args.output and Path(args.output).is_file()
                  and Path(args.output).stat().st_size > 0)
    _write_csv(args.output, rows, append)

    if args.failed_csv:
        failed = [r for r in rows if r["error"]]
        with open(args.failed_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["address", "error"], extrasaction="ignore")
            writer.writeheader()
            writer.writerows(failed)
        print(f"[批量扫描] 失败地址已写入 {args.failed_csv}（{len(failed)} 条）", file=sys.stderr)

    if args.summary or args.summary_md:
        summary = summarize(rows)
        if args.summary:
            Path(args.summary).write_text(
                json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(f"[批量扫描] 汇总 JSON 已写入 {args.summary}", file=sys.stderr)
        if args.summary_md:
            Path(args.summary_md).write_text(render_summary_md(summary), encoding="utf-8")
            print(f"[批量扫描] 汇总 Markdown 已写入 {args.summary_md}", file=sys.stderr)

    errs = sum(1 for r in rows if r["error"])
    print(f"[批量扫描] 完成：本次 {len(rows)} 地址，{errs} 失败；缓存 {cache.stats()}",
          file=sys.stderr)
    if isinstance(cache, PersistentCache):
        cache.close()
    return 0
