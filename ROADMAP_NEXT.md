# qrisk v0.5+ 路线对齐（规划稿，未实现）

> **状态**：**规划文档，不是已交付功能说明**。当前稳定版本为 `v0.4.0`（见 [CHANGELOG.md](CHANGELOG.md)；v0.3 的交付记录见 [ROADMAP.md](ROADMAP.md)）。
> **范围**：把「技术产品化 → 生态底座 → 商业落地」三条线按成熟度对齐到版本里程碑，并对每一条可能的越界点预先加约束。
> **不在本文范围**：定价、授权条款、客户资质、收款与合同安排。公开仓库不放此类材料；商业化递进路径只在项目讨论中对齐，不落到代码与文档。
> **v0.4 实现记录**：SDK 化与审计包已随 `v0.4.0` 交付，见 [SDK_SPEC.md](SDK_SPEC.md)（已转为实现记录）与 [CHANGELOG.md](CHANGELOG.md)；本文余下部分为 **v0.5 及以后的规划**。

*English summary at the end.*

---

## 1. 三条线总览

| 线 | 阶段 | 核心命题 | 前置条件 |
| --- | --- | --- | --- |
| 技术产品化 | v0.4 ~ v0.5 | 从「自用 CLI」→「可被外部集成的标准化组件」 | v0.3 的配置、多源、批量、规则版本、日志底座（**已具备**） |
| 生态底座 | v1.0+ | 从「扫描工具」→「后量子迁移基础设施」 | 行业 PQC 标准落地、机构开始大规模迁移、插件契约稳定 |
| 商业落地 | 随技术成熟度递进 | 技术到哪一步，才做对应阶段的商业化 | 主体资质、合同与收款能力（**非技术任务，当前阶段不做**） |

**成熟度判断**：v0.2 完成功能闭环，v0.3 完成稳定性加固与规则可追溯，因此 v0.4 的 SDK 化已经具备底座——`risk.py` / `confidence.py` / `migration.py` 是零网络纯函数，`report.result_payload()` 是唯一序列化入口。SDK 化是**显式化既有契约**，不是重写核心（详见 SDK_SPEC 第 1 节）。

---

## 2. 中期：v0.4 ~ v0.5（产品化 + 集成友好）

### 2.1 SDK 化改造（P0，v0.4 第一步）

| 项 | 内容 |
| --- | --- |
| **现状** | 核心纯函数已存在，但无 `pyproject.toml`、无公开 facade、无接口版本号、异常体系分散 |
| **设计要点** | `qrisk.api` 稳定门面 + `qrisk.core` 再导出层；三个独立版本（`__version__` / `SDK_API_VERSION` / `RULESET_VERSION`）；`QRiskError` 异常体系；PEP 621 打包 + extras；字段只增不删 |
| **依赖** | 无（可立即启动） |
| **红线约束** | 不搬迁既有模块、不改 13 条规则、不改 `result_payload()` 既有字段；不引入第二套判定实现 |
| **验收** | `pip install -e .` 可 import；109 项单测零回归；SDK 与 CLI JSON 除 `scanned_at` 外一致；核心层在断网环境可调用 |

### 2.2 审计级证据包 `--audit-pack`（P0，v0.4）

| 项 | 内容 |
| --- | --- |
| **现状** | 单地址报告只输出等级与解释文案；`confidence_note` / `ruleset_version` / `sources.json` 的数据已在内存中，但未归档 |
| **设计要点** | ZIP：`manifest.json` + `result.json` + `evidence/` + `sources.json` + `HASHES.sha256` + `README.txt`；`result_hash` 用规范化 JSON（去 `scanned_at`）计算，保证结论可比对 |
| **依赖** | 2.1 的 `SDK_API_VERSION` 与版本三元组 |
| **红线约束** | **「可复现」= 结论可复算 + 证据可核对，不等于「重跑必然相同」**（公共节点滞后/重组、余额变动属正常）；默认关闭、显式开关并提示文件留存风险；不含私钥/签名/交易构造；包内附同源免责 |
| **验收** | 固定 fixture 的 `result_hash` 可复现；六类文件齐全且哈希自洽；manifest 含三版本与免责；不影响任何既有输出字段 |

### 2.3 Web 端私有部署增强（P1，v0.5）

