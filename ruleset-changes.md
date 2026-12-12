# 规则版本变更清单 / Ruleset Changelog

> **规则版本（`RULESET_VERSION`）与软件版本（`__version__`）相互独立**。
> 软件版本描述交付物，规则版本描述「判定口径」。凡是修改
> `qrisk/risk.py`（风险判定）、`qrisk/confidence.py`（置信映射）、
> `qrisk/migration.py`（迁移建议）中的**规则内容**，都必须：
> 1. 提升 `qrisk/ruleset.py` 的 `RULESET_VERSION`；
> 2. 在本文件追加一条记录（含 BIP/EIP 依据与改动原因）；
> 3. 更新 `tests/test_ruleset.py` 中断言的预期版本；
> 4. 确认终端 / Markdown / JSON / 批量 CSV 四份输出都带新版本号。
>
> 当前规则版本：**0.3.1**（2026-12-12）。校验方式：`qrisk.ruleset.assert_ruleset_match(payload)`。

---

## 版本记录

| 规则版本 | 日期 | 涉及模块 | BIP / EIP 依据 | 改动原因 | 对输出的影响 |
| --- | --- | --- | --- | --- | --- |
| 0.1.0 | 2026-12-05 | `risk.py` | BIP-16 (P2SH)、BIP-141 (SegWit)、BIP-173 (Bech32)、BIP-341/342 (Taproot)、EIP-155 (chainId)、EIP-191/712 (链下签名)、EIP-2930/1559 (交易类型) | 建立首套「公钥暴露面」判定：HIGH 需同时满足公钥已公开 + 当前有资产；截断证据降级 UNKNOWN | 新增风险等级与判定依据 `notes` |
| 0.2.0 | 2026-12-06 | `confidence.py`、`migration.py` | 同上，另含 EIP-4337 (账户抽象)、EIP-7702 (委托 EOA) | 增加解释层：置信度与证据权重、后量子迁移建议；**`risk.py` 零改动** | 新增 `confidence` / `migration_tips` 字段及 CSV 对应列 |
| 0.3.0 | 2026-12-12 | `confidence.py` | 同上（无新协议依据） | 多源交叉比对发现的关键事实分歧作为**解释性备注**进入 `confidence_note` 与不确定性来源，不参与 `_decide_level`、不覆盖风险等级 | 新增 `ruleset_version` 字段（终端 / MD / JSON / CSV）；JSON `confidence.summary` 可能追加分歧说明 |
| 0.3.1 | 2026-12-12 | `migration.py` | BIP-360（P2QRH 草案，未定案）；BIP-350 (Bech32m)、BIP-341 (Taproot witness 版本约定) | 新增「实验性后量子脚本」专用迁移建议（任务 39）。因迁移建议条目变化，按规则必须提升版本；`risk.py` 与 `confidence.py` 零改动 | 识别到 `pqc_candidate` 时新增一条 `watch` 级建议；其余地址建议不变 |

## 规则变更的判定边界（0.3.0 起）

以下改动**不算规则变更**，无需提升规则版本：

- 数据源增删端点、健康探测、熔断切换、限流与重试参数（任务 35/36）；
- 配置文件、环境变量、日志格式、状态文件、汇总报表的字段增删（任务 34/36/38）；
- 新增地址格式识别但**不改判定分支**（任务 39 若只识别格式、沿用既有 UNKNOWN 分支则不提升；若新增专用迁移建议则提升）。

以下改动**必须提升规则版本**：

- 风险等级判定条件、证据完整性降级逻辑；
- 置信等级决策（`_decide_level`）、证据权重映射、置信 `summary` 固定文案；
- 迁移建议条目、优先级、建议文案（含新增专用建议）。

## 校验

```python
from qrisk.ruleset import RULESET_VERSION, assert_ruleset_match, validate_ruleset
from qrisk.report import result_payload

payload = result_payload(result)       # JSON / Web 同源
assert_ruleset_match(payload)          # 不匹配抛 RulesetMismatchError
assert validate_ruleset("0.3.1")
```

终端报告有「规则版本」行，Markdown 报告表格有「规则版本」行，批量 CSV 末列为
`ruleset_version`，汇总 JSON 含 `ruleset_version`。

---

> **English summary:** `RULESET_VERSION` is independent of the software version. Any change to the risk rules, confidence mapping or migration tips must bump it, add a row here with BIP/EIP references and rationale, and update `tests/test_ruleset.py`. Current ruleset: **0.3.1**. Version 0.3.0 added explanatory multi-source disagreement notes to `confidence_note` (without touching `_decide_level`) and introduced the `ruleset_version` field across terminal, Markdown, JSON and batch CSV; version 0.3.1 added a dedicated migration tip for experimental post-quantum script addresses (BIP-360 / P2QRH draft, format recognition only). `assert_ruleset_match()` validates a report against the code's ruleset version.
