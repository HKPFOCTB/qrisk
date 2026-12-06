# qrisk 变更日志 / Changelog

> 版本遵循语义化版本（SemVer）思路；本项目处于 0.x 阶段，次版本号变更可能包含新增能力，但**不改变已有风险判定口径**。
> 每个 tag 对应一个 GitHub Release，`main` 为开发分支。历史文档（如 `REPORT.md`、`ANNOUNCEMENT.md`）保留其生成时的版本标记，属于实测 / 发布快照，不代表当前工具版本。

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
