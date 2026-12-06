"""命令行入口：qrisk <address> [--chain auto|btc|eth]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .btc import DEFAULT_ESPLORA, scan_btc
from .cache import CACHE, MemoryCache
from .confidence import assess as assess_confidence
from .eth import DEFAULT_RPC, scan_eth
from .log import set_level
from .migration import recommendations
from .models import ScanResult
from .pcache import PersistentCache, default_db_path
from .report import DISCLAIMER, render_markdown, render_terminal
from .utils import validate_eth_address


class InvalidAddressError(ValueError):
    """无法识别或校验失败的链地址。"""


def detect_chain(address: str) -> str:
    """严格识别链类型：0x+40hex → ETH；合法 BTC 前缀 → BTC；否则拒绝。"""
    a = address.strip()
    if a.lower().startswith("0x"):
        validate_eth_address(a)  # 不合格会抛 ValueError
        return "eth"
    if a[0] in "13" or a.lower().startswith(("bc1", "tb1", "bcrt1")):
        return "btc"
    raise InvalidAddressError(
        f"无法识别地址类型：{address[:24]!r}（应为 0x... 的 ETH 地址或 BTC 的 1/3/bc1 地址）"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qrisk",
        description="链上量子风险扫描工具 — 识别公钥已上链且仍有资产的地址（研究用途）",
        epilog="注意：本工具不存储私钥、不构造交易、不预测攻击时间。",
    )
    parser.add_argument("address", help="BTC 或 ETH 地址")
    parser.add_argument("--chain", choices=["auto", "btc", "eth"], default="auto")
    parser.add_argument("--md", metavar="FILE", help="导出 Markdown 报告到指定文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整结果")
    parser.add_argument("--max-tx", type=int, default=300, help="最多扫描的交易数（默认 300）")
    parser.add_argument("--rpc", default=DEFAULT_RPC, help="以太坊 RPC 端点")
    parser.add_argument("--esplora", default=DEFAULT_ESPLORA, help="Esplora API 基址")
    parser.add_argument("--timeout", type=int, default=25, help="单次请求超时（秒）")
    parser.add_argument(
        "--offchain-sig-hint",
        action="store_true",
        help="ETH：已知该 EOA 曾签名链下消息（EIP-191/712），按中风险线索评估",
    )
    parser.add_argument("--no-cache", action="store_true", help="禁用缓存（每次都重新请求）")
    parser.add_argument("--cache-stats", action="store_true", help="输出缓存命中统计到 stderr")
    parser.add_argument("--cache-ttl", type=int, default=300, help="缓存 TTL 秒数（默认 300）")
    parser.add_argument("--cache-size", type=int, default=512, help="缓存最大条目数（默认 512）")
    parser.add_argument(
        "--persist-cache", action="store_true",
        help="启用磁盘持久缓存（跨进程复用结果；默认 SQLite）",
    )
    parser.add_argument(
        "--cache-db", metavar="PATH", default="",
        help="持久缓存数据库路径（默认 ~/.cache/qrisk/ 下，按后端命名）",
    )
    parser.add_argument(
        "--cache-backend", choices=["sqlite", "duckdb"], default="sqlite",
        help="持久缓存后端（默认 sqlite；duckdb 需 pip install duckdb）",
    )
    log_group = parser.add_mutually_exclusive_group()
    log_group.add_argument("--verbose", action="store_true", help="输出调试信息（请求/缓存命中）到 stderr")
    log_group.add_argument("--quiet", action="store_true", help="静默模式：仅输出报告结果与错误")
    return parser


def build_cache_parser() -> argparse.ArgumentParser:
    """qrisk cache <action> —— 缓存管理子命令（不触发任何扫描）。"""
    parser = argparse.ArgumentParser(
        prog="qrisk cache",
        description="管理磁盘持久缓存（qrisk v0.2）",
        epilog="仅删除本地缓存文件，不影响链上数据；不接触私钥、不构造交易。",
    )
    sub = parser.add_subparsers(dest="action", required=True)
    clear = sub.add_parser("clear", help="清理持久缓存")
    clear.add_argument(
        "--cache-db", metavar="PATH", default="",
        help="只删除指定缓存文件（默认删除当前后端的默认文件）",
    )
    clear.add_argument(
        "--cache-backend", choices=["sqlite", "duckdb"], default="sqlite",
        help="选择默认缓存文件路径对应的后端（默认 sqlite）",
    )
    clear.add_argument(
        "--all", action="store_true",
        help="删除所有默认缓存文件（sqlite + duckdb 各一个）",
    )
    return parser


def handle_cache_command(argv: list[str]) -> int:
    """处理 `qrisk cache ...`，返回退出码。"""
    args = build_cache_parser().parse_args(argv)
    from .log import error

    if args.action == "clear":
        if args.all:
            paths = [
                Path(default_db_path(b)).expanduser()
                for b in ("sqlite", "duckdb")
            ]
        elif args.cache_db:
            paths = [Path(args.cache_db).expanduser()]
        else:
            paths = [Path(default_db_path(args.cache_backend)).expanduser()]

        removed = 0
        for p in paths:
            if not p.exists():
                print(f"[cache clear] 不存在，跳过：{p}")
                continue
            try:
                p.unlink()
                removed += 1
                print(f"[cache clear] 已删除：{p}")
            except OSError as exc:
                error(f"删除失败 {p}：{exc}")
                return 2
        print(f"[cache clear] 完成，删除 {removed} 个缓存文件。")
        return 0

    error(f"未知缓存操作：{args.action}")
    return 2


def main() -> int:
    # 子命令分发：qrisk cache clear ... 不经过地址扫描
    if len(sys.argv) > 1 and sys.argv[1] == "cache":
        return handle_cache_command(sys.argv[2:])

    args = build_parser().parse_args()
    address = args.address.strip()

    set_level("verbose" if args.verbose else ("quiet" if args.quiet else "normal"))

    # v0.2：可选磁盘持久缓存；未启用时沿用内存缓存，默认 300/512 行为不变。
    try:
        if args.persist_cache:
            db_path = args.cache_db or default_db_path(args.cache_backend)
            cache = PersistentCache(
                db_path,
                backend=args.cache_backend,
                ttl=args.cache_ttl,
                maxsize=args.cache_size,
                enabled=not args.no_cache,
            )
        else:
            cache = MemoryCache(
                ttl=args.cache_ttl,
                maxsize=args.cache_size,
                enabled=not args.no_cache,
            )
    except Exception as exc:
        from .log import error
        error(f"缓存初始化失败：{exc}")
        return 2

    # 入口即校验地址合法性，非法输入直接友好报错（退出码 2）
    from .utils import address_script
    try:
        if args.chain == "btc":
            address_script(address)
            chain = "btc"
        elif args.chain == "eth":
            validate_eth_address(address)
            chain = "eth"
        else:
            chain = detect_chain(address)
            # detect_chain 只做前缀识别，这里补一次完整性校验
            if chain == "btc":
                address_script(address)
    except ValueError as exc:
        from .log import error
        error(f"地址校验失败：{exc}")
        return 2

    try:
        if chain == "btc":
            result: ScanResult = scan_btc(
                address, esplora=args.esplora, timeout=args.timeout,
                max_tx=args.max_tx, cache=cache,
            )
        else:
            result = scan_eth(
                address,
                rpc=args.rpc,
                timeout=args.timeout,
                max_tx=min(args.max_tx, 100),
                offchain_sig_hint=args.offchain_sig_hint,
                cache=cache,
            )
    except Exception as exc:
        from .log import error
        error(f"扫描失败：{exc}")
        return 2

    if args.cache_stats:
        print(f"[缓存统计] {cache.stats()}", file=sys.stderr)

    if args.json:
        print(
            json.dumps(
                {
                    "chain": result.chain,
                    "address": result.address,
                    "address_type": result.address_type,
                    "risk": result.risk.value,
                    "risk_label": result.risk.label,
                    "has_balance": result.has_balance,
                    "balance_desc": result.balance_desc,
                    "tx_scanned": result.tx_scanned,
                    "evidence_incomplete": result.evidence_incomplete,
                    "offchain_sig_hint": result.offchain_sig_hint,
                    "scanned_at": result.scanned_at,
                    "exposures": [e.as_dict() for e in result.exposures],
                    "notes": result.notes,
                    "confidence": assess_confidence(result).as_dict(),
                    "migration_tips": [t.as_dict() for t in recommendations(result)],
                    "disclaimer": DISCLAIMER,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_terminal(result))

    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_markdown(result))
        print(f"Markdown 报告已保存：{args.md}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
