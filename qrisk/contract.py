"""SDK 契约快照与校验（v0.4 S3）。

冻结四类对外承诺：facade 签名形状、公开 dataclass 字段集合、
``result_payload()`` 键集合、``api.__all__``。任何一项变化必须**同步提升**
``SDK_API_VERSION`` 并更新 ``CONTRACT_SNAPSHOT``，否则 ``verify_contract()``
抛 ``SDKContractError``——把「接口悄悄变了」变成启动期可发现的错误。

签名快照只冻结**参数名 / 默认值 / 参数种类**，不冻结类型注解文本，避免
``from __future__ import annotations`` 下的字符串表示差异造成误报。
"""
from __future__ import annotations

import dataclasses
import inspect

from . import api
from .confidence import ConfidenceAssessment, EvidenceFactor
from .core import AddressInfo
from .errors import SDKContractError
from .migration import MigrationTip
from .models import Exposure, ScanResult
from .report import result_payload

_REQUIRED = "<required>"


def _shape(fn) -> list[list[str]]:
    """把签名转成可比较的 [[name, default_repr, kind], ...]。"""
    out = []
    for p in inspect.signature(fn).parameters.values():
        default = _REQUIRED if p.default is inspect.Parameter.empty else repr(p.default)
        out.append([p.name, default, p.kind.name])
    return out


def _fields(cls) -> list[str]:
    return [f.name for f in dataclasses.fields(cls)]


def _sample_result() -> ScanResult:
    """固定样例，只用于取 result_payload() 的键集合；不发起任何网络请求。"""
    from .models import RiskLevel
    return ScanResult(chain="BTC", address="x", address_type="p2pkh",
                      risk=RiskLevel.LOW, has_balance=False, balance_desc="0")


def current_contract() -> dict:
    """从当前代码计算契约快照（形状与 CONTRACT_SNAPSHOT 同构）。"""
    from .core import (
        assess_btc, assess_confidence, assess_eth, assert_ruleset_match,
        detect_chain, recommendations, resolve_chain, validate_address,
    )
    from .scan import scan_address

    fns = {
        "validate_address": validate_address,
        "detect_chain": detect_chain,
        "resolve_chain": resolve_chain,
        "scan_address": scan_address,
        "assess_btc": assess_btc,
        "assess_eth": assess_eth,
        "assess_confidence": assess_confidence,
        "recommendations": recommendations,
        "result_payload": result_payload,
        "assert_ruleset_match": assert_ruleset_match,
    }
    classes = {
        "AddressInfo": AddressInfo, "ScanResult": ScanResult, "Exposure": Exposure,
        "ConfidenceAssessment": ConfidenceAssessment, "EvidenceFactor": EvidenceFactor,
        "MigrationTip": MigrationTip,
    }
    return {
        "sdk_api_version": api.SDK_API_VERSION,
        "api_all": sorted(api.__all__),
        "signatures": {n: _shape(f) for n, f in fns.items()},
        "dataclass_fields": {n: _fields(c) for n, c in classes.items()},
        "payload_keys": sorted(result_payload(_sample_result())),
    }


def _diff(expected, actual, path: str = "") -> list[str]:
    if isinstance(expected, dict) and isinstance(actual, dict):
        out = []
        for k in sorted(set(expected) | set(actual)):
            if k not in expected:
                out.append(f"{path}/{k}: 新增（契约未登记）")
            elif k not in actual:
                out.append(f"{path}/{k}: 缺失")
            else:
                out += _diff(expected[k], actual[k], f"{path}/{k}")
        return out
    if expected != actual:
        return [f"{path}: 期望 {expected!r}，实际 {actual!r}"]
    return []


def verify_contract() -> dict:
    """校验当前代码与冻结契约一致；不一致抛 SDKContractError。

    返回 ``{"ok": True, "sdk_api_version": ..., "checks": <冻结项数量>}``。
    """
    expected = CONTRACT_SNAPSHOT
    actual = current_contract()
    diffs = _diff(expected, actual)
    if diffs:
        raise SDKContractError(
            "SDK 契约与冻结清单不一致（需提升 SDK_API_VERSION 并同步更新 "
            "qrisk/contract.py 的 CONTRACT_SNAPSHOT）：\n  - " + "\n  - ".join(diffs)
        )
    return {"ok": True, "sdk_api_version": api.SDK_API_VERSION,
            "checks": len(expected["signatures"]) + len(expected["dataclass_fields"]) + 2}


