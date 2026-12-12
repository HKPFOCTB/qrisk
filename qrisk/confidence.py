"""证据权重与置信度备注（报告层增强，不改变风险等级）。

职责：说明「当前这条判定有多可信、不确定性来自哪里」，而不是重新评级。
风险等级由 risk.py 决定，本模块只做解释性标注。

设计原则：
- 与迁移建议模块一致：纯函数、独立于扫描器与判定逻辑，四份输出共用同一份结果；
- 权重描述证据来源的强弱，不把「置信度高」误读为「资产安全」或「即将被攻击」；
- 明确列出不确定性来源（数据截断、第三方索引、链下签名盲区等）。

权重口径：
- high   ：链上直接证据，公钥经 hash160 / keccak 校验与地址匹配；
- medium ：协议层全量统计推断（如 spent_txo_count），或结构化间接证据（P2SH/合约）；
- low    ：未通过校验的可疑证据、链下签名线索、或数据截断后的薄弱结论；
- unknown：数据不足，无法形成可靠判定。

本模块不接触私钥、不构造交易。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .models import RiskLevel, ScanResult

_LEVEL_LABEL = {
    "high": "高置信",
    "medium": "中置信",
    "low": "低置信",
    "unknown": "无法判定",
}


@dataclass(frozen=True)
class EvidenceFactor:
    """一条证据来源及其权重。"""

    source: str  # onchain_verified | onchain_unverified | statistical | indirect
    weight: str  # high | medium | low
    count: int
    detail: str

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "weight": self.weight,
            "count": self.count,
            "detail": self.detail,
        }


@dataclass
class ConfidenceAssessment:
    """对当前判定结论的置信评估（不是风险等级本身）。"""

    level: str  # high | medium | low | unknown
    summary: str
    factors: list[EvidenceFactor] = field(default_factory=list)
    uncertainty_sources: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return _LEVEL_LABEL.get(self.level, self.level)

    def as_dict(self) -> dict:
        return {
            "level": self.level,
            "label": self.label,
            "summary": self.summary,
            "factors": [f.as_dict() for f in self.factors],
            "uncertainty_sources": self.uncertainty_sources,
        }


def _is_contract(atype: str) -> bool:
    a = (atype or "").lower()
    return "contract" in a


def assess(result: ScanResult) -> ConfidenceAssessment:
    """根据扫描结果评估判定置信度与不确定性来源。"""
    verified = [e for e in result.exposures if e.verified]
    unverified = [e for e in result.exposures if not e.verified]
    atype = (result.address_type or "").lower()
    chain = (result.chain or "").upper()

    factors: list[EvidenceFactor] = []
    uncertainty: list[str] = []

    if verified:
        factors.append(
            EvidenceFactor(
                source="onchain_verified", weight="high", count=len(verified),
                detail=(
                    "链上直接证据：公钥从交易签名 / 输出中提取，"
                    "并经 hash160 或 keccak 校验与地址匹配。"
                ),
            )
        )
    if unverified:
        factors.append(
            EvidenceFactor(
                source="onchain_unverified", weight="low", count=len(unverified),
                detail="已恢复公钥但未通过地址校验，证据强度弱，需人工复核。",
            )
        )
    if result.spent_count and not verified:
        factors.append(
            EvidenceFactor(
                source="statistical", weight="medium", count=result.spent_count,
                detail=(
                    "协议层全量统计显示存在已花费 UTXO，公钥必然曾上链；"
                    "但具体签名未在抽样交易中逐笔验证。"
                ),
            )
        )
    if chain == "BTC" and atype == "p2sh":
        factors.append(
            EvidenceFactor(
                source="indirect", weight="medium", count=1,
                detail="P2SH / P2WSH 嵌套脚本结构未完整解析，暴露面取决于 redeem script。",
            )
        )
    if chain == "ETH" and _is_contract(atype):
        factors.append(
            EvidenceFactor(
                source="indirect", weight="medium", count=1,
                detail="合约账户不适用 EOA 公钥暴露模型，判定为保守估计。",
            )
        )
    if result.offchain_sig_hint:
        factors.append(
            EvidenceFactor(
                source="indirect", weight="low", count=1,
                detail="链下签名（EIP-191/712）无法从链上枚举，仅为人工声明的线索。",
            )
        )

    # 不确定性来源
    if result.evidence_incomplete:
        uncertainty.append("交易列表被数据源截断，可能遗漏未抽样的暴露证据。")
    if chain == "BTC":
        uncertainty.append(
            "Esplora 公共索引每地址通常只返回最近约 25 笔交易；完整证据需自建全节点索引。"
        )
    elif chain == "ETH":
        uncertainty.append("交易枚举依赖第三方索引（Blockchair），可能存在滞后或缺失。")
        uncertainty.append("余额 / code / 签名恢复走公共 RPC，节点数据可能滞后。")
        if result.offchain_sig_hint:
            uncertainty.append("链下签名无法从链上枚举，存在覆盖盲区。")
    uncertainty.append("公共节点数据可能滞后，最终结果应以自建全节点索引为准。")

    # v0.3 任务 35：多源分歧只作为解释性备注进入 confidence_note，
    # 不参与 _decide_level，也不改变风险等级。
    disagreements = list(getattr(result, "source_disagreements", []) or [])
    uncertainty.extend(disagreements)

    level = _decide_level(result, verified, atype)
    summary = _summary(result, level)
    if disagreements:
        summary += (
            " ⚠ 多源交叉比对发现关键事实不一致（" + "；".join(disagreements) + "）；"
            "已保留主源判定、不覆盖风险等级，建议以自建全节点索引复核。"
        )
    return ConfidenceAssessment(
        level=level, summary=summary, factors=factors, uncertainty_sources=uncertainty
    )


def _decide_level(result: ScanResult, verified: list, atype: str) -> str:
    """按风险等级与证据强度决定总置信度。"""
    if result.risk == RiskLevel.UNKNOWN:
        # 数据不足或截断降级：不做过度自信的表述
        return "unknown"

    if result.risk in (RiskLevel.HIGH, RiskLevel.MEDIUM):
        if verified:
            # 已有经校验的正向证据：即使列表截断，直接证据本身不受影响
            return "high"
        if result.spent_count or result.offchain_sig_hint or atype == "p2sh" or _is_contract(atype):
            return "medium"
        return "medium"

    if result.risk == RiskLevel.LOW:
        # LOW 的含义是「未发现暴露」；数据完整时该结论可信，截断时则薄弱
        if result.evidence_incomplete:
            return "low"
        return "high"

    return "unknown"


def _summary(result: ScanResult, level: str) -> str:
    if result.risk == RiskLevel.UNKNOWN:
        return (
            "数据不足或交易列表被截断，无法形成可靠判定；"
            "该结论不代表「安全」，也不代表「已暴露」，建议补全证据后重新评估。"
        )
    if result.risk == RiskLevel.HIGH:
        if level == "high":
            return "判定依据为已校验的链上直接证据，结论稳健；这不代表资产会立即被攻击。"
        return (
            "判定基于协议层统计或间接证据，方向可信，但具体暴露细节仍待逐笔验证。"
        )
    if result.risk == RiskLevel.MEDIUM:
        if level == "high":
            return "存在已校验的历史暴露证据；当前无在险资产或为间接路径，结论较稳健。"
        return "判定依赖间接证据或保守规则，结论方向可信，具体路径需人工复核。"
    if result.risk == RiskLevel.LOW:
        if level == "high":
            return (
                "未发现公钥暴露证据，且本次数据覆盖范围内证据完整；"
                "这不等于绝对安全，未来花费或链下签名仍可能披露公钥。"
            )
        return "未发现暴露证据，但数据不完整，结论仅供参考。"
    return "无法评估置信度。"
