"""报告渲染：终端摘要 + Markdown 报告。

每份报告都强制附带免责声明——这是本项目的红线要求。
"""
from __future__ import annotations

from .confidence import ConfidenceAssessment, assess as assess_confidence
from .migration import MigrationTip, recommendations
from .models import ScanResult
from .ruleset import RULESET_VERSION

DISCLAIMER = """## 免责声明（红线）

1. 本工具仅用于**学术与安全研究**，不预测量子计算机上线时间，也不代表地址会立刻被攻击；
2. 工具**不托管私钥、不自动转移资产、不构造交易**；
3. 输出结果**不是正式安全审计报告**，不可单独作为资产处置决策依据；
4. 后量子密码（PQC）本身也存在密码假设风险，不存在绝对"量子安全"；
5. 禁止用于攻击、盗窃、资产劫持等非法用途。"""


def result_payload(result: ScanResult) -> dict:
    """结构化结果（JSON 序列化前的 dict）。

    CLI 的 `--json` 与本地 Web Demo 的 `POST /scan` 共用本函数，
    确保两条路径返回完全一致的字段与取值。
    """
    return {
        "chain": result.chain,
        "address": result.address,
        "address_type": result.address_type,
        "risk": result.risk.value,
        "risk_label": result.risk.label,
        "has_balance": result.has_balance,
        "balance_desc": result.balance_desc,
        "tx_scanned": result.tx_scanned,
        "evidence_incomplete": result.evidence_incomplete,
        "offchain_sig_hint": result.offchain_sig_hint,
        "scanned_at": result.scanned_at,
        "exposures": [e.as_dict() for e in result.exposures],
        "notes": result.notes,
        "confidence": assess_confidence(result).as_dict(),
        "migration_tips": [t.as_dict() for t in recommendations(result)],
        "ruleset_version": RULESET_VERSION,
        "disclaimer": DISCLAIMER,
    }


def _tips_for(result: ScanResult) -> list[MigrationTip]:
    """迁移建议只计算一次，各渲染函数复用。"""
    return recommendations(result)


def _confidence_for(result: ScanResult) -> ConfidenceAssessment:
    """置信度评估只计算一次，各渲染函数复用。"""
    return assess_confidence(result)


def render_terminal(result: ScanResult) -> str:
    incomplete = "⚠ 证据不完整" if result.evidence_incomplete else "证据完整"
    lines = [
        "",
        f"  {result.risk.emoji}  {result.risk.label}  |  {result.chain}  |  {result.address_type}  |  {incomplete}",
        f"  地址       : {result.address}",
        f"  当前余额   : {result.balance_desc}",
        f"  扫描交易数 : {result.tx_scanned}",
        f"  暴露证据数 : {len(result.exposures)}",
        f"  规则版本   : {RULESET_VERSION}",
        "",
    ]
    if result.exposures:
        lines.append("  公钥暴露证据（最近 5 条）：")
        for exp in result.exposures[:5]:
            flag = "✓" if exp.verified else "?"
            lines.append(f"    [{flag}] {exp.mechanism:22s} {exp.txid[:20]}…  {exp.detail}")
        if len(result.exposures) > 5:
            lines.append(f"    … 另有 {len(result.exposures) - 5} 条")
        lines.append("")
    lines.append("  判定依据：")
    for note in result.notes:
        lines.append(f"    - {note}")
    lines.append("")

    conf = _confidence_for(result)
    lines.append(f"  置信度：{conf.label}（{conf.level}）")
    lines.append(f"    {conf.summary}")
    if conf.factors:
        lines.append("  证据权重：")
        for f in conf.factors:
            lines.append(f"    [{f.weight}] {f.source} ×{f.count}：{f.detail}")
    if conf.uncertainty_sources:
        lines.append("  不确定性来源：")
        for u in conf.uncertainty_sources:
            lines.append(f"    - {u}")
    lines.append("")

    tips = _tips_for(result)
    if tips:
        lines.append("  后量子迁移建议（规划方向，非操作指令）：")
        for tip in tips:
            label = MigrationTip.PRIORITY_LABEL.get(tip.priority, tip.priority)
            lines.append(f"    [{label}] {tip.title}")
            lines.append(f"        {tip.detail}")
        lines.append("")
    return "\n".join(lines)


