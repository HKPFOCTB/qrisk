# qrisk v0.3 路线规划（已交付，转为交付记录）

> **状态**：v0.3.0 已于 2026-12-12 交付（tag `v0.3.0`）。本文转为**规划与取舍记录**，不再代表待办清单；实际变更见 [CHANGELOG.md](CHANGELOG.md)，测试见 [TESTS.md](TESTS.md)。
> **目的**：把「用公共节点能不能稳定地拿到可复核的证据」和「拿到之后能不能汇总成可用结论」补齐，而不是扩大风险判定口径。

**交付对照**：A+D 作为一个整体落地（EndpointPool + 熔断/打分/交叉校验 + 配置化并发与最小间隔；限流保持保守的全局最小间隔，未引入完整令牌桶）；B 落地（JSON/Markdown 汇总报表）；C 按保守子集落地（只做 BIP-360 P2QRH 草案的**地址格式识别**，未扩展 BTC 脚本类型、未新增链）；里程碑合并为一次 v0.3.0 发布，未按 0.3.1/0.3.2 拆分。

*English summary at the end.*

---

## 1. 定位与不变的红线

v0.3 建议定性为**可靠性与可用性版本**：让同一个地址在公共节点抖动、限流、超时的情况下，更稳定地得到「可信的 UNKNOWN」而不是「看似安全的 LOW」；并让批量结果能汇总成报表。

**整个 v0.3 期间不变**：

- 判定层 / 置信度层 / 迁移建议层 / 报告层解耦；`qrisk/risk.py` 的 13 条规则分支保持可测、**默认不改**。
- 风险等级描述的是**公钥暴露面**，不是被攻击概率；UNKNOWN 既不代表安全也不代表已暴露。
- 不预测 Q-Day、不承诺绝对量子安全、不给转账或资产处置步骤。
- 不托管私钥、不构造交易、不广播交易；Web Demo 仍**仅本地运行**，不做成公开服务。
- CLI / Web / CSV 继续共用 `report.result_payload()`，不允许出现第二套判定实现。
- 公开仓库不放资助、收款、申请相关材料。

---

## 2. 四个方向

### 方向 A — 多数据源策略与降级

| 项 | 内容 |
| --- | --- |
| **目标** | 降低单一公共节点抖动、429、5xx、超时的影结果影响，把「数据源失败」与「地址无暴露证据」清晰区分开 |
| **现状** | `qrisk/btc.py` 只有 `DEFAULT_ESPLORA` 单点；`qrisk/eth.py` 只有 `DEFAULT_RPC` + `DEFAULT_BLOCKCHAIR` 单点。失败时归入 UNKNOWN + `evidence_incomplete`，但没有自动切换 |
| **设计要点** | ① 新增 `qrisk/sources.py` 抽象 `EndpointPool`：每类数据源维护候选列表（BTC Esplora 镜像；ETH 公共 RPC；ETH 索引服务），端点示例需逐一核对服务条款与可用性，**不作为承诺**；② 策略可配：`failover`（顺序回退）/ `round-robin`（轮询）；③ 健康检查 + 连续失败熔断 + 冷却时间，把故障端点临时摘除；④ **结果记录 `source_id`**（附加字段，不破坏现有载荷），并在置信度模块新增「数据源分歧」不确定性来源；⑤ 缓存键必须包含 `source_id`，否则跨节点复用会串数据；⑥ 全部端点失败 → UNKNOWN + `evidence_incomplete=True`，**绝不降级为 LOW** |
| **关键边界** | 不同节点可能因重组 / 缓存滞后返回不一致结果。**换节点后结果不同，不能被当作新证据，也不能改变风险等级**；多数据源只提升可用性，**不提升准确性**。文档必须写明这一点 |
| **代码切入点** | 新增 `qrisk/sources.py`；改 `qrisk/btc.py`、`qrisk/eth.py`、`qrisk/cache.py`（`cache_key`）、`qrisk/confidence.py`、`qrisk/models.py`（附加字段） |
| **风险** | 公共节点条款与速率差异；数据分歧导致误判；复杂度上升；被误读为「结果更准」 |
| **验收标准** | 注入模拟 429 / 500 / 超时可自动切换；全部端点失败时输出 UNKNOWN 且 `evidence_incomplete=True`；同一地址跨节点结果差异被记录且风险等级不变；缓存键含 `source_id` 的回归测试；现有 47 项单测零回归 |

### 方向 B — 导出增强：汇总风险统计报表

