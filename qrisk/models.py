"""数据模型：风险等级、暴露证据、扫描报告。

设计原则：每条风险结论都必须带可复核的证据（交易哈希 + 暴露机制），
不输出无法追溯的"黑箱评级"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class RiskLevel(str, Enum):
    """风险等级。注意：反映的是"公钥暴露面"，不是"被攻击概率"。"""

    HIGH = "HIGH"        # 🔴 公钥已上链且地址仍有资产
    MEDIUM = "MEDIUM"    # 🟡 存在不确定或间接暴露路径
    LOW = "LOW"          # 🟢 仅哈希上链 / 无在险资产
    UNKNOWN = "UNKNOWN"  # ⚪ 数据不足，无法判定

    @property
    def emoji(self) -> str:
        return {
            RiskLevel.HIGH: "🔴",
            RiskLevel.MEDIUM: "🟡",
            RiskLevel.LOW: "🟢",
            RiskLevel.UNKNOWN: "⚪",
        }[self]

    @property
    def label(self) -> str:
        return {
            RiskLevel.HIGH: "高风险",
            RiskLevel.MEDIUM: "中风险",
            RiskLevel.LOW: "低风险",
            RiskLevel.UNKNOWN: "未知",
        }[self]


@dataclass
class Exposure:
    """一条公钥暴露证据。"""

    txid: str
    mechanism: str
    detail: str
    pubkey_hex: Optional[str] = None
    block_time: Optional[str] = None
    verified: bool = False  # 是否通过 hash160 / keccak 校验匹配目标地址

    def as_dict(self) -> dict:
        return {
            "txid": self.txid,
            "mechanism": self.mechanism,
            "detail": self.detail,
            "pubkey_hex": self.pubkey_hex,
            "block_time": self.block_time,
            "verified": self.verified,
        }


@dataclass
class ScanResult:
    """单地址扫描结果。"""

    chain: str
    address: str
    address_type: str
    risk: RiskLevel
    has_balance: Optional[bool]
    balance_desc: str
    exposures: list[Exposure] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    tx_scanned: int = 0
    evidence_incomplete: bool = False  # 数据源截断，证据不完整
    offchain_sig_hint: bool = False    # ETH：链下消息签名线索
    spent_count: int = 0               # BTC：全量统计中已花费的 UTXO 数（置信度推断用）
    # v0.3 任务 35：多源交叉比对发现的关键事实分歧（纯解释性，不参与风险判定）
    source_disagreements: list[str] = field(default_factory=list)
    scanned_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    def add_note(self, note: str) -> None:
        if note not in self.notes:
            self.notes.append(note)
