"""qrisk — 链上量子风险扫描工具（研究用途）。

不接触私钥、不构造交易、不预测攻击时间。

v0.4：``__init__`` 只做公开 API 面的再导出，不实现判定逻辑，也不导入
web / batch 等可选依赖，保证只安装核心依赖时 ``import qrisk`` 可用。
稳定门面见 ``qrisk.api``，纯函数核心库见 ``qrisk.core``。
"""

__version__ = "0.4.0"

from .api import SDK_API_VERSION
from .core import AddressInfo, validate_address
from .errors import QRiskError, SDKContractError
from .models import RiskLevel, ScanResult
from .report import result_payload
from .ruleset import RULESET_VERSION, assert_ruleset_match
from .scan import InvalidAddressError, detect_chain, resolve_chain, scan_address

__all__ = [
    "__version__",
    "SDK_API_VERSION",
    "RULESET_VERSION",
    "ScanResult",
    "RiskLevel",
    "AddressInfo",
    "detect_chain",
    "resolve_chain",
    "validate_address",
    "scan_address",
    "result_payload",
    "assert_ruleset_match",
    "InvalidAddressError",
    "QRiskError",
    "SDKContractError",
]