| 项 | 内容 |
| --- | --- |
| **目标** | 从「逐地址结果」升级到「批次级可复核统计」，输出 Markdown / JSON 汇总报表 |
| **现状** | `scripts/batch_scan.py` 只输出逐行 CSV；`scripts/aggregate.py` 只针对 BTC 抽样调查数据生成 `REPORT*.md`；`qrisk/report.py` 只渲染单地址 |
| **设计要点** | ① 新增 `qrisk/summary.py`（**纯函数、无网络**）：输入 `list[ScanResult]` 或批次 CSV，输出风险等级 × 链 × 地址类型分布、暴露率、置信度分布、`evidence_incomplete` 占比、迁移建议优先级分布、错误率；② **口径固定**：分母为「成功扫描的地址数」，UNKNOWN 与 `error` 单列、不并入暴露率；价值加权仅在有余额数据时计算并标注来源；③ CLI / 批量脚本新增 `--summary report.md` / `--summary-json summary.json`；④ 复用 `result_payload()`，不重复判定；⑤ 报表强制带免责与「以自建全节点索引为准」 |
| **关键边界** | 批次样本**不代表全网**；报表须显式写「仅本批次样本，抽样偏差自负」，避免被引用成「链上整体暴露率」 |
| **代码切入点** | 新增 `qrisk/summary.py`；改 `scripts/batch_scan.py`、`qrisk/report.py`、`qrisk/cli.py` |
| **风险** | 统计口径被误读；分母定义不一致导致数字不可复现；与 `aggregate.py` 的既有口径冲突 |
| **验收标准** | 固定样本 fixture 的汇总数值可复现；空批次 / 全错误批次不崩溃；UNKNOWN 不计入暴露率；Markdown 报表含免责与样本说明；与 `scripts/aggregate.py` 口径差异有文档说明 |

### 方向 C — 更多链 / 脚本类型支持

| 项 | 内容 |
| --- | --- |
| **目标** | 扩大覆盖，但**不破坏「公钥暴露面」这一核心口径** |
| **现状** | BTC：P2PK / P2PKH / P2WPKH / P2TR / P2SH（P2SH 为间接）；ETH：仅 EOA，合约账户单独标注 |
| **设计要点** | ① **先补 BTC 脚本类型**：P2WSH、P2SH 嵌套类型的更细识别、taproot script-path 与 key-path 区分，集中在 `qrisk/utils.py` / `qrisk/btc.py`；② 新增链前必须先回答「公钥从哪暴露」：**Solana 地址本身就是 ed25519 公钥**（base58 的 32 字节公钥），几乎所有地址天然「已暴露公钥」，与 BTC/ETH 的「哈希承诺 → 花费时才暴露」模型根本不同，直接套用会得到严重误导的结论；Cosmos 系多用 secp256k1 + 公钥哈希，模型更接近现有路径，但仍需单独建模；③ 因此建议 **v0.3 只做 BTC 脚本类型细化 + 对不支持的链给出明确 UNKNOWN / 拒绝提示**，把「新增链」延后到 v0.4，并先出一份独立研究说明 |
| **关键边界** | 不为新链在 `risk.py` 里临时开分支；不支持的类型**不做猜测**；新增脚本类型不得改变现有 13 条规则的预期值 |
| **代码切入点** | `qrisk/utils.py`、`qrisk/btc.py`；新链研究说明单独文档 |
| **风险** | 把 ed25519 地址当「哈希承诺」或把「公钥暴露」当「高危」都会误导；规则层分叉破坏可测性 |
| **验收标准** | 每种新增脚本类型有对应单测；不支持的链返回明确 UNKNOWN / 拒绝而非猜测；`risk.py` 现有 13 条规则零改动；双语 README 明确列出支持范围 |

### 方向 D — 更精细的速率控制与并发调度

| 项 | 内容 |
| --- | --- |
| **目标** | 批量扫描在公共节点限流下更稳、更可预测，且不把压力转嫁给公共接口 |
| **现状** | `scripts/batch_scan.py` 用线程池 `--workers` + 全局最小间隔 `--delay`；`qrisk/web.py` 有 `--min-interval` + single-flight；429 主要靠使用者手动调参 |
| **设计要点** | ① 新增 `qrisk/ratelimit.py`：令牌桶 / 每端点独立限流器，区分「请求间隔」与「并发上限」；② 429 / 503 自适应退避（指数退避 + 抖动），退避事件写入批次 `error` / 统计，**不静默吞掉**；③ 每端点独立配额，单地址失败不拖垮整批；重试设上限（默认不重试或最多 1 次），避免放大流量；④ 与方向 A 的熔断共享 `EndpointPool` 状态；⑤ **默认保守**：`workers <= 2`、间隔 `>= 0.5s`，遵守公共节点使用条款 |
| **关键边界** | 限流是「礼貌使用公共接口」，不是绕过限额；退避不得掩盖真实失败；不得因并发提升把 UNKNOWN 变成 LOW |
| **代码切入点** | 新增 `qrisk/ratelimit.py`；改 `scripts/batch_scan.py`、`qrisk/scan.py`、`qrisk/web.py`（复用限流器） |
| **风险** | 过度并发违反服务条款；退避掩盖失败；重试放大请求量 |
| **验收标准** | 模拟 429 验证退避且请求总数不放大；并发上限不被突破；失败地址记 `error` 不中断整批；默认参数下实测请求速率不超过约定阈值；Web 单飞行为不回归 |

