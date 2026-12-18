# qrisk 变更日志 / Changelog

> 版本遵循语义化版本（SemVer）思路；本项目处于 0.x 阶段，次版本号变更可能包含新增能力，但**不改变已有风险判定口径**。
> 每个 tag 对应一个 GitHub Release，`main` 为开发分支。历史文档（如 `REPORT.md`、`ANNOUNCEMENT.md`）保留其生成时的版本标记，属于实测 / 发布快照，不代表当前工具版本。

---

## v0.4.0 — 2026-12-18

**定位**：SDK 化与集成友好版本。把 v0.3 已有的隐式契约**显式化、版本化、可安装**，并补上机构存档所需的审计证据包。`qrisk/risk.py` 的 13 条风险规则分支**零改动**，`_decide_level` 与迁移建议分级逻辑不变；`report.result_payload()` 仍是唯一序列化入口，17 个既有字段一字未动。

### S1–S5 交付清单

| 步骤 | 能力 | 入口 |
| --- | --- | --- |
| S1 | PEP 621 打包：`pyproject.toml`（核心 5 依赖、web/persist extras）、`__init__.py` 公开 API 面 + `__all__`、`qrisk` console script、CLI `--version` | `pip install -e .`、`qrisk --version` |
| S2 | `qrisk.api` 稳定门面 + `qrisk.core` 纯函数再导出层 + `QRiskError` 异常体系；`SDK_API_VERSION = 0.1.0`；`validate_address()` / `AddressInfo` | `import qrisk`、`from qrisk import api, core` |
| S3 | 契约快照与漂移检测：冻结 10 个签名、6 个公开 dataclass 字段集、`result_payload()` 17 键、`api.__all__`；`qrisk contract` 子命令 | `qrisk/contract.py` |
| S4 | 审计级证据包 `--audit-pack PATH`：ZIP 含 manifest / result / evidence / sources / HASHES / README，规范化 `result_hash` 与 `pack_hash`，`verify_audit_pack()` | `qrisk/auditpack.py` |
| S5 | `static/` 移入包内 + `package-data`，wheel 安装亦可提供本地 Web 页；双语文档、TESTS.md、全量回归 | `qrisk/static/` |

**契约复核修正两处**：SDK 设计稿初版的 `assess_eth` 参数名/顺序与代码不符（以 `risk.py` 为准：`recovered_pubkeys`、`offchain_sig_hint` 在 `evidence_incomplete` 前）；`static/` 原在包外，wheel 不带静态页，已在 S5 修正。

### 兼容性与显式开关

- CLI / CSV / JSON / Markdown / Web 输出与 v0.3 逐字段一致（Web 与 CLI JSON 除 `scanned_at` 外相同）；批量 CSV 列名与顺序不变。
- 三个版本**互相独立**：`__version__ = 0.4.0`（软件）、`SDK_API_VERSION = 0.1.0`（接口契约）、`RULESET_VERSION = 0.3.1`（判定规则，未变）。
- `qrisk.core` 零网络、零配置；`import qrisk` 不触发 `web` / `batch` 等可选依赖；既有导入路径（含 `qrisk.scan.detect_chain` 等）全部保持可用。
- 异常统一继承 `QRiskError`，同时保留 `ValueError` / `RuntimeError` 多重继承，v0.3 的 `except ValueError` 代码不受影响。
- **`--audit-pack` 默认关闭**：显式开关、提示文件留存风险；不含私钥/签名/交易构造、不自动上传、不附加调用方身份标签。保存提示走 stderr，保证 `--json --audit-pack` 的 stdout 仍是纯 JSON。
- **Web 原则不变**：仅 `127.0.0.1`、进程内 `MemoryCache`、不落盘、不保存输入地址与结果；移动 `static/` 只是打包位置变化，不改变运行行为。

### 依赖

核心依赖未变：Python 3.10+（3.11 验证）、`requirements.txt` 5 个直接依赖、`requirements-lock.txt` 27 个固定版本继续适用。新增能力全部使用标准库（`inspect` / `dataclasses` / `zipfile` / `hashlib` / `tomllib`）；`pyproject.toml` 的 `web` / `persist` extras 对齐 `requirements-web.txt` 与可选 DuckDB。`pip install -e .` 会按范围约束重新解析传递依赖（实测 `pycryptodome` 4.3.0 → 3.24.1，与 lock 文件已记录取舍一致），精确复现请用 `pip install -r requirements-lock.txt` 后再 `pip install -e . --no-deps`。无需 API Key。