| 项 | 内容 |
| --- | --- |
| **现状** | 本地 Web Demo：固定 `127.0.0.1`、内存缓存、关闭 `/docs`、单飞 + 最小间隔限流、无持久化 |
| **设计要点** | 企业**内网**私有部署模式：对接内部全节点（复用 v0.3 `EndpointPool` 自建端点，tier 3 优先）、批量地址导入、风险筛选仪表盘、批量导出审计包；权限、操作日志、留存周期配置 |
| **依赖** | 2.1 SDK、2.2 审计包、`qrisk/slog.py` 结构化日志（**已具备**） |
| **红线约束（张力最大）** | 与红线 4 有张力，必须附加：① **默认仍仅 `127.0.0.1`**；私有部署作为显式开关，绑定内网地址而非 `0.0.0.0` 公网；② 权限/操作日志/留存周期**默认关闭或最小化**，配置时提示数据留存风险；③ 不做面向公网的 SaaS、不做多租户；④ 不因私有部署改变「无 Cookie / 无 localStorage / 不持久化扫描结果」的默认语义；⑤ 不引入鉴权托管服务 |
| **验收** | 未开启开关时 Web 行为与 v0.3 完全一致；私有部署模式下端口绑定与日志落盘可测；权限/日志开关不改变 `/scan` 返回结构 |

### 2.4 风险维度扩展（P2，v0.5 或延后）

| 项 | 内容 |
| --- | --- |
| **现状** | 仅单地址 `ScanResult`；`batch.summarize()` 已有批次级统计（分母=成功扫描数、UNKNOWN 单列） |
| **设计要点** | ① 资产组合视角：按持仓金额加权**排序**迁移优先级；② EVM 合约账户：识别签名算法相关公开模式与公钥暴露面 |
| **依赖** | 2.1 SDK（新增纯函数层，不改 `risk.py`） |
| **红线约束** | ① 金额由调用方自行提供，**不接入交易所/钱包读取余额、不碰资产**；加权**只用于排序，不改 `risk`、`confidence`、`migration_tips` 任何取值**，且排序结果须标注「参考性排期，非迁移指令」；② 合约识别**只标注可验证的公开签名模式**，不做合约漏洞审计、不给「量子安全」结论，证据不足一律 UNKNOWN + `evidence_incomplete=True`；③ 沿用「仅本批次样本，不代表全网」口径 |
| **验收** | 同一 `ScanResult` 在加权前后逐字段一致（除新增排序字段）；合约样例的 13 条规则预期值不变；双语 README 明确标注新维度为「参考性」 |

---

## 3. 长期：v1.0+（行业生态底座）

**共同前置**：行业后量子地址标准（P2QRH / PQC 账户抽象等）正式落地、机构开始大规模迁移。当前 `BIP-360 P2QRH` 只做到**草案格式识别**（`pqc_candidate`），不构成任何迁移能力。

| 方向 | 内容 | 红线约束 | 验收要点 |
| --- | --- | --- | --- |
| **3.1 PQC 迁移全链路校验** | 只读核对新旧地址映射合规性、资产迁移完整性、是否遗漏历史暴露 UTXO/账户；定位为**迁移审计工具** | 与红线 1 有张力：输入只能是用户提供的地址映射/交易哈希，**不构造、不广播、不触碰私钥**；不提示「应如何转账」 | 给定 fixture 可复现「遗漏暴露」清单；无任何交易构造代码路径 |
| **3.2 周期性监控与告警** | 一批地址周期扫描，新交易导致公钥新增暴露时告警（webhook / 邮件回调） | 与红线 4 有张力：**默认关闭**、显式开关；监控数据**默认本地存储**、不强制上传；webhook/邮件属对外发送，必须单独开关 + 明确告知数据留存与外发风险；告警文案中性、不制造 Q-Day 焦虑 | 默认配置无任何外发请求；开关开启后告警内容可测且带免责 |
| **3.3 插件化生态框架** | 开放插件接口扩展新链、地址类型、风险因子、报告模板，不改主库 | 与红线 2 有张力：插件**不得覆盖 `result_payload()`、不得改 `risk.py` 13 条规则、不得引入私钥/交易能力**；需契约校验 + 加载审计日志；插件产生的新因子只能进解释层，不能提升既有等级口径 | 未注册插件时输出零变化；越界插件被拒绝并留日志 |
| **3.4 行业基准数据输出** | 定期输出匿名聚合的链上后量子暴露统计（各类型地址公钥暴露占比、ETH EOA 暴露比例） | 与红线 3 有张力：沿用 `batch.summarize()` 固定口径，**显式标注样本偏差与「不代表全网」**，中性表述、不做恐慌式营销、不预测 Q-Day；数据匿名聚合，不含单地址可识别信息 | 同一 fixture 数值可复现；报告含口径说明与免责；与 `scripts/aggregate.py` 口径差异有文档说明 |

> **方向 3.1 的能力边界由行业标准决定，不由本项目排期决定**：标准未落地前不新增猜测性判定（延续 v0.3 任务 39 的处理方式）。

---

## 4. 优先级与里程碑（建议，非排期承诺）

