# qrisk v0.4 SDK 接口规范（已实现，转为实现记录）

> **状态**：**S1–S5 已全部按本规范实现并随 v0.4.0 发布**，本文转为**实现记录**；实际变更见 [CHANGELOG.md](CHANGELOG.md)，测试见 [TESTS.md](TESTS.md)。v0.4 之后的规划见 [ROADMAP_NEXT.md](ROADMAP_NEXT.md)。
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
def validate_address(address: str, chain: str = "auto",
                      strict: bool = True) -> AddressInfo: ...
def detect_chain(address: str) -> str: ...      # 再导出 scan.detect_chain，行为不变
def resolve_chain(address: str, chain: str = "auto") -> str: ...   # 再导出
```

`AddressInfo`（新增 dataclass，字段只增不减）：`address`、`chain`、`address_type`、`witness_version`（可选）、`valid`、`reason`。

- `strict=True`（**默认**）：校验失败抛 `InvalidAddressError`，与现有 CLI / Web 行为一致。
- `strict=False`：不抛异常，返回 `AddressInfo(valid=False, reason=...)`，供批量导入等场景逐条收集错误。

**层级关系（避免实现时重复校验或漏校验）**：现有 `scan.detect_chain()` 只做链类型识别（`0x`→eth、BTC 合法前缀→btc），**不做 checksum 完整性校验**；`scan.resolve_chain()` 在自动识别后补调 `utils.address_script()` 做完整性校验。`validate_address()` 必须复用 `resolve_chain()`，不得另写一套前缀判断；`address_type` / `witness_version` 由 `utils.address_script()` / `utils.bech32_decode()` 取得。

### 3.2 离线判定层（用户自带证据，不触发任何网络请求）

```python
def assess_btc(address_type, has_balance, exposures, spent_count=0,
               evidence_incomplete=False) -> tuple[RiskLevel, list[str]]: ...
def assess_eth(has_balance, recovered_pubkeys, is_contract,
               offchain_sig_hint=False, evidence_incomplete=False) -> tuple[RiskLevel, list[str]]: ...