### 公共节点局限性与风险提示

- 沿用 v0.3 全部口径：Esplora 约 25 笔上限、Blockchair 限额与滞后、公共 RPC 速率限制；**多数据源只提升可用性，不提升判定准确性**；结果以自建全节点索引为准。
- 审计包的「可复现」= **结论可复算 + 证据可核对**，**不承诺重跑必然得到同一结果**（重组 / 余额变动 / 数据源切换都会造成差异）。包内 `README.txt` 与 `manifest.json` 明确写出此口径与免责。
- `evidence/` 是**扫描结果中的暴露证据记录**（txid / mechanism / pubkey_hex / verified），不含可重放的原始交易体；`sources.json` 记录端点最终状态与分歧，健康探测/熔断事件在结构化日志（`--log-file`）中。

### 免责声明

沿用五条红线不变：仅学术与安全研究、不预测 Q-Day；评级描述**暴露面**而非被攻击概率；非正式安全审计报告；PQC 也有密码假设风险、不存在绝对量子安全；不托管私钥、不构造交易、禁止非法用途。

### 验证

单测 **148/148**（v0.3 的 109 项 + v0.4 的 39 项：SDK/api 18 + 契约 10 + 审计包 11）；风险规则 13/13；契约快照 18 项冻结校验；`qrisk contract`、CLI 文本/JSON/MD、CSV 批量、持久缓存、`cache clear`、Web HTTP 烟测（含 `/static/*`）、配置优先级、多源切换、批量续扫、四份输出 `ruleset_version`、`--audit-pack` 端到端与 `verify_audit_pack()`、wheel 构建 + 隔离 venv 安装验证全部通过。

> **English summary:** v0.4.0 is an SDK/integration release. It adds PEP 621 packaging with a public `__init__` API surface and console script (S1), a stable `qrisk.api` facade plus `qrisk.core` pure-function re-export layer and a unified `QRiskError` hierarchy (S2), a contract snapshot with drift detection and the `qrisk contract` command (S3), and an opt-in `--audit-pack` ZIP with a canonical `result_hash`, `pack_hash` and `verify_audit_pack()` (S4); S5 moves `static/` into the package so wheels serve the local web page too. Three independent versions: software `0.4.0`, SDK contract `0.1.0`, ruleset `0.3.1` (unchanged). The 13 risk rules, `_decide_level`, and the 17 existing `result_payload()` fields are untouched; CLI/CSV/JSON/Markdown/Web outputs are field-identical to v0.3. "Reproducible" explicitly means *recomputable conclusion + verifiable evidence*, **not** identical reruns. Core deps unchanged; all new code uses the standard library. Verified: 148/148 unit tests, 13/13 risk rules, 18 contract checks, full CLI/Web/CSV/cache/config/batch/audit-pack regression and wheel install in an isolated venv. Same red-line disclaimer as v0.3.0.

---

## v0.3.0 — 2026-12-12

**定位**：可靠性与可用性版本——加固数据源、批量扫描、配置化、规则可追溯。`qrisk/risk.py` 的 13 条风险规则分支**零改动**，置信等级决策（`_decide_level`）与迁移建议分级逻辑不变；所有输出仍由 `report.result_payload()` 同源生成。

### 任务与能力清单（任务 34–40）

| 任务 | 能力 | 入口 |
| --- | --- | --- |
| 34 | 配置模块：内置默认 → `./qrisk.toml` → `QRISK_*` 环境变量；数据源列表、超时/重试、批量并发/间隔、Web 限流开关、缓存参数 | `qrisk/config.py`、`qrisk config show`、`qrisk.toml.example` |
| 35 | `DataSource` 抽象 + `EndpointPool`：健康探测、熔断切换、打分（自建>官方>公共）、多源交叉校验、全挂明确报错 | `qrisk/sources.py`、`scan_address(pool=...)` |
| 36 | `qrisk batch` 子命令；配置化并发/间隔、`--state`/`--resume` 断点续扫、汇总 JSON/MD、`--failed-csv` | `qrisk/batch.py`（旧 `scripts/batch_scan.py` 同源薄包装） |
| 37 | `RULESET_VERSION` 绑定风险/置信/迁移规则；四份输出加 `ruleset_version`；变更清单与校验 | `qrisk/ruleset.py`、`ruleset-changes.md` |
| 38 | 结构化 JSON Lines 日志（debug/info/warning/error），默认静默、`--verbose`/`--log-file` 显式开关 | `qrisk/slog.py` |
| 39 | BIP-360（P2QRH）草案地址格式识别；实验性后量子脚本标签与专用迁移建议 | `utils.address_script`、`migration.py` |
| 40 | 双语文档、TESTS.md、集成测试、全量回归、版本标记 | 见下文「验证」 |

