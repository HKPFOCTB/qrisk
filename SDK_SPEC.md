# qrisk v0.4 SDK 接口规范（设计稿，未实现）

> **状态**：设计稿，**尚未编码**。v0.3.0 是当前稳定版本，见 [CHANGELOG.md](CHANGELOG.md)；v0.4 的范围对齐见 [ROADMAP_NEXT.md](ROADMAP_NEXT.md)。
> **目标**：把 qrisk 从「自用 CLI」变成「可被外部集成的标准化组件」。核心手段是**把已经存在的隐式契约显式化、版本化、可安装**，而不是推倒重来拆一个平行代码库。
> **红线**：本规范只涉及只读评估接口的封装；不处理私钥、不构造或广播交易、不提供托管与迁移执行、不承诺绝对量子安全、不预测 Q-Day。

*English summary at the end.*

---

## 1. 现状盘点：SDK 化的真实缺口

先说清楚「已经有什么」，避免把设计做成重复建设。

| 能力 | 现状 | 是否已是稳定 API |
| --- | --- | --- |
| 地址校验 / 链识别 | `scan.detect_chain()`、`scan.resolve_chain()`、`utils.address_script()`、`utils.validate_eth_address()`、`utils.bech32_decode()` | 纯函数，但分散在 `scan` / `utils`，异常类型不统一 |
| 风险判定 | `risk.assess_btc()`、`risk.assess_eth()`（13 条规则） | **纯函数、零网络、零配置**，事实上的核心库 |
| 置信度 | `confidence.assess()`、`ConfidenceAssessment` | 纯函数 |
| 迁移建议 | `migration.recommendations()`、`MigrationTip` | 纯函数 |
| 结果序列化 | `report.result_payload()` | CLI `--json` / Web `/scan` / CSV 已共用，是唯一序列化入口 |
| 规则版本校验 | `ruleset.assert_ruleset_match()`、`RULESET_VERSION` | 已有 |
| 在线扫描编排 | `scan.scan_address()`、`btc.scan_btc()`、`eth.scan_eth()`、`sources.EndpointPool` | 有网络、依赖配置与缓存 |
| 打包 / 安装 | **无 `pyproject.toml` / `setup.py`** | 下游只能复制源码或解析 CLI 输出 |

**四个真实缺口**：

1. **不可安装**：没有 PEP 621 打包元数据，下游钱包 / 安全平台无法 `pip install qrisk` 后 `import qrisk`。这是「可被外部集成」的硬门槛。
2. **无公开 API 面**：`qrisk/__init__.py` 只导出 `__version__`；没有统一 facade，也没有 `__all__` 约定，外部调用方需要猜内部模块路径。
3. **无接口版本号**：`__version__` 是软件版本、`RULESET_VERSION` 是规则版本，都**不等于**接口契约版本。下游无法判断「这次升级会不会改我调用的函数签名」。
4. **异常不成体系**：`InvalidAddressError`、`ConfigError`、`DataSourceUnavailableError`、`PersistentCacheError`、`RulesetMismatchError` 分散继承 `ValueError` / `RuntimeError`，外部无法用一条 `except` 兜住 qrisk 自身的错误。

**不做的事**：不搬迁 `risk.py` / `confidence.py` / `migration.py` 的位置，不改 13 条规则，不改 `result_payload()` 的既有字段，不引入第二套判定实现。新增 facade 采用**再导出（re-export）**，所有 v0.3 的导入路径保持有效。

---

## 2. 分层设计

```
qrisk.api              稳定 facade（对外唯一入口，带 SDK_API_VERSION）
    │
    ├── qrisk.core       纯函数层：零网络 / 零配置 / 无副作用
    │     ├── 校验与解析    validate_address, detect_chain, address_script …
    │     ├── 判定          assess_btc, assess_eth
    │     ├── 解释          assess_confidence, recommendations
    │     └── 序列化        result_payload, assert_ruleset_match
    │
    └── 编排层（现有模块，保持不变）
          qrisk.scan / btc / eth / sources / config / cache / batch / web
```

`qrisk.core` 是**再导出层**（`from .risk import assess_btc` 之类），不是代码复制。这样既能给出清晰的核心库边界，又能保证 109 项单测与既有导入零回归。

**`qrisk.api` 的定位**：给外部集成方的稳定门面，只暴露「校验 → 扫描 → 解释 → 序列化」四步和版本常量；任何内部重构不得改变这个门面的签名。

---

## 3. 稳定接口契约（拟）

### 3.1 校验与解析（纯函数，无网络）

```python
def validate_address(address: str, chain: str = "auto") -> AddressInfo: ...
def detect_chain(address: str) -> str: ...                 # 现有 resolve_chain 语义
```

`AddressInfo`（新增 dataclass，字段只增不减）：`address`、`chain`、`address_type`、`witness_version`（可选）、`valid`、`reason`。校验失败**返回结构**或抛 `InvalidAddressError` 由 `strict=True` 决定——默认抛异常，与现有 CLI 行为一致。

