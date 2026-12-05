# qrisk 发布公告 / Launch Announcement

> 中英双语，可直接发布到 Bitcoin / Ethereum 安全社区、X/Twitter、个人博客。
> 请根据实际情况替换文末的链接与署名。

---

# 中文版

## 标题（三选一）

1. 我写了一个链上量子风险扫描工具：你的地址公钥泄露了吗？
2. 后量子时代的安全评估工具：qrisk v0.1 开源发布
3. 用公开链上数据识别「公钥已暴露」的 BTC / ETH 地址

## 正文

大家好，我开源了一个小工具 **qrisk**（v0.1 MVP），想听听密码学和区块链安全社区的意见。

**它做什么**：输入一个 BTC 或 ETH 地址，输出该地址的**公钥暴露面**评级与可复核证据——即「公钥是否已经上链」「在哪笔交易泄露的」「当前是否仍有资产」。

**为什么做这个**：Shor 算法对 secp256k1 的威胁前提是**公钥已知**。链上很多地址其实已经把公钥暴露了：

- BTC 的 P2PKH / P2WPKH 在**花费时**会把公钥写进 scriptSig / witness；P2TR 输出更是从收款起就带着 tweaked x-only 公钥。
- ETH 的 EOA 地址虽然是单向哈希，但**每一笔对外交易的签名都能恢复出完整公钥**。

没有一个简单工具能回答「我的地址在不在未来量子攻击的候选池里」，所以我做了 qrisk。

**技术实现**：

- BTC：走 Esplora 公开 API，从交易输入提取公钥并用 hash160 校验；用 `spent_txo_count` 全量统计字段兜底，避免抽样遗漏。
- ETH：Blockchair 列交易 + 公共 RPC 取签名，重建 unsigned tx 后恢复公钥并校验地址。
- 数据源截断时自动降级为「未知」，不做无依据判定。

**风险等级**：

| 等级 | 含义 |
| --- | --- |
| 🔴 高风险 | 公钥已公开 **且** 当前持有资产 |
| 🟡 中风险 | 历史暴露但余额为 0、P2SH 嵌套、链下消息签名等 |
| 🟢 低风险 | 只有哈希上链，如从未花费的 P2PKH |
| ⚪ 未知 | 数据源截断，证据不足 |

**边界（很重要）**：

- 这是研究评估工具，不是攻击工具、不是安全审计报告
- 不存储私钥、不构造交易、不预测量子攻击时间
- 公钥暴露 ≠ 私钥马上被盗，只是把地址列入未来量子攻击的候选池
- P2TR 的 tweaked x-only 公钥与普通公钥模型不同，报告里有专门说明

**一些实测**：

- 中本聪创世地址 `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`：🟢 低风险——从未花费，只有 hash160 上链
- Vitalik 的 EOA：🔴 高风险——交易签名已恢复出公钥且仍有余额

**仓库**：https://github.com/HKPFOCTB/qrisk（MIT）

欢迎 issue、PR 和批评指正——尤其是密码学细节的挑错，我更希望被纠正而不是被夸。下一步计划做批量扫描 + 开放数据集，如果有人知道相关的 grant 机会也请告诉我。

#后量子 #区块链安全 #BTC #ETH #开源

---

# English Version

## Title (pick one)

1. I built an on-chain quantum risk scanner — is your public key already exposed?
2. Introducing qrisk v0.1: a post-quantum risk assessment tool for BTC/ETH
3. Finding BTC/ETH addresses with exposed public keys using public chain data

## Body

Hey everyone — I open-sourced a small tool called **qrisk** (v0.1 MVP) and would love feedback from the cryptography and blockchain security community.

**What it does**: give it a BTC or ETH address, and it outputs a **public-key exposure** rating with reproducible evidence — i.e. whether the public key is already on-chain, in which transaction it leaked, and whether the address still holds funds.

**Why I built it**: Shor's algorithm threatens secp256k1 only when the **public key is known**. Many on-chain addresses have already exposed theirs:

- BTC P2PKH / P2WPKH reveal the public key in `scriptSig` / `witness` **when spent**; P2TR outputs carry a tweaked x-only key from the moment of receipt.
- ETH EOAs are one-way hashes of the public key, but **every outgoing transaction signature can recover the full public key**.

There was no simple tool to answer "is my address in the future quantum attack candidate pool?", so I built qrisk.

**Implementation**:

- BTC: Esplora public API, extract pubkeys from transaction inputs and verify with hash160; use the `spent_txo_count` full-stat field as a fallback to avoid sampling gaps.
- ETH: Blockchair for transaction lists + public RPC for signatures; reconstruct the unsigned tx and recover/verify the pubkey.
- When the data source truncates results, the tool **downgrades to "unknown"** rather than making unsupported claims.

**Risk levels**:

| Level | Meaning |
| --- | --- |
| 🔴 High | Public key exposed **AND** address currently holds funds |
| 🟡 Medium | Historically exposed but zero balance, P2SH nesting, off-chain message signatures, etc. |
| 🟢 Low | Only a hash commitment on-chain, e.g. never-spent P2PKH |
| ⚪ Unknown | Data source truncated, insufficient evidence |

**Scope (important)**:

- Research assessment tool only — not an attack tool, not a security audit
- No private keys stored, no transactions constructed, no prediction of quantum attack timelines
- Public key exposure ≠ private key stolen — it only puts the address in the future candidate pool
- P2TR tweaked x-only keys differ from plain public keys; the report explains this distinction

**Quick tests**:

- Satoshi's genesis address `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa`: 🟢 Low — never spent, only hash160 on-chain
- Vitalik's EOA: 🔴 High — pubkey recovered from signatures, still holds funds

**Repo**: https://github.com/HKPFOCTB/qrisk (MIT)

Issues, PRs, and criticism welcome — especially corrections on cryptography details; I'd rather be corrected than praised. Next up: batch scanning + an open dataset. If you know relevant grant opportunities, please let me know.

#PostQuantum #BlockchainSecurity #Bitcoin #Ethereum #OpenSource