| 里程碑 | 内容 | 依赖顺序 |
| --- | --- | --- |
| **M1 → v0.4.0** | 2.1 SDK 化 + 2.2 审计包（P0）；**已交付**（SDK 规范 S1–S5 全部完成，见 CHANGELOG.md） | 无 |
| **M2 → v0.5.0** | 2.3 Web 私有部署增强；2.4 风险维度扩展按评估决定是否并入 | M1 |
| **M3 → v1.0.0** | 3.3 插件契约 + 3.4 基准数据（生态底座的技术准备） | 行业标准明朗 + M2 |
| **M4 → v1.x** | 3.1 迁移全链路校验 + 3.2 监控告警（均默认关闭） | 标准正式落地 |

每个里程碑复用 v0.3 的交付节奏：单独设计 → 单独提交 → 单测 + 冒烟 → 双语文档 + `TESTS.md` + `CHANGELOG.md` → tag/Release；发布前跑完 109 项单测、13 条风险规则、CLI/Web/CSV 输出一致性。

---

## 5. 红线约束矩阵

对规划逐条核对四条红线；「有张力」表示**不是禁止**，而是必须附加下列约束才允许进入实现阶段。

| 红线 | 规划中的相关条目 | 判定 | 必须附加的约束 |
| --- | --- | --- | --- |
| 1 绝不处理私钥 / 资产转移 / 托管 | 3.1 迁移全链路校验 | **有张力** | 只做事后只读核对；输入为用户提供的地址映射与交易哈希；无交易构造/广播代码；定位「迁移审计」而非「迁移执行」 |
| 1 | 2.4 资产组合加权 | **有张力** | 金额由调用方自行提供；不接交易所/钱包；只排序、不改任何既有判定字段 |
| 2 绝不宣传「量子安全」/ 百分百避险 | 2.4 合约账户风险识别、3.3 插件生态 | **有张力** | 合约只标注可验证的公开签名模式，不做漏洞审计、不给安全结论，证据不足即 UNKNOWN；插件不得覆盖 `result_payload()` 与 13 条规则，新因子只进解释层 |
| 2 | 2.2 审计包 | **需修正口径** | 「可复现」定义为结论可复算 + 证据可核对，公开承认重跑结果可能不同；包内附同源免责 |
| 3 不制造 Q-Day 焦虑、口径与 README 一致 | 3.4 行业基准数据、3.2 告警文案 | **有张力** | 固定统计口径 + 样本偏差说明 + 「不代表全网」；中性表述、不预测 Q-Day、不做恐慌式营销 |
| 4 公开服务慎做，优先本地 + 私有部署 | 2.3 Web 私有部署、3.2 webhook/邮件回调 | **有张力（最大）** | 默认 `127.0.0.1`；私有部署为显式内网开关、不做公网 SaaS/多租户；权限/日志/留存默认关闭或最小化；回调单独开关并告知外发与留存风险；监控数据默认本地 |
| 4 | 商业化第三阶段「B 端 API 服务」 | **超出技术范围** | 属对外服务形态，须严格客户资质审核、不面向 C 端；涉及主体资质、合同、收款，**不是技术任务，当前阶段不推进**；开源核心评估逻辑保持 MIT 与公开 |

**始终有效的全局约束**：`risk.py` 的 13 条规则改动需单独讨论；`result_payload()` 字段只增不删；UNKNOWN 不代表安全也不代表已暴露；所有结论以自建全节点索引为准；公开仓库不放资助、Sponsors、收款、授权条款类材料。

---

## 6. 明确不做

- 公网 SDK 服务 / 鉴权托管 / 多租户 SaaS；
- 私钥托管、签名构造、交易广播、自动迁移资产、冷钱包收款地址；
- 「量子安全认证」「百分百避险」类结论、Q-Day 预测、把 UNKNOWN 解释为安全；
- 把批次样本统计解释为全网暴露率、恐慌式营销表述；
- 为支持新链或插件而改动 `risk.py` 既有 13 条规则；
- 在公开仓库写入定价、企业版授权条款、客户资质、收款与申请材料。

---

> **English summary (planning only, not implemented):** With v0.2 (feature closure) and v0.3 (stability, config, multi-source, batch resume, ruleset versions, logging) done, v0.4 starts with SDK stabilisation (see SDK_SPEC.md) and `--audit-pack`, then v0.5 adds opt-in intranet private deployment and reference-only portfolio/contract dimensions. v1.0+ depends on industry PQC standards landing: migration *audit* (read-only), opt-in periodic monitoring, a plugin framework, and anonymised aggregate benchmarks. Commercialisation is deliberately **out of scope for this repository** (pricing, licensing, KYC, payment are non-technical and not for the current stage). Section 5 maps every planned item against the four red lines and lists the constraints required for the items with tension — notably private deployment and webhook/email callbacks (default off, intranet only, local storage, explicit retention warnings), migration checks (read-only, no transaction construction), and benchmark reports (fixed denominator, sample-bias wording, no Q-Day framing). The 13 risk rules and `result_payload()` remain append-only and unchanged.