### 兼容性与显式开关

- CLI 默认行为、风险等级判定、JSON/Markdown/终端输出与 v0.2 兼容；批量 CSV **原有 16 列列名与顺序不变**，仅末尾追加 `ruleset_version`。
- 所有持久化与外部数据源配置均为**显式开关 + 文档风险提示**：`--persist-cache`、`--state`/`--resume`、`--log-file`、`[features].multi_source`、`self_hosted_*` 端点；默认全部关闭/沿用 v0.2。
- **Web 原则不变**：仅 `127.0.0.1`、只用进程内 `MemoryCache`、不落盘、不保存输入地址与结果；`web.rate_limit_enabled` 为单独开关（默认开启）。
- `RULESET_VERSION`：`0.3.0` → **`0.3.1`**（任务 39 新增迁移建议后按规则提升，见 `ruleset-changes.md`）；与软件版本独立。
- 历史快照（`REPORT*.md`、`ANNOUNCEMENT.md`、`data/btc_summary.json`）仍保留 `v0.1.0` 标记，未重跑。

### 依赖

核心依赖未变：Python 3.11 验证、`requirements.txt` 5 个直接依赖、`requirements-lock.txt` 27 个固定版本继续适用。v0.3 新增能力使用标准库 `tomllib`（Python 3.11 内置）；`fastapi`/`uvicorn`/`httpx` 仍为 Web Demo 可选依赖，`duckdb` 仍为可选缓存后端。无需 API Key。

### 公共节点局限性与风险提示

- Esplora 约 25 笔上限、Blockchair 限额与滞后、公共 RPC 速率限制与缓存滞后——**多数据源只提升可用性，不提升判定准确性**；节点分歧写入 `confidence_note` 且不覆盖风险等级，全部不可用时返回明确错误而非虚假结论。结果仍以自建全节点索引为准。
- 自建 Bitcoin Core RPC 只参与健康探测与打分：Bitcoin Core 没有按地址取余额的轻量只读方法，关键事实比对走 Esplora 兼容端点。
- `--log-file` 会写入地址与端点信息，`--state` 会写入已完成地址，均为显式持久化开关，需自行管理文件权限与留存。
- 汇总报表只描述**本批次样本**，不代表全网暴露率；PQC 地址识别只是格式识别，草案未定案，不代表量子安全。

### 免责声明

沿用 v0.2.0 五条红线不变：仅学术与安全研究、不预测 Q-Day/量子计算机上线时间；评级描述**暴露面**而非被攻击概率；非正式安全审计报告、不可单独作为资产处置依据；PQC 也有密码假设风险、不存在绝对量子安全；不托管私钥、不构造交易、禁止非法用途。

### 验证

单测 **109/109**（v0.2 的 47 项 + v0.3 的 62 项，分解见 `TESTS.md`）；风险规则 13/13；地址校验、CLI 文本/JSON/Markdown、CSV 批量、持久缓存、`cache clear`、Web HTTP 烟测、配置优先级、多源切换、批量续扫端到端、四份输出 `ruleset_version` 全部通过。Web 与 CLI JSON 除 `scanned_at` 外逐字段一致。

> **English summary:** v0.3.0 is a reliability/usability release adding a TOML+env config layer, a `DataSource`/`EndpointPool` abstraction with health probes, circuit breaking, scoring and cross-checks, a `qrisk batch` subcommand with resume/aggregate reports/failed CSV, ruleset versioning with an audit changelog, structured JSON-lines logging, and format-only recognition of BIP-360 P2QRH-style addresses. The 13 risk rules and the `_decide_level` logic are untouched; all outputs remain homomorphic through `result_payload()`. Every persistence or external-source capability is an explicit opt-in with documented risk notes; the web demo stays localhost-only with in-memory cache. Multi-source improves availability, not accuracy — disagreements go to `confidence_note` without overriding the risk level. Verified: 109/109 unit tests, 13/13 risk rules, full CLI/CSV/Web/cache/config/integration smoke tests. Same red-line disclaimer as v0.2.0.

