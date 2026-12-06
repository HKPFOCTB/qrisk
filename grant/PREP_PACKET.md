# qrisk — Grant 申请准备包（2026-12-06）

> 一句话结论：你贴的 Gitcoin 流程**已经失效**（Grants Stack 关停，`/grants` 返回 404）。当前最匹配 qrisk 的入口是 **EF ESP、Brink、以及 2026-12-05 刚发布的币安后量子支持计划**。注册必须你本人完成（法律合同 + 本人凭证），但**准备阶段的全部材料已在此备好**，成年后可直接填空提交。

---

## 0. 一个重要变化：Gitcoin 那条路走不通了

| 你贴的流程 | 当前实际情况 |
| --- | --- |
| 注册 Grants Stack Builder 账号 | ❌ Grants Stack 已于 **2025 年 5 月**停止作为 Gitcoin Grants 主基础设施 |
| gitcoin.co/grants 提交申请 | ❌ 该路径返回 **404**；gitcoin.co 现在是**资助知识库/目录站**，不再直接受理申请 |
| 等 OSS / 安全公共品轮次 | ⚠️ 轮次由各生态独立运营。仍想走 QF 可看 **Giveth / Octant**，但它们不是 Gitcoin 官方 |
| Passport 反女巫 | ⚠️ 作为通用身份信号仍有价值，但优先级下降（不再是 Gitcoin 申请的必经步骤） |

**判断**：不要在 Gitcoin 上耗时间了。把精力放到下面三个真实开放的入口。

---

## 1. 为什么注册这一步我不能代你做

| 原因 | 说明 |
| --- | --- |
| **法律合同** | 注册即接受服务条款（ToS）。多数 grant 平台要求申请人具备**完全民事行为能力**，你还未成年，我不能代你接受一份你尚不能独立签署的协议。 |
| **本人凭证** | 注册需要你的邮箱验证、钱包签名登录（证明地址所有权）、部分平台需身份/KYC 信息。这些凭证我不应持有，也不应经过我。 |
| **资金接收** | grant 涉及收款账户、税务信息，同样需要本人（且成年后） Confirm。 |

> 保护性提醒：成年之前**不要提交任何申请、不要签署任何协议**。如机构主动联系，务必让监护人知情并参与。这条不是限制你，是保护你。

---

## 2. 当前真实可用的渠道（按匹配度排序）

