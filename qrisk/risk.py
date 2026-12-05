"""风险判定规则（集中管理，便于审计复核）。

核心原则：
1. 高风险必须同时满足「公钥已上链」AND「当前仍持有资产」两个条件。
2. 历史暴露但余额为 0 → 降为中风险（曾暴露，无在险资产）。
3. 数据源截断导致证据不完整 → 降为未知（不做无依据的乐观判定）。
4. 判定对象是「公钥暴露面」，不是「被攻击概率」或「攻击时间预测」。
5. 每条结论都附带推理依据，写入报告 notes。
"""
from __future__ import annotations

from .models import Exposure, RiskLevel

# Q-Day 统一表述：避免写成确定时间点
QDAY = "当具备足够规模、容错的量子计算机出现时（Q-Day，时间未知）"
GROVER_NOTE = (
    "Grover 对哈希提供平方根加速，但破解成本仍然极高；"
    "没有公开公钥就不满足 Shor 的攻击前提。"
)


def _downgrade_for_incomplete(
    level: RiskLevel, evidence_incomplete: bool, notes: list[str]
) -> RiskLevel:
    """证据被数据源截断时，不做无依据判定，统一降为未知。"""
    if evidence_incomplete and level in (RiskLevel.LOW, RiskLevel.MEDIUM):
        notes.append(
            "⚠ 数据源返回交易被截断，证据不完整；为避免漏判，本结果从原等级降级为【未知】。"
        )
        return RiskLevel.UNKNOWN
    return level


def assess_btc(
    address_type: str,
    has_balance: bool,
    exposures: list[Exposure],
    spent_count: int = 0,
    evidence_incomplete: bool = False,
) -> tuple[RiskLevel, list[str]]:
    notes: list[str] = []
    verified = [e for e in exposures if e.verified]
    pubkey_exposed = bool(verified) or spent_count > 0

    # P2TR / 未知 witness 版本：输出脚本内是 tweaked x-only 公钥
    if address_type == "p2tr" or address_type.startswith("unknown-witness"):
        if not has_balance:
            level = RiskLevel.LOW
            notes.append("当前余额为 0，无在险资产；输出中的 tweaked 公钥不构成现实风险。")
        else:
            level = RiskLevel.HIGH
            notes.append(
                f"{address_type.upper()} 输出内直接编码 tweaked x-only 公钥，从收款起即处于暴露状态。"
            )
            notes.append(
                "严谨说明：Taproot 使用 tweak 后的 x-only 公钥 Q = P + H(P||m)G，"
                "它≠原始的 master 公钥 P，也不是可直接喂给 Shor 的「原始公钥」；"
                "但在 key-path 花费语义下，解出 Q 的离散对数即可推导对应的 spending key，"
                "故仍计入高风险，并保留此差异说明。"
            )
        return _downgrade_for_incomplete(level, evidence_incomplete, notes), notes

    # P2PK：公钥明文写入输出脚本
    if address_type == "p2pk":
        if not has_balance:
            level = RiskLevel.LOW
            notes.append("当前余额为 0，公钥虽在输出脚本中公开，但无在险资产。")
        else:
            level = RiskLevel.HIGH
            notes.append("P2PK 输出脚本中直接写入明文公钥，公钥从收款起即公开。")
        return _downgrade_for_incomplete(level, evidence_incomplete, notes), notes

    # P2PKH / P2WPKH：花费时通过 scriptSig / witness 暴露公钥
    if address_type in ("p2pkh", "p2wpkh"):
        if not has_balance:
            if pubkey_exposed:
                level = RiskLevel.MEDIUM
                notes.append(
                    "历史暴露 + 当前余额为 0：公钥曾在花费时上链，但当前无在险资产，"
                    "不构成高风险；若未来向该地址转入资产，公钥已暴露会使新 UTXO 立即进入高风险。"
                )
            else:
                level = RiskLevel.LOW
                notes.append("当前余额为 0，且未发现公钥暴露证据。")
            return _downgrade_for_incomplete(level, evidence_incomplete, notes), notes

        if pubkey_exposed:
            evidence = (
                "已从交易输入的 scriptSig / witness 中提取公钥并通过 hash160 校验。"
                if verified
                else f"链上统计显示该地址历史上有 {spent_count} 个 UTXO 被花费；"
                "P2PKH/P2WPKH 的花费必然在 scriptSig/witness 中披露公钥"
                "（此判定来自协议层全量统计，不依赖被截断的交易抽样）。"
            )
            notes.append(evidence)
            notes.append("同一地址共用同一公钥：即使部分 UTXO 尚未花费，其公钥同样已暴露。")
            notes.append(
                f"{QDAY}，该地址是 Shor 算法的候选目标；这不代表会被立即攻击。"
            )
            return RiskLevel.HIGH, notes

        notes.append("仅 hash160(pubkey) 上链，公钥本体从未在交易输入中暴露。")
        notes.append(GROVER_NOTE)
        notes.append("前提：该地址从未被花费、且不存在 P2PK/P2TR 形式的同公钥输出。")
        return _downgrade_for_incomplete(RiskLevel.LOW, evidence_incomplete, notes), notes

    # P2SH / P2WSH：嵌套脚本，保守中风险
    if address_type in ("p2sh", "p2wsh"):
        notes.append(
            "P2SH / P2WSH 的公钥暴露面取决于 redeem script 结构，本工具未完整解析嵌套脚本。"
        )
        notes.append("按保守原则标记为中风险，建议人工复核具体 spending 路径。")
        return _downgrade_for_incomplete(RiskLevel.MEDIUM, evidence_incomplete, notes), notes

    notes.append("未知脚本类型，无法判定风险等级。")
    return RiskLevel.UNKNOWN, notes


