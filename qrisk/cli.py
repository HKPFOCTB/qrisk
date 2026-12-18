"""命令行入口：qrisk <address> [--chain auto|btc|eth]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__ as QRISK_VERSION
from . import slog
from .cache import MemoryCache
from .config import ConfigError, load_config
from .log import set_level
from .models import ScanResult
from .pcache import PersistentCache, default_db_path
from .report import render_markdown, render_terminal, result_payload
from .scan import InvalidAddressError, detect_chain, resolve_chain, scan_address
from .sources import DataSourceUnavailableError, EndpointPool

__all__ = [
    "main",
    "build_parser",
    "detect_chain",
    "InvalidAddressError",
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qrisk",
        description="链上量子风险扫描工具 — 识别公钥已上链且仍有资产的地址（研究用途）",
        epilog="注意：本工具不存储私钥、不构造交易、不预测攻击时间。",
    )
    parser.add_argument("address", help="BTC 或 ETH 地址")
    parser.add_argument("--version", action="version", version=f"qrisk {QRISK_VERSION}")
    parser.add_argument("--chain", choices=["auto", "btc", "eth"], default="auto")
    parser.add_argument("--md", metavar="FILE", help="导出 Markdown 报告到指定文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整结果")
    parser.add_argument(
        "--audit-pack", metavar="PATH", default="",
        help="导出审计级证据包 ZIP（显式开关；含证据快照、数据源标识、版本三元组与哈希）",
    )
    parser.add_argument("--max-tx", type=int, default=300, help="最多扫描的交易数（默认 300）")
    parser.add_argument("--rpc", default=None, help="以太坊 RPC 端点（默认取配置）")
    parser.add_argument("--esplora", default=None, help="Esplora API 基址（默认取配置）")
    parser.add_argument("--timeout", type=int, default=None, help="单次请求超时秒（默认取配置 25）")
    parser.add_argument(
        "--config", metavar="PATH", default="",
        help="指定 TOML 配置文件（默认查找 ./qrisk.toml；环境变量 QRISK_* 优先）",
    )
    parser.add_argument(
        "--offchain-sig-hint",
        action="store_true",
        help="ETH：已知该 EOA 曾签名链下消息（EIP-191/712），按中风险线索评估",
    )
    parser.add_argument("--no-cache", action="store_true", help="禁用缓存（每次都重新请求）")
    parser.add_argument("--cache-stats", action="store_true", help="输出缓存命中统计到 stderr")
    parser.add_argument("--cache-ttl", type=int, default=None, help="缓存 TTL 秒数（默认取配置 300）")
    parser.add_argument("--cache-size", type=int, default=None, help="缓存最大条目数（默认取配置 512）")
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
    parser.add_argument(
        "--log-file", metavar="PATH", default="",
        help="结构化 JSON Lines 日志写入文件（显式开关；默认不落盘、不打印）",
    )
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


# config show 展示用的分组键 → Config 字段名（用于标注来源）
_DISPLAY_ORIGIN = {
    "workers": "batch_workers",
    "delay": "batch_delay",
    "ttl": "cache_ttl",
    "size": "cache_size",
    "rate_limit_enabled": "web_rate_limit_enabled",
    "min_interval": "web_min_interval",
    "multi_source": "multi_source_enabled",
}


def build_config_parser() -> argparse.ArgumentParser:
    """qrisk config show —— 打印当前生效配置（不发起任何网络请求）。"""
    parser = argparse.ArgumentParser(
        prog="qrisk config",
        description="查看当前生效配置：内置默认 → ./qrisk.toml → QRISK_* 环境变量",
        epilog="配置文件只影响参数；多源与持久化均为显式开关，详见 README 风险提示。",
    )
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("show", help="打印当前生效配置")
    show.add_argument("--config", metavar="PATH", default="", help="指定 TOML 配置文件")
    show.add_argument("--json", action="store_true", help="以 JSON 输出")
    return parser


def handle_config_command(argv: list[str]) -> int:
    args = build_config_parser().parse_args(argv)
    from .log import error

    try:
        cfg = load_config(path=args.config or None)
    except ConfigError as exc:
        error(f"配置加载失败：{exc}")
        return 2

    data = cfg.as_dict()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    print(f"生效配置文件：{data['config_file']}")
    for group in ("sources", "network", "batch", "web", "cache", "features"):
        print(f"\n[{group}]")
        for key, value in data[group].items():
            origin = data["origins"].get(_DISPLAY_ORIGIN.get(key, key), "default")
            mark = f"  ({origin})" if origin != "default" else ""
            print(f"  {key:24s} = {value}{mark}")
    print("\n来源标注：未标注 = 内置默认；file = 配置文件；env = 环境变量。")
    return 0


def build_web_parser() -> argparse.ArgumentParser:
    """qrisk web —— 本地 Web 演示（只监听 127.0.0.1，不面向公网）。"""
    parser = argparse.ArgumentParser(
        prog="qrisk web",
        description="启动本地 Web 演示（仅绑定 127.0.0.1，禁止公网暴露）",
        epilog="注意：仅供本机单次、少量地址演示，未做生产级防护与并发设计。",
    )
    parser.add_argument("--port", type=int, default=8000, help="本地端口（默认 8000）")
    parser.add_argument(
        "--min-interval", type=float, default=None,
        help="两次扫描的最小间隔秒数（默认取配置 web.min_interval = 1.0，仅防误刷）",
    )
    parser.add_argument("--timeout", type=int, default=25, help="单次上游请求超时（秒，默认 25）")
    parser.add_argument("--max-tx", type=int, default=300, help="最多扫描的交易数（默认 300）")
    parser.add_argument(
        "--log-file", metavar="PATH", default="",
        help="结构化 JSON Lines 日志写入文件（显式开关；默认不落盘）",
    )
    return parser


def handle_web_command(argv: list[str]) -> int:
    """处理 `qrisk web ...`，阻塞运行本地服务。"""
    args = build_web_parser().parse_args(argv)
    if not 1 <= args.port <= 65535:
        print(f"[web] 端口超出范围：{args.port}（应在 1-65535）", file=sys.stderr)
        return 2
    try:
        cfg = load_config()
    except ConfigError as exc:
        print(f"[web] 配置加载失败：{exc}", file=sys.stderr)
        return 2
    slog.configure(level="info", path=args.log_file or None)
    # Web 限流是配置里的单独开关：关闭等价于取消最小间隔（单飞互斥仍保留）
    min_interval = (
        args.min_interval if args.min_interval is not None
        else (cfg.web_min_interval if cfg.web_rate_limit_enabled else 0.0)
    )
    if min_interval < 0:
        print("[web] --min-interval 不能为负数", file=sys.stderr)
        return 2

    try:
        from .web import serve
    except ImportError as exc:
        print(
            f"[web] 缺少 Web 依赖：{exc}\n"
            "      请先安装：pip install fastapi uvicorn",
            file=sys.stderr,
        )
        return 2

    pool = None
    if cfg.multi_source_enabled:
        from .cache import MemoryCache
        pool = EndpointPool(cfg, cache=MemoryCache())

    return serve(
        port=args.port,
        min_interval=min_interval,
        timeout=args.timeout,
        max_tx=args.max_tx,
        pool=pool,
    )


def handle_contract_command(argv: list[str]) -> int:
    """v0.4 S3：打印 SDK 契约快照校验结果（不触发任何扫描）。"""
    import argparse
    p = argparse.ArgumentParser(prog="qrisk contract", description="校验 SDK 契约快照")
    p.parse_args(argv)
    from .api import versions
    from .contract import verify_contract
    try:
        result = verify_contract()
    except ValueError as exc:
        print(f"[contract] 契约校验失败：{exc}", file=sys.stderr)
        return 2
    for k, v in versions().items():
        print(f"  {k:20s} = {v}")
    print(f"  contract              = OK ({result['checks']} 项冻结校验通过)")
    return 0


def main() -> int:
    # 子命令分发：qrisk cache / web / config / batch / contract 不经过单地址扫描
    if len(sys.argv) > 1 and sys.argv[1] == "contract":
        return handle_contract_command(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "cache":
        return handle_cache_command(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "web":
        return handle_web_command(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "config":
        return handle_config_command(sys.argv[2:])
    if len(sys.argv) > 1 and sys.argv[1] == "batch":
        from .batch import main as batch_main
        return batch_main(sys.argv[2:])

    args = build_parser().parse_args()
    address = args.address.strip()

    set_level("verbose" if args.verbose else ("quiet" if args.quiet else "normal"))
    slog.configure(level="debug" if args.verbose else "info",
                   console=args.verbose, path=args.log_file or None)

    # v0.3 任务 34：未显式指定的参数取配置值（无配置时与 v0.2 硬编码完全一致）
    try:
        cfg = load_config(path=args.config or None)
    except ConfigError as exc:
        from .log import error
        error(f"配置加载失败：{exc}")
        return 2
    timeout = args.timeout if args.timeout is not None else cfg.timeout
    cache_ttl = args.cache_ttl if args.cache_ttl is not None else cfg.cache_ttl
    cache_size = args.cache_size if args.cache_size is not None else cfg.cache_size
    esplora = args.esplora or cfg.esplora[0]
    rpc = args.rpc or cfg.evm_rpc[0]

    # v0.2：可选磁盘持久缓存；未启用时沿用内存缓存，默认 300/512 行为不变。
    try:
        if args.persist_cache:
            db_path = args.cache_db or default_db_path(args.cache_backend)
            cache = PersistentCache(
                db_path,
                backend=args.cache_backend,
                ttl=cache_ttl,
                maxsize=cache_size,
                enabled=not args.no_cache,
            )
        else:
            cache = MemoryCache(
                ttl=cache_ttl,
                maxsize=cache_size,
                enabled=not args.no_cache,
            )
    except Exception as exc:
        from .log import error
        error(f"缓存初始化失败：{exc}")
        return 2

    # 入口即校验地址合法性，非法输入直接友好报错（退出码 2）
    try:
        resolve_chain(address, args.chain)
    except ValueError as exc:
        from .log import error
        slog.warning("address_validation_failed", address=address, error=str(exc))
        error(f"地址校验失败：{exc}")
        return 2

    # v0.3 任务 35：多源为显式开关，关闭时 pool=None，扫描路径与 v0.2 一致
    pool = EndpointPool(cfg, cache=cache) if cfg.multi_source_enabled else None

    try:
        result: ScanResult = scan_address(
            address,
            args.chain,
            esplora=esplora,
            rpc=rpc,
            timeout=timeout,
            max_tx=args.max_tx,
            offchain_sig_hint=args.offchain_sig_hint,
            cache=cache,
            pool=pool,
        )
    except DataSourceUnavailableError as exc:
        from .log import error
        error(f"数据源不可用：{exc}")
        return 2
    except Exception as exc:
        from .log import error
        error(f"扫描失败：{exc}")
        return 2

    if args.cache_stats:
        print(f"[缓存统计] {cache.stats()}", file=sys.stderr)

    if args.json:
        print(json.dumps(result_payload(result), ensure_ascii=False, indent=2))
    else:
        print(render_terminal(result))

    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_markdown(result))
        print(f"Markdown 报告已保存：{args.md}")

    # v0.4 S4：审计包为显式开关，默认不落盘；失败给出明确错误，不静默吞掉
    if args.audit_pack:
        from .auditpack import build_audit_pack
        try:
            pack = build_audit_pack(
                result,
                args.audit_pack,
                params={
                    "chain": args.chain, "max_tx": args.max_tx, "timeout": timeout,
                    "esplora": esplora, "rpc": rpc,
                    "offchain_sig_hint": args.offchain_sig_hint,
                    "config_file": cfg.config_file or "(内置默认)",
                    "persist_cache": args.persist_cache,
                    "multi_source": cfg.multi_source_enabled,
                },
                sources={
                    "mode": "multi_source" if pool else "single_source",
                    "primary": {"esplora": esplora, "evm_rpc": rpc,
                                "blockchair": cfg.blockchair},
                    "endpoints": pool.summary() if pool else [],
                    "disagreements": list(result.source_disagreements),
                },
            )
            # 提示走 stderr：保证 `--json --audit-pack` 组合下 stdout 仍是纯 JSON
            print(f"审计包已保存：{pack['path']}（result_hash={pack['result_hash'][:16]}…）",
                  file=sys.stderr)
        except Exception as exc:
            from .log import error
            error(f"审计包生成失败：{exc}")
            return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
