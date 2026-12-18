"""qrisk — 链上量子风险扫描工具（研究用途）。

不接触私钥、不构造交易、不预测攻击时间。

v0.4 S1：把 v0.3 已有的稳定符号显式化为公开 API 面并加 ``__all__``。
本层只做再导出，不实现判定逻辑，也不导入 web / batch 等可选依赖，
保证只安装核心依赖时 ``import qrisk`` 可用。

facade（``qrisk.api``）、``SDK_API_VERSION`` 与 ``QRiskError`` 属于 S2，
此处不预先导出尚不存在的符号。
"""

__version__ = "0.3.0"

from .models import RiskLevel, ScanResult
from .report import result_payload
from .ruleset import RULESET_VERSION, assert_ruleset_match
from .scan import InvalidAddressError, detect_chain, resolve_chain, scan_address

__all__ = [
    "__version__",
    "RULESET_VERSION",
    "ScanResult",
    "RiskLevel",
    "detect_chain",
    "resolve_chain",
    "scan_address",
    "result_payload",
    "assert_ruleset_match",
    "InvalidAddressError",
]