# ---------------------------------------------------------------------------
# 冻结清单：由 current_contract() 在 0.1.0 上生成，人工复核后固化。
# 修改本字典 == 修改对外接口，必须同时提升 api.SDK_API_VERSION。
# ---------------------------------------------------------------------------
CONTRACT_SNAPSHOT = {
    "sdk_api_version": "0.1.0",
    "api_all": [
        "AddressInfo", "ConfidenceAssessment", "DISCLAIMER", "EvidenceFactor",
        "Exposure", "InvalidAddressError", "MigrationTip", "QRiskError",
        "RULESET_VERSION", "RiskLevel", "SDKContractError", "SDK_API_UPDATED",
        "SDK_API_VERSION", "SOFTWARE_VERSION", "ScanResult",
        "assert_ruleset_match", "assess_btc", "assess_confidence", "assess_eth",
        "detect_chain", "recommendations", "resolve_chain", "result_payload",
        "scan_address", "validate_address", "versions",
    ],
    "signatures": {
        "validate_address": [["address", "<required>", "POSITIONAL_OR_KEYWORD"],
                            ["chain", "'auto'", "POSITIONAL_OR_KEYWORD"],
                            ["strict", "True", "POSITIONAL_OR_KEYWORD"]],
        "detect_chain": [["address", "<required>", "POSITIONAL_OR_KEYWORD"]],
        "resolve_chain": [["address", "<required>", "POSITIONAL_OR_KEYWORD"],
                           ["chain", "'auto'", "POSITIONAL_OR_KEYWORD"]],
        "scan_address": [["address", "<required>", "POSITIONAL_OR_KEYWORD"],
                         ["chain", "'auto'", "POSITIONAL_OR_KEYWORD"],
                         ["esplora", "'https://blockstream.info/api'", "KEYWORD_ONLY"],
                         ["rpc", "'https://ethereum-rpc.publicnode.com'", "KEYWORD_ONLY"],
                         ["timeout", "25", "KEYWORD_ONLY"], ["max_tx", "300", "KEYWORD_ONLY"],
                         ["offchain_sig_hint", "False", "KEYWORD_ONLY"],
                         ["cache", "None", "KEYWORD_ONLY"], ["pool", "None", "KEYWORD_ONLY"]],
        "assess_btc": [["address_type", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["has_balance", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["exposures", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["spent_count", "0", "POSITIONAL_OR_KEYWORD"],
                       ["evidence_incomplete", "False", "POSITIONAL_OR_KEYWORD"]],
        "assess_eth": [["has_balance", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["recovered_pubkeys", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["is_contract", "<required>", "POSITIONAL_OR_KEYWORD"],
                       ["offchain_sig_hint", "False", "POSITIONAL_OR_KEYWORD"],
                       ["evidence_incomplete", "False", "POSITIONAL_OR_KEYWORD"]],
        "assess_confidence": [["result", "<required>", "POSITIONAL_OR_KEYWORD"]],
        "recommendations": [["result", "<required>", "POSITIONAL_OR_KEYWORD"]],
        "result_payload": [["result", "<required>", "POSITIONAL_OR_KEYWORD"]],
        "assert_ruleset_match": [["payload", "<required>", "POSITIONAL_OR_KEYWORD"]],
    },
    "dataclass_fields": {
        "AddressInfo": ["address", "chain", "address_type", "witness_version", "valid", "reason"],
        "ScanResult": ["chain", "address", "address_type", "risk", "has_balance",
                       "balance_desc", "exposures", "notes", "tx_scanned",
                       "evidence_incomplete", "offchain_sig_hint", "spent_count",
                       "source_disagreements", "scanned_at"],
        "Exposure": ["txid", "mechanism", "detail", "pubkey_hex", "block_time", "verified"],
        "ConfidenceAssessment": ["level", "summary", "factors", "uncertainty_sources"],
        "EvidenceFactor": ["source", "weight", "count", "detail"],
        "MigrationTip": ["priority", "title", "detail"],
    },
    "payload_keys": sorted([
        "chain", "address", "address_type", "risk", "risk_label", "has_balance",
        "balance_desc", "tx_scanned", "evidence_incomplete", "offchain_sig_hint",
        "scanned_at", "exposures", "notes", "confidence", "migration_tips",
        "ruleset_version", "disclaimer",
    ]),
}
