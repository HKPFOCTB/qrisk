# Bitcoin On-Chain Quantum Exposure — Sample Report

> Generated: 2026-12-06T01:03:09+00:00 | Tool: qrisk v0.1.0 | Tip height: 978951

## Summary (bottom line up front)

We built a sampling frame from output addresses in the most recent **15 blocks** (978946–978951, 375 transactions) and drew **150 addresses** stratified by script type, then applied qrisk's protocol-level public-key exposure rules. Key findings:

- **Address exposure rate 60.7%**: share of sampled addresses whose public key is on-chain.
- **Value-weighted exposure 28.4%**: exposure weighted by current balance.
- **Reuse amplification 54 addresses (36.0%)**: previously spent (key exposed) yet still holding funds — the group that matters most.

> ⚠️ Public-key exposure ≠ private key theft. This report does not predict attack timelines; ratings describe exposure surface, not probability of attack.

## Methodology

1. **Frame**: extract `scriptpubkey_address` from all outputs in recent blocks, deduplicate.
2. **Stratified sampling**: by script type; within each stratum 60% by descending value, 40% random, fixed seed `42`.
3. **Classification**: read Esplora full stats (`spent_txo_count`, etc.) and reuse `qrisk.risk.assess_btc`.
4. **Evidence level**: based on protocol facts — P2PKH/P2WPKH spending necessarily reveals the key in scriptSig/witness; P2PK/P2TR embed the key in the output script. No per-tx hash160 check (use `qrisk scan` for that).

## Key Data

### Risk distribution

| Level | Count | Share |
| --- | --- | --- |
| High | 43 | 28.7% |
| Medium | 63 | 42.0% |
| Low | 44 | 29.3% |

### Exposure categories

| Category | Meaning | Count |
| --- | --- | --- |
| A | exposed + funded | 54 |
| B | exposed + empty | 37 |
| C | hash-only + funded | 59 |
| D | hash-only + empty | 0 |

![Script type distribution](figures/01_script_type_dist.png)

![Exposure by type](figures/03_exposure_by_type.png)

![Exposure by value](figures/04_exposure_by_value.png)

## Relevance to Migration Work

- **P2PK / P2TR** expose the public key on receipt, matching the legacy exposure concern behind BIP-360 / BSC.
- **Unspent P2PKH / P2WPKH** carry only a hash and are the lowest migration priority — until reused.
- The **reuse amplification factor** quantifies how historical exposure contaminates current UTXOs, usable as wallet-side evidence against address reuse.

## Limitations

1. 抽样框仅覆盖近期区块的收款地址，不代表全 UTXO 集
2. P2PK 输出无标准地址，Esplora 区块统计计入类型分布但不进入地址抽样
3. 公钥暴露判定来自协议层全量统计（spent_txo_count / 脚本类型），非逐笔交易抽样
4. 未做 hash160 逐笔校验；如需证据级复核请对单地址运行 qrisk 扫描
5. 公共 API 可能返回滞后数据，结果以全节点索引为准
6. 公钥暴露 ≠ 私钥被盗，不预测量子攻击时间

## Disclaimer

This report is an academic/security research artifact, not a security audit or asset advice. It does not predict quantum computing timelines or imply any address will be attacked. No use for attacking, theft, or other illegal purposes is permitted.