def assess_eth(
    has_balance: bool,
    recovered_pubkeys: bool,
    is_contract: bool,
    offchain_sig_hint: bool = False,
    evidence_incomplete: bool = False,
) -> tuple[RiskLevel, list[str]]:
    notes: list[str] = []

    if is_contract:
        notes.append(
            "合约账户（CA）本身不使用 ECDSA 私钥签名，不适用本套 EOA 公钥暴露模型。"
        )
        notes.append(
            "若为 ERC-4337 智能账户，其验证器策略由合约决定，需单独审计，不能套用此评级。"
        )
        return _downgrade_for_incomplete(RiskLevel.MEDIUM, evidence_incomplete, notes), notes

    if not has_balance:
        if recovered_pubkeys:
            level = RiskLevel.MEDIUM
            notes.append(
                "历史暴露 + 当前余额为 0：公钥曾由交易签名恢复，但当前无在险资产，不构成高风险。"
            )
        else:
            level = RiskLevel.LOW
            notes.append("当前余额为 0，且未发现链上签名公钥暴露。")
        return _downgrade_for_incomplete(level, evidence_incomplete, notes), notes

    if recovered_pubkeys:
        notes.append(
            "已从该地址发出的历史交易签名 (r,s,v) 中恢复出公钥，"
            "并经 keccak256(pubkey)[12:] 校验与地址匹配（注：以太坊用的是 Keccak，非标准 SHA-3）。"
        )
        notes.append(
            f"{QDAY}，ECDSA/secp256k1 公钥一旦公开即可被 Shor 推导私钥，该地址是候选目标。"
        )
        notes.append("攻击窗口针对「仍持有资产的 EOA」；已转出的历史资产不受影响。")
        notes.append("公钥暴露 ≠ 私钥被盗：这只是把地址列入未来量子攻击的候选池。")
        return RiskLevel.HIGH, notes

    # 无链上签名公钥，但存在链下签名线索
    if offchain_sig_hint:
        notes.append(
            "检测到链下消息签名线索（EIP-191 / EIP-712）：签名可通过 ecrecover 恢复公钥，"
            "属于间接暴露路径，标为中风险；本工具无法从链上直接枚举这类签名，需人工核实。"
        )
        notes.append("公钥暴露 ≠ 私钥被盗；该地址被列入未来量子攻击的候选池。")
        return _downgrade_for_incomplete(RiskLevel.MEDIUM, evidence_incomplete, notes), notes

    notes.append("未发现该地址对外发出的签名交易，公钥本体未上链。")
    notes.append("地址仅为 keccak256(pubkey)[12:] 的后 20 字节（Keccak，非标准 SHA-3）。")
    notes.append(GROVER_NOTE)
    notes.append(
        "盲区：若曾签名链下消息（EIP-191 / EIP-712），同样可能泄露公钥，本工具无法覆盖。"
    )
    return _downgrade_for_incomplete(RiskLevel.LOW, evidence_incomplete, notes), notes
