"""统一扫描入口：CLI、批量脚本与本地 Web Demo 共用同一套校验与调度逻辑。

设计原则：
- 只做「识别链 → 校验地址 → 调用扫描器」，不复制任何扫描/判定逻辑；
- 风险规则在 risk.py，置信度在 confidence.py，迁移建议在 migration.py，
  本模块不参与任何判定；
- Web 层调用本模块即可，保证与 CLI 结果完全一致。

安全边界：不接触私钥、不构造交易、不做任何资产操作。
"""
from __future__ import annotations

from .btc import DEFAULT_ESPLORA, scan_btc
from .cache import CACHE, MemoryCache
from .eth import DEFAULT_RPC, scan_eth
from .models import ScanResult
from .utils import address_script, validate_eth_address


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
) -> ScanResult:
    """校验地址并扫描，返回 ScanResult。

    ETH 的交易上限会被压到 100（与 CLI 行为一致，避免公共 RPC 限流）。
    """
    resolved = resolve_chain(address, chain)
    cache = cache or CACHE
    address = address.strip()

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