---

## 3. 优先级与依赖

| 方向 | 建议优先级 | 理由 | 依赖 |
| --- | --- | --- | --- |
| A 多数据源与降级 | **P0** | 直接决定结果可信度与 UNKNOWN 比例；是 D 的共享底座 | 无 |
| D 速率控制与调度 | **P0** | 与 A 共用端点池 / 熔断，必须一并设计，否则会返工 | A 的 `EndpointPool` |
| B 汇总统计报表 | **P1** | 纯函数、无网络依赖、风险最低，可与 A/D 并行推进 | 载荷稳定后即可 |
| C 更多链 / 脚本类型 | **P2（建议延后）** | 需要独立密码学建模，口径风险最高；v0.3 只做保守子集 | 先出研究说明 |

> 优先级是**建议**，不是已排期承诺；若只想做一个方向，推荐 **A + D 作为一个整体**（单独做 A 或单独做 D 都会留下返工）。

---

## 4. 建议里程碑

| 里程碑 | 内容 | 交付 |
| --- | --- | --- |
| **M1 → v0.3.0** | `EndpointPool` + 限流 / 退避（A + D 底座），**不改风险判定** | 新增模块 + 故障注入单测；更新 TESTS.md 回归清单 |
| **M2 → v0.3.1** | 汇总风险统计报表（B） | `qrisk/summary.py` + Markdown / JSON 报表 + 固定 fixture 数值测试 |
| **M3 → v0.3.2** | BTC 脚本类型细化（C 的保守子集） | 新增脚本类型单测 + 支持范围说明；新链研究说明单独文档 |

每个里程碑统一要求：双语 README 同步、`CHANGELOG.md` 追加条目、`TESTS.md` 回归清单更新、tag + Release、发布前跑完现有 47 项单测与 13 条风险规则。

---

## 5. 明确不做（v0.3 范围外）

- 公网部署 / 反向代理 / 鉴权 / 多用户 / 持久化用户数据；
- 私钥托管、签名构造、交易广播、自动迁移资产；
- 资助、Sponsors、收款地址、grant 申请材料；
- Q-Day 预测、绝对量子安全承诺、把 UNKNOWN 解释为安全；
- 把批次样本统计解释为全网暴露率；
- 为支持新链而改动 `risk.py` 的既有 13 条规则。

---

## 6. 版本与验收节奏

- v0.3.x 保持 CLI 默认行为兼容；任何影响风险判定的改动需单独讨论，并同步更新 13 条规则测试与双语文档。
- 新增数据源 / 端点属于**可配置项**，默认值变更需写进 CHANGELOG 并说明「以自建全节点索引为准」不变。
- 每个 Release 复用 v0.2.0 的检查项：依赖清单、公共节点局限性、免责、回归结果、本地与远端 hash 一致。

---

> **English summary (delivered 2026-12-12 as v0.3.0; this file is now a record):** v0.3 is a reliability & usability release. A+D shipped together, B shipped, C shipped as a conservative subset (format recognition only), and the milestones were merged into one v0.3.0 release. See CHANGELOG.md for actual changes. Original plan: Four directions: **(A)** an `EndpointPool` with failover/round-robin across Esplora mirrors and ETH endpoints, health checks, circuit breaking, `source_id` in results and cache keys — improving availability, **not** accuracy; **(B)** a pure-function aggregate risk statistics report (Markdown/JSON) with a fixed denominator and explicit sample-bias wording; **(C)** finer BTC script-type coverage first, while new chains are deferred because e.g. Solana addresses *are* ed25519 public keys and cannot reuse the ECDSA hash-commitment model; **(D)** a token-bucket per-endpoint rate limiter with adaptive backoff on 429/503, conservative defaults, sharing state with A. Suggested priority: **A+D (P0, one shared foundation) → B (P1) → C (P2, deferred)**. Milestones M1/M2/M3 map to v0.3.0/0.3.1/0.3.2. Explicitly out of scope: public deployment, private keys, transactions, funding/sponsorship, Q-Day prediction, absolute-safety claims, and changing the 13 existing risk rules.
