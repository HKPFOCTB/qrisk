"""统一扫描入口：CLI、批量脚本与本地 Web Demo 共用同一套校验与调度逻辑。

设计原则：
- 只做「识别链 → 校验地址 → 调用扫描器」，不复制任何扫描/判定逻辑；
- 风险规则在 risk.py，置信度在 confidence.py，迁移建议在 migration.py，
  本模块不参与任何判定；
- Web 层调用本模块即可，保证与 CLI 结果完全一致。

安全边界：不接触私钥、不构造交易、不做任何资产操作。
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from .btc import DEFAULT_ESPLORA, scan_btc
from .cache import CACHE, MemoryCache
from .eth import DEFAULT_BLOCKCHAIR, DEFAULT_RPC, scan_eth
from .models import RiskLevel, ScanResult
from .utils import address_script, validate_eth_address

if TYPE_CHECKING:
    from .sources import EndpointPool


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


def resolve_chain(address: str, chain: str = "auto") -> str:
    """按显式 chain 或自动识别确定链类型，并做完整性校验。

    校验失败一律抛 ValueError（含 InvalidAddressError），调用方负责转成
    友好的错误提示 / 错误 JSON。
    """
    address = address.strip()
    if not address:
        raise InvalidAddressError("地址为空")

    if chain == "btc":
        address_script(address)
        return "btc"
    if chain == "eth":
        validate_eth_address(address)
        return "eth"

    resolved = detect_chain(address)
    # detect_chain 对 BTC 只做前缀识别，这里补一次 checksum 完整性校验
    if resolved == "btc":
        address_script(address)
    return resolved


def scan_address(
    address: str,
    chain: str = "auto",
    *,
    esplora: str = DEFAULT_ESPLORA,
    rpc: str = DEFAULT_RPC,
    timeout: int = 25,
    max_tx: int = 300,
    offchain_sig_hint: bool = False,
    cache: MemoryCache | None = None,
    pool: EndpointPool | None = None,
) -> ScanResult:
    """校验地址并扫描，返回 ScanResult。

    ETH 的交易上限会被压到 100（与 CLI 行为一致，避免公共 RPC 限流）。
    `pool` 为 None 或 `pool.enabled=False` 时完全沿用 v0.2 单源路径。
    """
    resolved = resolve_chain(address, chain)
    cache = cache or CACHE
    address = address.strip()

    if pool is not None and pool.enabled:
        return _scan_with_pool(
            address, resolved,
            timeout=timeout, max_tx=max_tx,
            offchain_sig_hint=offchain_sig_hint, cache=cache, pool=pool,
        )

    if resolved == "btc":
        return scan_btc(
            address,
            esplora=esplora,
            timeout=timeout,
            max_tx=max_tx,
            cache=cache,
        )
    return scan_eth(
        address,
        rpc=rpc,
        timeout=timeout,
        max_tx=min(max_tx, 100),
        offchain_sig_hint=offchain_sig_hint,
        cache=cache,
    )


def _scan_with_pool(
    address: str,
    chain: str,
    *,
    timeout: int,
    max_tx: int,
    offchain_sig_hint: bool,
    cache: MemoryCache,
    pool: EndpointPool,
) -> ScanResult:
    """多源模式：探测 → 按打分选端点 → 失败熔断切备选 → 交叉比对关键事实。

    绝不因「所有源都挂了」而返回 UNKNOWN 报告：那种情况抛
    DataSourceUnavailableError，由上层转成明确错误。
    """
    from .sources import DataSourceUnavailableError, cross_check

    kind = "esplora" if chain == "btc" else "evm_rpc"
    pool.probe_all(timeout)
    tried: list[str] = []
    result: ScanResult | None = None
    used_url = ""

    for src in pool.candidates(kind):
        try:
            if chain == "btc":
                candidate = scan_btc(
                    address, esplora=src.url, timeout=timeout, max_tx=max_tx, cache=cache,
                )
            else:
                bc = pool.select("blockchair")
                candidate = scan_eth(
                    address,
                    rpc=src.url,
                    blockchair=bc.url if bc else DEFAULT_BLOCKCHAIR,
                    timeout=timeout,
                    max_tx=min(max_tx, 100),
                    offchain_sig_hint=offchain_sig_hint,
                    cache=cache,
                )
        except Exception as exc:
            tried.append(f"{src.name}: {type(exc).__name__}")
            pool.mark_failure(src, str(exc))
            continue
        # UNKNOWN + 证据不完整视为「该数据源没给出可用事实」，切下一个
        if candidate.risk == RiskLevel.UNKNOWN and candidate.evidence_incomplete:
            tried.append(f"{src.name}: 返回 UNKNOWN/证据不完整")
            pool.mark_failure(src, "返回 UNKNOWN/证据不完整")
            continue
        pool.mark_success(src)
        result, used_url = candidate, src.url
        break

    if result is None:
        raise DataSourceUnavailableError(
            f"所有 {kind} 数据源不可用（已尝试 {len(tried)} 个："
            + "；".join(tried) + "）；不输出风险结论，请检查端点或稍后重试。"
        )

    result.source_disagreements = cross_check(
        result, pool, address, chain,
        timeout=timeout, cache=cache, exclude_url=used_url,
    )
    return result
