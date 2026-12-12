"""后量子迁移建议（规划层，不是操作手册）。

职责：根据 ScanResult 的风险等级、链与地址类型，给出**规划方向**级别的建议。

红线（与项目整体一致）：
- 不预测 Q-Day、不声称某地址"安全"或"会被攻击"；
- 不托管私钥、不构造交易、不给出"把资产转到某地址"这类操作步骤；
- 不承诺 PQC 绝对安全——PQC 算法本身也有密码假设风险；
- 建议均为研究方向与讨论清单，具体资产处置须自行研究并承担风险。

输出为结构化 MigrationTip(title/detail/priority)，渲染交由 report.py，
以便同一份建议在终端 / JSON / Markdown / 批量 CSV 中保持一致。
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import RiskLevel, ScanResult


@dataclass(frozen=True)
class MigrationTip:
    """一条迁移建议（规划方向，非操作指令）。"""

    priority: str  # now | plan | watch | info
    title: str
    detail: str

    PRIORITY_LABEL = {
        "now": "优先关注",
        "plan": "纳入规划",
        "watch": "持续观察",
        "info": "背景说明",
    }

    def as_dict(self) -> dict:
        return {
            "priority": self.priority,
            "priority_label": self.PRIORITY_LABEL.get(self.priority, self.priority),
            "title": self.title,
            "detail": self.detail,
        }


# ---------------------------------------------------------------------------
# 通用建议：与风险等级无关，任何地址都适用
# ---------------------------------------------------------------------------
_TIP_CRYPTO_AGILITY = MigrationTip(
    priority="plan",
    title="保持密码学敏捷性（crypto agility）",
    detail=(
        "无论当前评级如何，都应把签名方案视为可替换组件：关注钱包/协议是否支持"
        "在不动地址资产的前提下升级签名算法。避免把长期资产锁定在单一不可升级的签名路径上。"
    ),
)

_TIP_NO_PANIC = MigrationTip(
    priority="info",
    title="本报告不是迁移或交易指令",
    detail=(
        "建议仅列出研究方向，不构成资产处置意见。不要依据单一工具输出做恐慌性转账；"
        "任何迁移决策都应自行研究、评估链上费用与操作风险，并咨询专业意见。"
    ),
)

_TIP_UNKNOWN = MigrationTip(
    priority="now",
    title="先补全证据，再讨论迁移",
    detail=(
        "当前评级为【未知】，通常源于数据源超时、限流或交易列表截断。"
        "建议先更换端点或稍后重试以获得完整证据；在证据不足时讨论迁移没有意义。"
    ),
)

# ---------------------------------------------------------------------------
# 按风险等级的基础建议
# ---------------------------------------------------------------------------
_TIPS_BY_LEVEL: dict[RiskLevel, list[MigrationTip]] = {
    RiskLevel.HIGH: [
        MigrationTip(
            priority="now",
            title="公钥已暴露且地址仍有资产：优先评估暴露面",
            detail=(
                "该地址的公钥已在链上公开且当前持有资产，属于未来量子攻击的候选池。"
                "建议优先评估：是否有必要长期在此地址保留资产、是否存在可降低暴露面的"
                "替代持有方式。本报告不提供具体转账步骤。"
            ),
        ),
        _TIP_CRYPTO_AGILITY,
    ],
    RiskLevel.MEDIUM: [
        MigrationTip(
            priority="plan",
            title="存在间接暴露路径：纳入迁移观察清单",
            detail=(
                "该地址存在历史暴露、合约账户、P2SH 或链下签名等间接证据。"
                "建议纳入定期复查清单：关注地址后续是否出现新的公钥暴露，"
                "以及所用钱包/协议是否提供可升级的签名路径。"
            ),
        ),
        _TIP_CRYPTO_AGILITY,
    ],
    RiskLevel.LOW: [
        MigrationTip(
            priority="watch",
            title="公钥未直接暴露：维持现状并持续观察",
            detail=(
                "当前仅有哈希承诺或无在险资产，不构成短期优先项。"
                "建议保持「不复用地址」的良好习惯，避免在未来花费时无意中暴露公钥；"
                "持续关注 PQC 标准与所在链的迁移方案进展。"
            ),
        ),
        _TIP_CRYPTO_AGILITY,
    ],
    RiskLevel.UNKNOWN: [
        _TIP_UNKNOWN,
    ],
}

# ---------------------------------------------------------------------------
# 按链 / 地址类型的补充建议
# ---------------------------------------------------------------------------
_TIP_BTC_GENERAL = MigrationTip(
    priority="watch",
    title="BTC：关注共识层的量子抗性地址方案",
    detail=(
        "比特币地址迁移依赖共识层方案（如抗量子哈希地址、taproot 相关改进等），"
        "目前没有「一键切换」的链上升级。建议关注 BIP 与核心开发者的进展，"
        "不轻信任何声称「现在就能把 BTC 放进量子安全地址」的非标准服务。"
    ),
)

_TIP_BTC_P2TR = MigrationTip(
    priority="plan",
    title="P2TR：理解 tweaked x-only 公钥的特殊性",
    detail=(
        "Taproot 输出编码的是 tweak 后的 x-only 公钥 Q = P + H(P||m)G，"
        "并非原始 master 公钥 P；key-path spending 下解出 Q 的离散对数即可推导 spending key。"
        "迁移讨论中应区分「原始公钥」与「tweaked 公钥」，避免用错的模型评估风险。"
    ),
)

_TIP_BTC_REUSE = MigrationTip(
    priority="plan",
    title="避免地址复用，控制公钥暴露面",
    detail=(
        "P2PKH/P2WPKH 在花费时通过 scriptSig/witness 暴露公钥；"
        "同一地址复用会让新 UTXO 立即继承已暴露的公钥。"
        "建议为不同用途使用不同地址，减少单一公钥关联的资金规模。"
    ),
)

# 任务 39：实验性后量子脚本（只识别格式，严格沿用红线规范）
_TIP_BTC_PQC = MigrationTip(
    priority="watch",
    title="实验性后量子脚本：关注草案定案与可升级性",
    detail=(
        "该地址被识别为实验性后量子脚本格式（BIP-360 / P2QRH 相关草案），"
        "仅表示地址格式匹配，不等于资产已具备量子抗性。"
        "建议关注 BIP 定案进展、钱包与协议对该格式的兼容性，以及签名方案的可升级路径；"
        "PQC 算法本身也有密码假设风险，不存在绝对「量子安全」。"
        "本报告不是迁移或交易指令，不预测 Q-Day、不提供转账步骤；"
        "具体决策须自行研究并承担风险。"
    ),
)

_TIP_ETH_GENERAL = MigrationTip(
    priority="plan",
    title="ETH：关注账户抽象与可升级验证器",
    detail=(
        "以太坊 EOA 的地址是 Keccak(pubkey)[12:]，交易签名可恢复公钥。"
        "迁移方向主要是账户抽象（ERC-4337、EIP-7702 等）与智能合约钱包的可升级签名验证器，"
        "以及在 L2/合约层试验 PQC 签名（如基于格或哈希的签名方案）。"
        "注意：PQC 签名在链上验证的 gas 成本与标准尚未定案。"
    ),
)

_TIP_ETH_CONTRACT = MigrationTip(
    priority="plan",
    title="合约账户：评估签名验证逻辑的可升级性",
    detail=(
        "合约账户本身没有 ECDSA 私钥，但可能通过多签/钱包逻辑验证 ECDSA 签名。"
        "建议评估合约的签名验证是否可升级、是否支持替换为 PQC 验证器，"
        "以及升级路径本身的权限与治理风险。"
    ),
)

_TIP_ETH_OFFCHAIN = MigrationTip(
    priority="watch",
    title="链下签名：纳入暴露面清单",
    detail=(
        "EIP-191/EIP-712 链下消息签名同样可通过 ecrecover 恢复公钥，"
        "但链上无法枚举。若有已知链下签名历史，应把它计入暴露面，"
        "并注意未来签名行为可能进一步披露公钥。"
    ),
)


def _normalize_type(address_type: str) -> str:
    return (address_type or "").strip().lower()


def recommendations(result: ScanResult) -> list[MigrationTip]:
    """按扫描结果生成迁移建议列表（规划方向，非操作指令）。

    顺序：等级基础建议 → 链/地址类型补充 → 通用收尾。
    同一主题只出现一次（按 title 去重），保证各输出格式一致。
    """
    tips: list[MigrationTip] = list(_TIPS_BY_LEVEL.get(result.risk, []))

    chain = result.chain.upper()
    atype = _normalize_type(result.address_type)

    if chain == "BTC":
        tips.append(_TIP_BTC_GENERAL)
        if atype == "p2tr" or atype.startswith("unknown-witness"):
            tips.append(_TIP_BTC_P2TR)
        if atype in ("p2pkh", "p2wpkh"):
            tips.append(_TIP_BTC_REUSE)
        if atype == "pqc_candidate":
            tips.append(_TIP_BTC_PQC)
    elif chain == "ETH":
        tips.append(_TIP_ETH_GENERAL)
        if "contract" in atype or atype in ("eip7702",):
            tips.append(_TIP_ETH_CONTRACT)
        if result.offchain_sig_hint:
            tips.append(_TIP_ETH_OFFCHAIN)

    tips.append(_TIP_NO_PANIC)

    # 按 title 去重，保持首次出现顺序
    seen: set[str] = set()
    unique: list[MigrationTip] = []
    for tip in tips:
        if tip.title in seen:
            continue
        seen.add(tip.title)
        unique.append(tip)
    return unique