---

## v0.2.0 — 2026-12-06

**定位**：把 v0.1 的单地址扫描，扩展为「可批量、可复用、可解释、可本地演示」的稳定版本。`qrisk/risk.py` **零改动**，13 条风险规则分支行为与 v0.1.0 完全一致。

### 新增能力

| 能力 | 入口 | 说明 |
| --- | --- | --- |
| 持久缓存 | `--persist-cache` / `qrisk/pcache.py` | SQLite 默认、DuckDB 可选；LRU + TTL、线程安全、跨进程 / 跨批次复用；与内存缓存接口一致 |
| CSV 批量扫描与输出 | `scripts/batch_scan.py` | 线程池并发、最小请求间隔、错误隔离、进度走 stderr；输出列含 `confidence`、`migration_tips`、`error` |
| 置信度与证据权重 | `qrisk/confidence.py` | `high/medium/low/unknown` + 证据权重（链上已校验 / 未校验 / 统计推断 / 间接）+ 不确定性来源；**不改变风险等级** |
| 后量子迁移建议 | `qrisk/migration.py` | 按「风险 × 链 × 地址类型」绑定，四级优先级 `now/plan/watch/info`；只给研究方向，不预测 Q-Day、不给转账步骤 |
| 本地 Web Demo | `qrisk web` / `qrisk/web.py` | 仅监听 `127.0.0.1`；唯一接口 `POST /scan`；与 `--json` 共用 `result_payload()`；不落盘、无 Cookie / localStorage |

### 配套改进

- 统一扫描入口 `qrisk/scan.py`（`detect_chain` / `resolve_chain` / `scan_address`），CLI 保持兼容导出。
- 统一载荷 `report.result_payload()`：文本 / JSON / Markdown / CSV / Web 五条出口字段一致（除 `scanned_at`）。
- 缓存统计字段统一：`backend/entries/hits/misses/expired/evictions/hit_rate`；新增 `qrisk cache clear` 子命令；DuckDB 未安装时警告并自动降级 SQLite（统计里 `downgraded: true`）。
- Web 边界：host 固定回环地址、关闭 `/docs` 与 `/openapi.json`、统一错误 JSON、格式校验先于限流、限流按「上次扫描结束」计时、single-flight 互斥。
- 双语 README 与截图、中文字体子集同步更新。

### 兼容性

- **无破坏性变更**：CLI 默认行为、风险等级判定、JSON 顶层字段与 v0.1.0 兼容；新增字段均为附加。
- `__version__` 更新为 `0.2.0`（`scripts/batch_scan.py --version`、`scripts/survey_btc.py` 使用）。
- `data/btc_summary.json` 与 `REPORT*.md` 保留 `v0.1.0` 标记 —— 它们是当时的实测快照，**未重跑**，不代表当前工具版本。

### 依赖

| 类别 | 内容 |
| --- | --- |
| 运行环境 | Python 3.11（验证环境）；3.10+ 可运行，其他版本以实际解析结果为准 |
| 核心 CLI / 批量 | `requirements.txt`：`requests`、`eth-account`、`eth-keys`、`eth-utils`、`rlp`（5 个直接依赖） |
| 精确复现 | `requirements-lock.txt`：27 个固定版本（含传递依赖）；v0.2.0 复核后核心依赖未变，继续适用 |
| Web Demo（可选） | `requirements-web.txt`：`fastapi>=0.100`、`uvicorn>=0.23`、`httpx>=0.24`；**未安装不影响 CLI / 批量**，`qrisk web` 会给出安装提示并退出 |
| DuckDB（可选） | `pip install duckdb`；未安装时自动降级 SQLite |
| 外部服务 | 公共只读接口（Blockstream Esplora、Blockchair、公共 ETH JSON-RPC）；**无需 API Key** |

### 公共节点的局限性（重要）

