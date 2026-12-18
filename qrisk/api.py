"""稳定 SDK 门面（v0.4 S2）：对外集成的唯一入口。

只暴露「校验 → 扫描 → 解释 → 序列化」四步与版本常量；任何内部重构
不得改变本模块的签名。判定实现仍在 ``risk`` / ``confidence`` /
``migration``，序列化仍是 ``report.result_payload()``，本模块只做再导出。

``SDK_API_VERSION`` 是**接口契约版本**，与 ``qrisk.__version__``（软件发布版）
和 ``RULESET_VERSION``（判定规则版）互相独立；起始值 0.1.0。
"""
from __future__ import annotations

from . import __version__ as SOFTWARE_VERSION
from .core import (
    AddressInfo,
    ConfidenceAssessment,
    DISCLAIMER,
    EvidenceFactor,
    Exposure,
    InvalidAddressError,
    MigrationTip,
    RiskLevel,
    ScanResult,
    assess_btc,
    assess_confidence,
    assess_eth,
    assert_ruleset_match,
    detect_chain,
    recommendations,
    resolve_chain,
    result_payload,
    validate_address,
)
from .errors import QRiskError, SDKContractError
from .ruleset import RULESET_VERSION
from .scan import scan_address

SDK_API_VERSION = "0.1.0"
SDK_API_UPDATED = "2026-12-18"

__all__ = [
    # 四步
    "validate_address", "detect_chain", "resolve_chain", "scan_address",
    "assess_btc", "assess_eth", "assess_confidence", "recommendations",
    "result_payload", "assert_ruleset_match", "versions",
    # 版本三元组
    "SDK_API_VERSION", "SOFTWARE_VERSION", "RULESET_VERSION", "SDK_API_UPDATED",
    # 公开类型
    "AddressInfo", "ScanResult", "Exposure", "RiskLevel",
    "ConfidenceAssessment", "EvidenceFactor", "MigrationTip",
    # 异常与免责
    "QRiskError", "SDKContractError", "InvalidAddressError", "DISCLAIMER",
]


def versions() -> dict[str, str]:
    """返回三个互相独立的版本号，供审计包 / 报表写入 manifest。"""
    return {
        "software_version": SOFTWARE_VERSION,
        "sdk_api_version": SDK_API_VERSION,
        "ruleset_version": RULESET_VERSION,
    }