def render_markdown(result: ScanResult) -> str:
    incomplete = "⚠ 是（低/中风险已降级为未知）" if result.evidence_incomplete else "否"
    lines = [
        "# 链上量子风险扫描报告",
        "",
        f"> 扫描时间：{result.scanned_at}",
        "",
        "| 项目 | 结果 |",
        "| --- | --- |",
        f"| 链 | {result.chain} |",
        f"| 地址 | `{result.address}` |",
        f"| 地址类型 | `{result.address_type}` |",
        f"| 风险等级 | {result.risk.emoji} **{result.risk.label}**（{result.risk.value}） |",
        f"| 当前余额 | {result.balance_desc} |",
        f"| 扫描交易数 | {result.tx_scanned} |",
        f"| 证据完整性 | {incomplete} |",
        f"| 链下签名线索 | {'是' if result.offchain_sig_hint else '否 / 未提供'} |",
        f"| 规则版本 | `{RULESET_VERSION}`（见 ruleset-changes.md） |",
        "",
        "> **重要**：评级描述的是**暴露面**，不是被攻击概率。历史暴露过公钥但当前无资产，不标记为高风险。",
        "",
        "## 风险结论说明",
        "",
    ]
    for note in result.notes:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## 公钥暴露证据")
    lines.append("")
    if result.exposures:
        lines.append("| # | 交易哈希 | 暴露机制 | 校验 | 说明 | 公钥（hex） |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for i, exp in enumerate(result.exposures, 1):
            pub = (exp.pubkey_hex[:24] + "…") if exp.pubkey_hex and len(exp.pubkey_hex) > 24 else (exp.pubkey_hex or "—")
            lines.append(
                f"| {i} | `{exp.txid}` | `{exp.mechanism}` | "
                f"{'✓ 通过' if exp.verified else '⚠ 未通过'} | {exp.detail} | `{pub}` |"
            )
    else:
        lines.append("未发现公钥暴露证据。")
    lines.append("")
    lines.append("## 风险模型与局限性")
    lines.append("")
    lines.append(
        "- 本工具判定的是**公钥暴露面**，即「公钥是否公开 + 当前是否持有资产」，"
        "不是被攻击概率，也不是攻击时间预测。公钥暴露 ≠ 私钥被盗，"
        "只是把地址列入未来量子攻击的候选池。"
    )
    lines.append(
        "- **Shor 算法**针对 ECDSA / secp256k1 等离散对数问题；"
        "当具备足够规模、容错的量子计算机出现时（Q-Day，时间未知），公开公钥才可能被推导私钥。"
    )
    lines.append(
        "- **Grover 算法**对哈希仅提供平方根加速，破解成本仍然极高；"
        "没有公开公钥就不满足 Shor 的攻击前提。"
    )
    lines.append(
        "- **P2TR** 输出是 tweaked x-only 公钥，与普通公钥模型不同，"
        "报告中对 key-path spending 的推导做了单独说明。"
    )
    lines.append(
        "- 以太坊地址使用 **Keccak**（与标准 SHA-3 在填充方式上不同）；"
        "链下消息签名（EIP-191 / EIP-712）可通过 ecrecover 恢复公钥，本工具无法从链上枚举。"
    )
    lines.append(
        "- 扫描结果受数据源覆盖范围、RPC 限流、缓存节点滞后影响；"
        "最终结果应以自建全节点索引为准，「未发现暴露」不等于「绝对安全」。"
    )
    lines.append("")
    conf = _confidence_for(result)
    lines.append("## 置信度与证据权重")
    lines.append("")
    lines.append(
        "> 置信度描述的是**这条判定有多可信**，不是资产安全程度，也不改变风险等级。"
    )
    lines.append("")
    lines.append(f"- **置信等级**：{conf.label}（`{conf.level}`）")
    lines.append(f"- **说明**：{conf.summary}")
    lines.append("")
    if conf.factors:
        lines.append("| 证据来源 | 权重 | 条数 | 说明 |")
        lines.append("| --- | --- | --- | --- |")
        for f in conf.factors:
            lines.append(f"| `{f.source}` | {f.weight} | {f.count} | {f.detail} |")
        lines.append("")
    if conf.uncertainty_sources:
        lines.append("**不确定性来源**：")
        lines.append("")
        for u in conf.uncertainty_sources:
            lines.append(f"- {u}")
        lines.append("")
    lines.append("## 后量子迁移建议（规划方向，非操作指令）")
    lines.append("")
    lines.append(
        "> 以下建议仅列出研究方向与讨论清单，不安全承诺、不预测 Q-Day、不提供转账步骤；"
        "具体资产处置须自行研究并承担风险。"
    )
    lines.append("")
    for tip in _tips_for(result):
        label = MigrationTip.PRIORITY_LABEL.get(tip.priority, tip.priority)
        lines.append(f"### [{label}] {tip.title}")
        lines.append("")
        lines.append(tip.detail)
        lines.append("")
    lines.append(DISCLAIMER)
    lines.append("")
    return "\n".join(lines)