def assess_confidence(result: ScanResult) -> ConfidenceAssessment: ...
def recommendations(result: ScanResult) -> list[MigrationTip]: ...
```

这一层是「拆出独立核心库」的实际落点：下游若已有自己的链上数据与索引，可以**只装核心依赖、完全离线**地得到与 qrisk 一致的判定、置信度和建议。

> **S3 契约复核修正**：设计稿初版把 `assess_eth` 写成 `(has_balance, has_exposure, is_contract, evidence_incomplete=False, offchain_sig_hint=False)`，与 `qrisk/risk.py` 实际签名不符。以**代码为准**修正为上面这行（第 2 参数是 `recovered_pubkeys`，两个布尔默认参数顺序为 `offchain_sig_hint` → `evidence_incomplete`）。S3 的 `contract.py` 冻结清单直接由 `inspect.signature` 生成形状快照，避免文档与代码再次漂移。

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
| `__version__` | `qrisk/__init__.py` | 软件发布版本 | 任何发布 |
| `SDK_API_VERSION` | `qrisk/api.py` | **对外接口契约**版本 | facade 签名、公开 dataclass 字段、公开 schema、异常语义变化 |
| `RULESET_VERSION` | `qrisk/ruleset.py` | 风险 / 置信 / 迁移**规则**版本 | 判定逻辑、置信映射、迁移建议文案变化，需同步更新 [ruleset-changes.md](ruleset-changes.md) |

**起始值（三条序列独立，不得对齐成同一个数）**：

| 序列 | v0.3.0 当前值 | v0.4 起始值 |
| --- | --- | --- |
| `__version__` | `0.3.0` | `0.4.0.dev0` → 发布时 `0.4.0` |
| `SDK_API_VERSION` | 不存在 | **`0.1.0`**（独立序列，刻意不叫 `0.4.0`，避免与软件版本混淆） |
| `RULESET_VERSION` | `0.3.1` | `0.3.1` 不变（S1–S4 均不改判定逻辑） |

`SDKContractError` 的触发场景明确为：契约快照校验发现 facade 签名、公开 dataclass 字段集合或 `result_payload()` 键集合与冻结清单不一致，而 `SDK_API_VERSION` 未同步提升。

**兼容承诺**：

- `result_payload()` 仍是唯一序列化入口，CLI / Web / CSV / SDK 不得出现第二套实现。区分两种载体：JSON **dict 字段只增、不改名、不删**；批量 **CSV 新列追加在末尾**（v0.3 的 `ruleset_version` 即按此规则），旧脚本按列名读取不受影响。
- `SDK_API_VERSION` 在 1.0 前采用 `0.x`：**破坏性变更只允许发生在 minor**，且必须在前一个 minor 已 `DeprecationWarning` 标记弃用，同时给出 CHANGELOG 条目 + 迁移说明；**1.0 之后主版本变动才允许破坏**。
- 弃用函数保留至少一个 minor，并 `DeprecationWarning`；不允许静默删除。
- 规则版本校验是**加载时**校验：`assert_ruleset_match(payload)` 不匹配即抛 `RulesetMismatchError`，避免用旧规则版本解释新报告。
- 文档口径：`SDK_API_VERSION` 与 `RULESET_VERSION` 写入每份审计包与汇总报表，使「同一份结论是用哪套接口、哪套规则算出来的」可追溯。

---

## 5. 打包与安装

新增 `pyproject.toml`（PEP 621 / setuptools），**可直接落地**，不引入任何新的核心运行时依赖（与 `requirements.txt` 的 5 个逐字一致）：

```toml
[build-system]
requires = ["setuptools>=61", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "qrisk"
dynamic = ["version"]
description = "On-chain quantum exposure scanner (research use only)"
requires-python = ">=3.10"
dependencies = [
  "requests>=2.28", "eth-account>=0.11", "eth-keys>=0.4",
  "eth-utils>=2.1", "rlp>=4.0",
]

[project.optional-dependencies]
web = ["fastapi>=0.100", "uvicorn>=0.23", "httpx>=0.24"]
persist = ["duckdb"]

[project.scripts]
qrisk = "qrisk.cli:main"

[tool.setuptools.dynamic]
version = { attr = "qrisk.__version__" }

[tool.setuptools.packages.find]
include = ["qrisk*"]

[tool.setuptools]
include-package-data = false
```

配套约束：

- `__init__.py` 在 **S1 只导出 v0.3 已有的稳定符号并加 `__all__`**（`__version__`、`RULESET_VERSION`、`ScanResult`、`RiskLevel`、`detect_chain`、`resolve_chain`、`scan_address`、`result_payload`、`assert_ruleset_match`、`InvalidAddressError`）。**不预先导出 S2 才存在的 `qrisk.api` facade 或 `SDK_API_VERSION`**——导出不存在的符号会让下游在 0.4 早期就踩空。`import qrisk` 不得触发 `web` / `batch` 等可选依赖。
- **CLI 入口点语义**：`cli.main()` 返回 `int`，console_scripts 由 `sys.exit(main())` 消费；退出码 `0` 成功 / `2` 校验或配置错误 / `2` 扫描失败，与 `python -m qrisk` 完全一致。
- **`static/` 边界已在 S5 解决**：v0.3 与 S1 阶段 `STATIC_DIR` 指向包**外**的 `../static`，wheel 不带静态页。S5 把 `static/` 用 `git mv` 移入 `qrisk/static/`，`web.py` 改为优先取包内路径并保留源码树旧路径作回退，`pyproject.toml` 加 `[tool.setuptools.package-data] qrisk = ["static/*.html", "static/*.css", "static/*.js"]`。验证方式：构建 wheel → 隔离 venv 安装 → `importlib.resources` 可读 `static/index.html`、`web.STATIC_DIR.is_dir()`、`qrisk web` 静态路由可用。Web 仍仅 `127.0.0.1`。
- `[project.optional-dependencies]` 与 `requirements-web.txt`、`requirements-lock.txt` 的口径一致：核心 5 依赖锁定不变，Web / DuckDB 均为可选、不进核心锁定文件。
- **CLI `--version` 补齐**：v0.3 只有 `qrisk batch --version` / `scripts/batch_scan.py --version`，主 CLI 无 `--version`，导致 S1 的入口点验收命令不成立。S1 在 `build_parser()` 加一行 `action="version"`，取值直接读 `__version__`，与 `importlib.metadata.version("qrisk")` 一致；不改退出码体系、不改任何既有参数。
- **传递依赖解析提示**：`pip install -e .` 会让 pip 按 5 个范围约束**重新解析传递依赖**（实测把 `pycryptodome` 由 `4.3.0` 解析为 `3.24.1`，因 `eth-keyfile<4` 的约束；109 项单测在该环境下仍全绿）。这与 `requirements-lock.txt` 已记录的取舍一致，不是回归。需要精确复现时用 `pip install -r requirements-lock.txt`，再 `pip install -e . --no-deps`。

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
- `HASHES.sha256` 逐文件列出，并单列 `result_hash` 与 `pack_hash` 两行；`pack_hash` = 除 `HASHES.sha256` **自身**外所有文件按路径排序、内容顺序拼接后的 sha256（不含 `HASHES.sha256`，避免自引用）。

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
| S1 | `pyproject.toml` + `__init__.py` 导出已有稳定符号与 `__all__` + `qrisk` 入口点 + CLI `--version` 补齐 | 见下方 S1 验收命令；核心依赖数仍为 5；109 项单测零回归；13 条风险规则零改动 |
| S2 | `qrisk/api.py` facade + `qrisk/core.py` 再导出 + `QRiskError` 异常体系 + `SDK_API_VERSION="0.1.0"` | 109 项单测零回归；旧导入路径全部仍可用；三版本互不相等 |
| S3 | 兼容 / 弃用策略落地 + 契约快照测试 | 单测断言版本号随预期变更；`inspect.signature` 与冻结 schema 键集合校验 |
| S4 | `--audit-pack` 与哈希口径 | 固定 fixture 的 `result_hash` 可复现；zip 内 6 类文件齐全、含免责 |
| S5 | wheel 打包 `static/`、双语文档 + TESTS.md + 全量回归 + tag/Release | CLI/Web/CSV 输出逐字段不变（除新增字段）；Web 与 CLI JSON 除 `scanned_at` 外一致；wheel 隔离 venv 静态页可读 |

**S1 验收命令（固定）**：

```bash
pip install -e .
python -c "import qrisk; print(qrisk.__version__, sorted(qrisk.__all__))"
qrisk --version && python -m qrisk config show
python -m unittest discover -s tests        # 109 项
python -c "import sys, qrisk; assert 'fastapi' not in sys.modules and 'qrisk.web' not in sys.modules"  # 可选依赖未被 import
```

补充：新目录下 `import qrisk` 成功（不再需要把仓库加进 `PYTHONPATH`）；`qrisk --version` 与 `__version__` 一致；`python -m qrisk` 与 `qrisk` 入口点退出码一致。

**S1 / S2 边界**：S1 不创建 `qrisk/api.py`、不定义 `SDK_API_VERSION`、不引入 `QRiskError`；只把 v0.3 已有符号显式化，唯一一处 CLI 改动是 `--version`。这样 S1 是纯打包改动，零判定风险，也保证 `__version__` 动态读取不触发可选依赖。

**每一步单独提交、单独验证**，延续 v0.3 的节奏；任何一步导致 13 条风险规则或 `result_payload()` 既有字段变化，视为设计失败并回退。

**明确不做**：公网 SDK 服务 / 鉴权托管、密钥或交易相关 API、把 SDK 输出包装成「量子安全认证」、在公开仓库写入定价 / 授权 / 收款条款。

---

> **English summary (implemented in v0.4.0; this file is now an implementation record):** qrisk is already a library — `risk.assess_btc/assess_eth`, `confidence.assess`, `migration.recommendations`, `report.result_payload` are pure, network-free functions, and CLI/Web/CSV already share one payload. The real gaps are: no `pyproject.toml` (not installable), no public facade/`__all__`, no interface version separate from software and ruleset versions, and a scattered exception hierarchy. The design therefore adds a stable `qrisk.api` facade plus a re-export `qrisk.core` layer **without relocating existing modules or changing the 13 risk rules**, introduces three independent versions (`__version__`, `SDK_API_VERSION`, `RULESET_VERSION`) with an append-only payload policy, unifies exceptions under `QRiskError` (keeping `ValueError`/`RuntimeError` compatibility), and specifies the `--audit-pack` ZIP (manifest, result, evidence, sources, HASHES, README) with a fixed canonical-result hash. "Reproducible" is explicitly defined as *recomputable conclusion + verifiable evidence*, **not** *identical rerun results*, since public nodes lag, reorg and balance changes occur. Red lines unchanged: no private keys, no transactions, no custody, no absolute-safety claims, no Q-Day prediction, local-only web. **All of S1–S5 shipped in v0.4.0**: `pyproject.toml`, `__init__.py` exports plus `__all__`, the `qrisk` console script and `--version` (S1); `qrisk.api` / `qrisk.core` / `QRiskError` with `SDK_API_VERSION = 0.1.0` (S2); `qrisk/contract.py` with 18 frozen checks and the `qrisk contract` command (S3); `--audit-pack` ZIP with canonical hashes (S4); `static/` moved inside the package with `package-data` so wheels serve the local web page (S5). Verified: 148/148 unit tests, 13/13 risk rules, wheel install in an isolated venv. See CHANGELOG.md and TESTS.md.