### 3.2 离线判定层（用户自带证据，不触发任何网络请求）

```python
def assess_btc(address_type, has_balance, exposures, spent_count=0,
               evidence_incomplete=False) -> tuple[RiskLevel, list[str]]: ...
def assess_eth(has_balance, has_exposure, is_contract,
               evidence_incomplete=False, offchain_sig_hint=False) -> tuple[RiskLevel, list[str]]: ...
def assess_confidence(result: ScanResult) -> ConfidenceAssessment: ...
def recommendations(result: ScanResult) -> list[MigrationTip]: ...
```

这一层是「拆出独立核心库」的实际落点：下游若已有自己的链上数据与索引，可以**只装核心依赖、完全离线**地得到与 qrisk 一致的判定、置信度和建议。

### 3.3 在线扫描（保持 v0.3 签名，仅允许追加可选参数）

```python
def scan_address(address: str, chain: str = "auto", *,
                 esplora=..., rpc=..., timeout=25, max_tx=300,
                 offchain_sig_hint=False, cache=None, pool=None) -> ScanResult: ...
```

### 3.4 序列化与版本

```python
def result_payload(result: ScanResult) -> dict: ...
def assert_ruleset_match(payload: dict) -> str: ...
SDK_API_VERSION: str
RULESET_VERSION: str
__version__: str
```

**数据契约**：`ScanResult`、`Exposure`、`ConfidenceAssessment`、`EvidenceFactor`、`MigrationTip`、`RiskLevel` 升级为公开类型；`result_payload()` 输出的 dict 升级为公开 schema。约束：**字段只增、不改名、不删、不改语义**；`risk` / `confidence.level` 等枚举值冻结。

### 3.5 异常体系

```python
class QRiskError(Exception): ...          # 新增基类
class InvalidAddressError(QRiskError, ValueError): ...      # 保持 ValueError 兼容
class ConfigError(QRiskError, ValueError): ...
class RulesetMismatchError(QRiskError, ValueError): ...
class DataSourceUnavailableError(QRiskError, RuntimeError): ...
class PersistentCacheError(QRiskError, RuntimeError): ...
class SDKContractError(QRiskError, ValueError): ...        # 新增：契约校验失败
```

多重继承保证 `except ValueError` 的老代码仍然生效；新增的 `QRiskError` 让外部可以一条 `except QRiskError` 兜住 qrisk 自身错误，而不误捕网络库异常。

---

## 4. 版本化与兼容策略

三个版本号**互相独立**，任一变化都要写明触发条件：

| 版本 | 载体 | 含义 | 触发变更 |
| --- | --- | --- | --- |
| `__version__` | `qrisk/__init__.py` | 软件发布版本（如 `0.4.0`） | 任何发布 |
| `SDK_API_VERSION` | `qrisk/api.py` | **对外接口契约**版本 | facade 签名、公开 dataclass 字段、公开 schema、异常语义变化 |
| `RULESET_VERSION` | `qrisk/ruleset.py` | 风险 / 置信 / 迁移**规则**版本 | 判定逻辑、置信映射、迁移建议文案变化，需同步更新 [ruleset-changes.md](ruleset-changes.md) |

**兼容承诺**：

- `result_payload()` 仍是唯一序列化入口，CLI / Web / CSV / SDK 不得出现第二套实现；新字段只能追加在末尾（v0.3 追加 `ruleset_version` 即按此规则）。
- `SDK_API_VERSION` 在 1.0 前采用 `0.x`：minor 允许破坏性变更，但必须同时给出 CHANGELOG 条目 + 迁移说明 + 一个 minor 的弃用期；**1.0 之后主版本变动才允许破坏**。
- 弃用函数保留至少一个 minor，并 `DeprecationWarning`；不允许静默删除。
- 规则版本校验是**加载时**校验：`assert_ruleset_match(payload)` 不匹配即抛 `RulesetMismatchError`，避免用旧规则版本解释新报告。
- 文档口径：`SDK_API_VERSION` 与 `RULESET_VERSION` 写入每份审计包与汇总报表，使「同一份结论是用哪套接口、哪套规则算出来的」可追溯。

---

## 5. 打包与安装

新增 `pyproject.toml`（PEP 621 / setuptools），不引入任何**新的核心运行时依赖**（核心仍是 `requirements.txt` 的 5 个）：

```toml
[project]
name = "qrisk"
# version 动态读取 qrisk.__version__
requires-python = ">=3.10"
dependencies = ["requests>=2.28", ...]   # 与 requirements.txt 保持一致

[project.optional-dependencies]
web = ["fastapi", "uvicorn", "httpx"]    # 对齐 requirements-web.txt
persist = ["duckdb"]                     # 可选持久缓存后端
dev = ["pytest", ...]

[project.scripts]
qrisk = "qrisk.cli:main"
```

