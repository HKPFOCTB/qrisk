"""规则版本管理（v0.3 任务 37）：让风险逻辑变更可审计追溯。

`RULESET_VERSION` 与软件版本（`__version__`）**相互独立**：软件版本描述交付物，
规则版本描述「判定口径」。任何对 risk / confidence / migration 的规则修改，
都必须同步提升本常量并在 `ruleset-changes.md` 记录依据与原因。

所有输出（终端 / Markdown / JSON / 批量 CSV）都携带同一个常量值，便于核对
「这份报告是用哪一套规则算出来的」。
"""
from __future__ import annotations

from .errors import QRiskError

RULESET_VERSION = "0.3.1"
RULESET_UPDATED = "2026-12-12"

# 规则版本绑定的三个判定模块（改动其中任意一个都要提升 RULESET_VERSION）
RULESET_COMPONENTS = {
    "risk": "qrisk/risk.py",
    "confidence": "qrisk/confidence.py",
    "migration": "qrisk/migration.py",
}


class RulesetMismatchError(QRiskError, ValueError):
    """报告中的规则版本与代码内版本不一致。"""


def validate_ruleset(version: str | None) -> bool:
    """报告里的规则版本是否与当前代码一致。"""
    return version == RULESET_VERSION


def assert_ruleset_match(payload: dict) -> str:
    """校验结构化报告（或任何含 ruleset_version 的 dict），返回版本号。

    不匹配时抛 `RulesetMismatchError`，避免把旧规则报告当作新规则结论使用。
    """
    version = payload.get("ruleset_version")
    if not validate_ruleset(version):
        raise RulesetMismatchError(
            f"规则版本不匹配：报告为 {version!r}，代码内为 {RULESET_VERSION!r}；"
            "请核对 ruleset-changes.md 并用当前版本重新生成报告。"
        )
    return version