| 数据源 | 局限 | 工具内的处理 |
| --- | --- | --- |
| Blockstream Esplora | 免费接口交易返回约 25 笔上限、分页能力有限；偶发 429 / 5xx / 超时；余额可能短时跳变 | 用 `spent_txo_count` 等全量统计字段兜底；触及上限即标记 `evidence_incomplete=True`，靠「未发现证据」得出的低 / 中风险**降级为 UNKNOWN** |
| Blockchair（ETH 交易枚举） | 免费索引有 limit、可能滞后 | 触及 limit 同样标记证据不完整；**标准 JSON-RPC 本身无法按地址枚举历史交易**，这是协议层硬约束，不是实现选择 |
| 公共 ETH JSON-RPC | 速率限制、缓存节点可能滞后 | 超时 / 429 归入 UNKNOWN + `evidence_incomplete`，不猜测为「安全」 |

- UNKNOWN **既不代表安全也不代表已暴露**；`evidence_incomplete` 是显式标记，绝不静默当作低风险。
- 结果**以自建全节点索引为准**。v0.3 规划中的多数据源 / 降级策略旨在提升**可用性**，**不等于提高判定准确性**。
- 工具不托管私钥、不构造交易、不广播交易；缓存只存公开链上响应（JSON），不存私钥或本地状态。

### 免责声明（红线）

1. 仅用于学术与安全研究；不预测量子计算机上线时间，不代表地址会立刻被攻击。
2. 评级描述的是**公钥暴露面**，不是被攻击概率；公钥暴露 ≠ 私钥被盗。
3. 输出不是正式安全审计报告，不可单独作为资产处置决策依据；迁移建议只是讨论清单，不含转账或资产处置步骤。
4. 后量子密码（PQC）本身也有密码假设风险，不存在绝对「量子安全」。
5. 禁止用于攻击、盗窃、资产劫持等非法用途。

### 验证

- 单元测试 47/47（缓存 11 + 迁移建议 9 + 置信度 13 + Web 14）；风险规则 13/13；地址校验 4 合法 + 4 非法。
- CLI 文本 / JSON / Markdown、CSV 批量、持久缓存、`cache clear`、Web HTTP 烟测全部通过。
- Web 与 CLI 的 JSON 除 `scanned_at` 外逐字段一致。

> **English summary:** v0.2.0 adds a persistent SQLite/DuckDB cache, CSV batch scanning, confidence & evidence-weight annotations, post-quantum migration guidance, and a localhost-only web demo — all sharing one payload builder. Risk rules are unchanged; no breaking CLI changes. Optional web deps (fastapi/uvicorn/httpx) and DuckDB are not part of the locked core deps. Public Esplora / Blockchair / RPC endpoints are rate-limited and may truncate evidence; truncated evidence is downgraded to UNKNOWN and must be confirmed against a self-hosted full-node index. Research use only — not an audit, not a Q-Day prediction, no private keys, no transactions.

---

## v0.1.x — 2026-12-05 / 06（基线加固）

- 可配置缓存（`--cache-ttl` / `--cache-size` / `--cache-stats` / `--no-cache`）与日志级别（`--verbose` / `--quiet`，日志走 stderr 不污染报告）。
- 固定依赖锁定 `requirements-lock.txt`（27 包）；移除与 `eth-keyfile<4` 冲突的 `pycryptodome` 固定项。
- 双语 README 补充缓存、地址校验、ETH RPC 协议约束与测试说明。

> **English:** hardening release — configurable cache, log levels, pinned dependency lock, bilingual docs.

---

## v0.1.0 — 2026-12-05（首个稳定基线）

- BTC / ETH 单地址扫描：公钥暴露证据 + 当前余额 → 高 / 中 / 低 / 未知。
- BTC：P2PK / P2PKH / P2WPKH / P2TR / P2SH，从 scriptSig / witness 提取公钥并校验 hash160；P2TR tweaked x-only 公钥差异单独说明。
- ETH：EOA 地址由 `keccak256(pubkey)[12:]` 派生、从签名 `(r,s,v)` 恢复公钥；合约账户与 EIP-7702 委托 EOA 单独标注；`--offchain-sig-hint`。
- 地址强校验（Base58Check / Bech32 checksum / `0x` + 40 hex）；证据完整性降级；文本 / JSON / Markdown 报告。
- 开放数据抽样报告（15 区块 / 150 地址）：地址暴露率 60.7%、价值加权 28.4%、复用放大 54 个（36.0%）。

> **English:** first stable baseline — single-address BTC/ETH public-key exposure scanner with strict address validation, evidence-completeness downgrade, and a reproducible open-data survey.
