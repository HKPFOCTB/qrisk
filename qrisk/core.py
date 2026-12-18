"""核心库（v0.4 S2）：零网络、零配置、无副作用的纯函数层。

本层是「拆出独立核心库」的实际落点。下游若已有自己的链上数据与索引，
可以只装核心依赖、完全离线地得到与 qrisk 一致的判定、置信度、建议与载荷。

实现方式刻意选择**再导出（re-export）**：``risk`` / ``confidence`` /
``migration`` / ``report`` / ``ruleset`` 的实现位置一个都不动，13 条风险规则
与 ``result_payload()`` 保持唯一实现。这样既有导入路径与 109 项单测零回归。

地址识别 / 校验三个符号的实现从 ``scan.py`` 搬到这里（``scan.py`` 再导出
保持兼容），使本层不依赖任何在线扫描模块。
"""
from __future__ import annotations

from dataclasses import dataclass

from .confidence import EvidenceFactor
from .confidence import ConfidenceAssessment
from .confidence import assess as assess_confidence
from .errors import QRiskError, SDKContractError
from .migration import MigrationTip, recommendations
from .models import Exposure, RiskLevel, ScanResult
from .report import DISCLAIMER, render_markdown, render_terminal, result_payload
from .risk import assess_btc, assess_eth
from .ruleset import RULESET_VERSION, assert_ruleset_match, validate_ruleset
from .utils import address_script, bech32_decode, validate_eth_address


class InvalidAddressError(QRiskError, ValueError):
    """无法识别或校验失败的链地址。"""


@dataclass(frozen=True)
class AddressInfo:
    """地址校验结果（公开数据契约，字段只增不减）。

    ``address_type`` / ``witness_version`` 仅对 BTC 给出：ETH 的 EOA / 合约
    区分需要在线数据，不在离线校验阶段猜测。
    """

    address: str
    chain: str
    address_type: str = ""
    witness_version: int | None = None
    valid: bool = True
    reason: str = ""


def detect_chain(address: str) -> str:
    """严格识别链类型：0x+40hex → ETH；合法 BTC 前缀 → BTC；否则拒绝。"""
    a = address.strip()
    if a.lower().startswith("0x"):
        validate_eth_address(a)  # 不合格会抛 ValueError
        return "eth"
    if a and a[0] in "13" or a.lower().startswith(("bc1", "tb1", "bcrt1")):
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


def validate_address(
    address: str, chain: str = "auto", strict: bool = True
) -> AddressInfo:
    """离线校验地址并返回结构化结果。

    ``strict=True``（默认）: 失败抛 ``InvalidAddressError``，与 CLI / Web 行为一致；
    ``strict=False``: 不抛异常，返回 ``valid=False`` 与原因，便于批量导入逐条收集错误。

    复用 ``resolve_chain()``，不另写一套前缀判断。
    """
    a = address.strip()
    try:
        resolved = resolve_chain(a, chain)
    except (ValueError, QRiskError) as exc:
        if strict:
            raise InvalidAddressError(str(exc)) from exc
        return AddressInfo(address=a, chain="", valid=False, reason=str(exc))

    atype, wv = "", None
    if resolved == "btc":
        atype = address_script(a)[0]
        if a.lower().startswith(("bc1", "tb1", "bcrt1")):
            wv = bech32_decode(a)[0]
    return AddressInfo(address=a, chain=resolved, address_type=atype,
                        witness_version=wv, valid=True)


__all__ = [
    # 校验与解析
    "validate_address", "AddressInfo", "detect_chain", "resolve_chain",
    "address_script", "bech32_decode", "validate_eth_address",
    # 判定
    "assess_btc", "assess_eth",
    # 解释
    "assess_confidence", "ConfidenceAssessment", "EvidenceFactor",
    "recommendations", "MigrationTip",
    # 序列化
    "result_payload", "render_terminal", "render_markdown", "DISCLAIMER",
    "assert_ruleset_match", "validate_ruleset", "RULESET_VERSION",
    # 类型与异常
    "ScanResult", "Exposure", "RiskLevel",
    "QRiskError", "SDKContractError", "InvalidAddressError",
]