- `qrisk/__init__.py` 改为导出 facade 与三个版本号，但**不导入 `web` / `batch` 等可选依赖**，保证 `import qrisk` 在只装核心依赖时可用。
- `static/` 通过 package-data 或保留源码树方式处理；Web 仍仅 `127.0.0.1`，打包不改变这一原则。
- 验收：`pip install -e .` 后在新目录执行 `python -c "import qrisk; print(qrisk.SDK_API_VERSION)"` 成功，且 `qrisk --version` 与 `__version__` 一致。

---

## 6. 审计包格式草案（`--audit-pack`）

### 6.1 结构

```
audit-pack-<UTC时间戳>-<address前8位>.zip
├── manifest.json      版本三元组、地址、扫描参数、规则版本、免责、生成说明
├── result.json        result_payload() 原样输出
├── evidence/          原始交易证据与公钥提取快照（逐条 JSON，含 txid / mechanism / pubkey_hex）
├── sources.json        数据源标识、tier、健康探测 / 熔断 / 降级事件、分歧说明
├── HASHES.sha256       各文件哈希 + result_hash + pack_hash
└── README.txt         复现步骤、口径说明、免责声明（与 DISCLAIMER 同源）
```

### 6.2 哈希口径（必须写死，否则无法比对）

- `canonical_result` = `result_payload()` 去掉 `scanned_at` 后按键排序、`ensure_ascii=False`、`separators=(",", ":")` 序列化的 UTF-8 字节。
- `result_hash` = `sha256(canonical_result)`，用于**比对结论是否一致**，不受扫描时间影响。
- `result.json` 完整文件哈希单独记录，用于**完整性校验**（含时间戳与免责文本）。
- `HASHES.sha256` 逐文件列出；`pack_hash` 为除 `HASHES.sha256` 外所有文件按路径排序后内容拼接的哈希。

### 6.3 「可复现」的准确定义（重要红线修正）

> 审计包支持的是**结论可复算 + 证据可核对**，**不承诺「重跑必然得到同一结果」**。公共节点数据可能滞后或重组、余额会变动、数据源会切换，重跑出现差异属于正常现象，差异本身应记录在 `sources.json` 而不是被抹平。
>
> 包内必须写明：本包是**公钥暴露面的证据快照**，不是安全认证、不是被攻击概率、不构成迁移或交易指令；结果以自建全节点索引为准。

### 6.4 不做的事

不含私钥、签名、交易原文构造逻辑；不自动上传；不含用户身份信息（地址本身是公开链上数据，但包内不附加任何自选标签 / 备注，除非调用方显式传入并知晓留存风险）；默认不生成，需 `--audit-pack PATH` 显式开启，并在文档提示文件留存风险。

---

## 7. 实施顺序与验收标准

| 步骤 | 内容 | 验收 |
| --- | --- | --- |
| S1 | `pyproject.toml` + `__init__.py` 导出 + `qrisk` 入口点 | `pip install -e .` 后可 import；核心依赖数不变 |
| S2 | `qrisk/api.py` facade + `qrisk/core.py` 再导出 + `QRiskError` 异常体系 | 109 项单测零回归；旧导入路径全部仍可用 |
| S3 | `SDK_API_VERSION` + 兼容 / 弃用策略 + 契约测试 | 单测断言版本号随预期变更；签名快照测试 |
| S4 | `--audit-pack` 与哈希口径 | 固定 fixture 的 `result_hash` 可复现；zip 内 6 类文件齐全、含免责 |
| S5 | 双语文档 + TESTS.md + 全量回归 + tag/Release | CLI/Web/CSV 输出逐字段不变（除新增字段）；Web 与 CLI JSON 除 `scanned_at` 外一致 |

**每一步单独提交、单独验证**，延续 v0.3 的节奏；任何一步导致 13 条风险规则或 `result_payload()` 既有字段变化，视为设计失败并回退。

**明确不做**：公网 SDK 服务 / 鉴权托管、密钥或交易相关 API、把 SDK 输出包装成「量子安全认证」、在公开仓库写入定价 / 授权 / 收款条款。

---

> **English summary (design draft, not implemented):** qrisk is already a library — `risk.assess_btc/assess_eth`, `confidence.assess`, `migration.recommendations`, `report.result_payload` are pure, network-free functions, and CLI/Web/CSV already share one payload. The real gaps are: no `pyproject.toml` (not installable), no public facade/`__all__`, no interface version separate from software and ruleset versions, and a scattered exception hierarchy. The design therefore adds a stable `qrisk.api` facade plus a re-export `qrisk.core` layer **without relocating existing modules or changing the 13 risk rules**, introduces three independent versions (`__version__`, `SDK_API_VERSION`, `RULESET_VERSION`) with an append-only payload policy, unifies exceptions under `QRiskError` (keeping `ValueError`/`RuntimeError` compatibility), and specifies the `--audit-pack` ZIP (manifest, result, evidence, sources, HASHES, README) with a fixed canonical-result hash. "Reproducible" is explicitly defined as *recomputable conclusion + verifiable evidence*, **not** *identical rerun results*, since public nodes lag, reorg and balance changes occur. Red lines unchanged: no private keys, no transactions, no custody, no absolute-safety claims, no Q-Day prediction, local-only web.