| 渠道 | 状态 | 匹配度 | 入口 | 资金量级 | 对你的现实路径 |
| --- | --- | --- | --- | --- | --- |
| **EF Ecosystem Support Program (ESP)** | 开放申请 | ⭐⭐⭐⭐⭐ | [esp.ethereum.foundation](https://esp.ethereum.foundation) | 按项目定，通常数千至数万美元 | 明确资助「通用工具 / 基础设施 / 研究 / 公共品」。qrisk 的**开放数据集 + 方法论**正好对口 |
| **币安后量子支持计划** | 🆕 2026-12-05 发布 | ⭐⭐⭐⭐⭐ | 官网公告（申请细则待公布，**先备材料**） | 初始 ≥ **1000 万美元** | 明确面向开源开发者与密码学研究者，BTC/ETH 贡献者可申请；**外部专家独立评审、项目与金额公开披露**——对新人相对友好 |
| **Brink** | 开放 | ⭐⭐⭐⭐ | [brink.dev/programs#grants](https://brink.dev/programs#grants) | 按项目定 | grants 偏「成熟协议工程师」；**新人更现实的是 fellowship 项目**。你应先申请 fellowship 建立信任，再转 grants |
| **OKX 后量子承诺** | 2026-12 发布 | ⭐⭐⭐ | 官方声明 | ≥ **1000 万美元** | 与币安同批公告，面向 Bitcoin Core / EF 等研究社区；入口待明确 |
| **Galaxy Bitcoin Quantum Readiness Initiative** | 进行中 | ⭐⭐⭐ | Galaxy 官网 | ≤ **500 万美元** | 专注 BTC 开发者 quantum readiness grant |
| **Bitcoin Security Consortium** | 2026 成立 | ⭐⭐⭐ | 经 Brink 协调 | 3 年 **1500 万美元** | 9 家机构出资，**各成员独立发放**（不设中央资金池），需逐个对接 |
| **Karma Funding Map** | 持续更新 | 工具 | [karmahq.org/funding-map](https://www.karmahq.org/funding-map) | — | 查所有 web3 grant 的**当前截止日期与金额**，每周刷一次 |

> 金额与条款以各平台官网最新公告为准；上表基于 2026-12-06 公开信息整理。

---

## 3. 注册前准备清单

### A. 现在就能做（不需要注册、不需要成年）

- [x] 开源仓库已上线：[github.com/HKPFOCTB/qrisk](https://github.com/HKPFOCTB/qrisk)（MIT，14 文件，含 README / 风险模型 / 免责声明）
- [x] 中英双语发布公告：`ANNOUNCEMENT.md`
- [x] 统计报告执行方案：`RESEARCH_PLAN.md`
- [ ] 把本文第 4 节的**项目档案文案**填入平台
- [ ] 跑一次真实统计（RESEARCH_PLAN Phase 0），产出 CSV + 图表——这是 grant 最认的「已完成成果」
- [ ] 每周用 Karma Funding Map 刷一次截止日期
- [ ] 关注 Brink fellowship 的开放窗口（新贡献者最现实的入口）

### B. 成年后才能做

- [ ] 准备**专用邮箱**（建议与 GitHub 账号分开，避免噪音）
- [ ] 本人创建钱包（MetaMask 等），**助记词离线手写备份，绝不发给任何人（包括我）**
- [ ] 补齐 GitHub / X 个人主页：头像、简介、 pinned 仓库指向 qrisk
- [ ] 收款通道（银行账户 / PayPal / 钱包）与税务信息
- [ ] 如需 KYC：身份证件
- [ ] 以本人身份提交申请并签署协议

---

## 4. 项目档案文案（可直接复制填入）

### 4.1 名称与标签

```
项目名称：qrisk
一句话（tagline）：
EN: On-chain quantum exposure scanner for Bitcoin and Ethereum — research-grade public goods.
ZH: 面向 BTC / ETH 的链上量子暴露面扫描器——研究级公共品。

标签：bitcoin, ethereum, post-quantum, cryptography, security,
      open-source, public-goods, research, tooling
许可证：MIT
仓库：https://github.com/HKPFOCTB/qrisk
```

### 4.2 短描述（约 100 词，用于列表页）

```
EN:
qrisk identifies addresses whose ECDSA public keys are already exposed on-chain
and still hold funds — the exact precondition for future Shor-algorithm attacks.
It supports BTC (P2PK / P2PKH / P2WPKH / P2TR) and ETH EOAs, emits reproducible
evidence and a four-level risk rating, and hard-codes a research-only disclaimer.
Fully open source (MIT).

ZH:
qrisk 识别「公钥已在链上暴露且仍持有资产」的 BTC / ETH 地址——这正是未来 Shor
算法攻击成立的前提条件。工具支持 BTC（P2PK / P2PKH / P2WPKH / P2TR）与 ETH EOA，
输出可复核证据与四级风险评级，并强制附带研究用途免责声明。MIT 开源。
```

### 4.3 长描述（用于项目详情页）

```
问题
大规模容错量子计算机一旦可用，Shor 算法可从公开的 secp256k1 公钥推导 ECDSA
私钥。风险成立的前提是「公钥已经对外公开」。但链上到底有多少资产处在这个状态？
这个问题目前缺少可复现的开放数据。

方法
qrisk 通过公开只读接口（BTC: Esplora；ETH: Blockchair + 公共 RPC）获取交易，
从 input witness / scriptSig 提取公钥并用 hash160 校验，或从签名 (r,s,v) 恢复
EOA 公钥。判定时同时校验「公钥暴露证据」与「当前余额」，避免把已转移资产的历史
地址误标为高风险。数据源截断时自动降级为「未知」，不给出虚假确定性。

成果
- 已上线的 MIT 开源 CLI，13/13 风险分支单元测试通过
- 真实链上端到端验证：创世 P2PKH（低风险）、P2TR（高风险）、活跃 EOA（高风险）
- 四级风险模型 + 强制免责声明 + 完整风险模型文档
- 统计报告执行方案（RESEARCH_PLAN.md），产出「链上量子暴露面」开放数据集

边界
研究评估工具，不是攻击工具、不是安全审计报告、不预测 Q-Day 时间。
不存储私钥、不构造或发送交易。公钥暴露 ≠ 私钥被盗。

公共品价值
所有代码、方法论、数据集与报告均开放。数据与结论可被任何钱包、交易所、
研究者复用以评估自身量子暴露面——这正是 EF ESP 与后量子资助计划所支持的
「通用工具 + 研究 + 公共品」方向。
```

### 4.4 影响陈述（一格填不下时用）

```
EN:
qrisk turns a scattered concern into measurable public data. It quantifies how
much on-chain value sits behind public keys already exposed — the precondition
for future quantum attacks — and publishes a reproducible methodology, a
four-level risk model, and an open dataset. Wallet teams, exchanges, and
researchers can use it to assess exposure without building their own scanner.

ZH:
qrisk 把一个分散的担忧变成可度量的公共数据：量化「多少链上资产处于公钥已暴露
状态」，并公开可复现的方法论、四级风险模型与开放数据集。钱包、交易所、研究者
无需自造轮子即可评估自身暴露面。
```

### 4.5 提案骨架（一页纸）

| 段落 | 要点 |
| --- | --- |
| **问题** | 链上量子暴露缺少可复现的开放数据与评估工具 |
| **方案** | qrisk v0.2：批量扫描 + SQLite/DuckDB 缓存 + 开放数据集 + 网页版演示 |
| **已完成** | MIT 仓库、13/13 测试、真实链上验证、双语公告、RESEARCH_PLAN |
| **交付物** | CLI 增强、开放 CSV 数据集、中英双语统计报告、图表、文档 |
| **影响** | 面向钱包/交易所/研究者的公共品，可复用方法论 |
| **团队** | 个人开发者（Vance Fang），开源记录见 GitHub |
| **预算** | 按平台模板填写：开发工时 + 数据源成本 + 报告撰写 |
| **时间表** | 4 周（对齐 RESEARCH_PLAN 的 6 个 Phase） |

---

## 5. 下一步（现在就能开始）

1. **本周**：跑 `RESEARCH_PLAN.md` 的 Phase 0，产出第一批真实统计数据（这是所有平台都认的硬通货）
2. **本周**：把第 4 节文案存成平台草稿，成年后直接粘贴
3. **持续**：每周刷 Karma Funding Map 的截止日期；盯 Brink fellowship 窗口
4. **成年当日**：准备邮箱 / 钱包 / 收款账户 / 身份信息，以本人身份提交

---

*注：所有金额、截止日期、资格条款以各平台官网最新公告为准。本准备包基于 2026-12-06 公开信息整理，不构成法律或财务建议。涉及资金、协议签署的动作须由本人确认后执行。*
