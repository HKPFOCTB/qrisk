# qrisk — 链上量子风险扫描工具 (v0.2.0)

> 定位：输入 BTC / ETH 地址，输出该地址**公钥暴露面**的风险评级与可复核证据。
> 本工具仅为研究评估工具，不是攻击工具、不是安全审计报告，不预测量子攻击发生时间。

## 它解决什么问题

大规模容错量子计算机一旦可用，Shor 算法可以从公开的 secp256k1 公钥推导出 ECDSA 私钥。风险成立的前提：**公钥已经对外公开**。

- **BTC**
  - P2PK：输出直接写入公钥；
  - P2PKH / P2WPKH：在花费 UTXO 时，scriptSig / witness 带出公钥；
  - P2TR：输出为 tweaked x-only 公钥，和普通公钥模型不同，不直接等同于可被 Shor 直接攻击的原始公钥。
- **ETH（EOA）**
  - 地址是 `keccak256(pubkey)[12:]`（注：以太坊用的是 Keccak，非标准 SHA-3），单纯地址哈希本身不泄露公钥；
  - 链上交易签名、链下消息签名，都可以通过 ecrecover 恢复完整公钥。

工具回答：该地址当前是否还有资产？公钥是否已经被公开？在哪一笔证据中泄露？

## 运行截图

![BTC P2TR 地址扫描](figures/terminal_btc.png)

![ETH EOA 地址扫描](figures/terminal_eth.png)

本地 Web Demo（`qrisk web`，仅 127.0.0.1）：

![本地 Web Demo](figures/web_demo.png)

## 快速开始

```bash
pip install -r requirements.txt

# 自动识别链类型
python3 -m qrisk 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
python3 -m qrisk 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045

# 导出 Markdown 报告
python3 -m qrisk bc1pge0tgdp5c... --md report.md

# JSON 输出，适合批量脚本处理
python3 -m qrisk <address> --json

# 本地 Web 演示（仅 127.0.0.1；需先 pip install -r requirements-web.txt）
python3 -m qrisk web

# ETH：已知该地址曾签名链下消息（EIP-191/712），按中风险线索评估
python3 -m qrisk <eth-address> --offchain-sig-hint
```

可选参数：

| 参数 | 说明 |
| --- | --- |
| `--chain btc\|eth` | 指定链类型（默认自动识别） |
| `--rpc URL` / `--esplora URL` | 自定义数据源端点 |
| `--timeout 秒` | 单次请求超时（默认 25） |
| `--max-tx N` | 最多扫描交易数（默认 300） |
| `--offchain-sig-hint` | ETH：声明曾签名链下消息，按中风险线索评估 |
| `--no-cache` | 禁用缓存 |
| `--cache-ttl N` | 缓存 TTL 秒数（默认 300） |
| `--cache-size N` | 缓存最大条目数（默认 512） |
| `--cache-stats` | 输出缓存命中统计到 stderr |
| `--persist-cache` | 启用**磁盘持久缓存**（跨进程复用结果） |
| `--cache-db PATH` | 缓存数据库路径（默认 `~/.cache/qrisk/` 下） |
| `--cache-backend sqlite\|duckdb` | 持久缓存后端（默认 `sqlite`） |
| `--verbose` / `--quiet` | 调试日志 / 静默模式（互斥；日志走 stderr，不污染报告） |

**地址校验**：入口即校验合法性——ETH 校验 `0x` + 40 位十六进制；BTC 校验 Base58Check checksum 与 Bech32 校验和；无法识别的类型直接拒绝（退出码 2）。

**缓存**：默认使用进程内 LRU + TTL 缓存（300 秒 / 512 条，可用 `--cache-ttl` / `--cache-size` 调整）缓存链上响应。`--persist-cache` 切换为磁盘持久缓存，把相同语义的缓存落到 SQLite 文件，跨进程、跨多次运行复用结果；批量扫描与单地址扫描共享同一数据库。默认路径 `~/.cache/qrisk/qrisk-cache.sqlite3`，可用 `--cache-db` 指定。

**DuckDB 是可选依赖**：`--cache-backend duckdb` 需要先 `pip install duckdb`；**未安装时不会报错退出，而是在 stderr 警告并自动降级到 SQLite**，扫描继续（统计里 `downgraded: true`）。默认 `.duckdb` 路径也会同步切到 `.sqlite3`，避免混淆。

**统计口径**：`--cache-stats` 打印统一字段——`backend`（`memory` 或 `persistent:sqlite/duckdb`）、`entries`、`hits`、`misses`（未命中总数，含过期）、`expired`（其中过期失效数）、`evictions`（LRU 淘汰数）、`hit_rate`。持久缓存另含 `db_path` 与 `downgraded`。`--no-cache` 禁用全部缓存。缓存只存公开链上响应（JSON），不存任何私钥或本地状态。

**清理缓存**：`qrisk cache clear` 删除当前后端默认缓存文件；`qrisk cache clear --cache-db PATH` 删除指定文件；`qrisk cache clear --all` 删除 sqlite 与 duckdb 两个默认文件。该子命令只删本地缓存、不触发扫描。

**依赖复现**：`requirements.txt` 用范围约束（适合快速安装）；需精确复现环境时用 `requirements-lock.txt`（27 个固定版本，含传递依赖），见文件内说明。

## 配置（v0.3）

`qrisk/config.py` 把原先硬编码的超时、限流、数据源列表、缓存参数外移。加载优先级：**内置默认值 → `./qrisk.toml` → 环境变量 `QRISK_*`**。不指定任何配置时，行为与 v0.2 完全一致。

```bash
qrisk config show                          # 打印生效配置 + 来源标注（default / file / env）
qrisk config show --json
qrisk config show --config qrisk.toml.example
python3 -m qrisk <address> --config ./qrisk.toml
```

完整示例见 [`qrisk.toml.example`](qrisk.toml.example)（**不会自动加载**，需复制为 `./qrisk.toml` 或用 `--config` / `QRISK_CONFIG` 指定）：

```toml
[sources]
esplora = ["https://blockstream.info/api", "https://mempool.space/api"]
evm_rpc = ["https://ethereum-rpc.publicnode.com"]
blockchair = "https://api.blockchair.com/ethereum/transactions"
self_hosted_esplora = []        # 自建节点（显式开关，优先级最高）

[network]
timeout = 25                   # 单次请求超时秒
retries = 0                    # 单请求重试次数

[batch]
workers = 2
delay = 0.5

[web]
rate_limit_enabled = true       # Web 限流单独开关，默认开启
min_interval = 1.0

[cache]
ttl = 300
size = 512

[features]
multi_source = false            # 多源 / 交叉校验显式开关
```

环境变量对照（覆盖文件与默认值）：`QRISK_ESPLORA`、`QRISK_EVM_RPC`、`QRISK_BLOCKCHAIR`、`QRISK_SELF_HOSTED_ESPLORA`、`QRISK_SELF_HOSTED_EVM_RPC`、`QRISK_BITCOIN_RPC`、`QRISK_TIMEOUT`、`QRISK_RETRIES`、`QRISK_BATCH_WORKERS`、`QRISK_BATCH_DELAY`、`QRISK_WEB_RATE_LIMIT`、`QRISK_WEB_MIN_INTERVAL`、`QRISK_CACHE_TTL`、`QRISK_CACHE_SIZE`、`QRISK_MULTI_SOURCE`；列表项用逗号分隔，布尔值用 `1/0/true/false`。非法配置给出明确报错（退出码 2），不会静默忽略拼写错误。

> **风险提示**：新增外部端点等于把扫描请求发往第三方节点，请自行核对服务条款与数据可信度；`features.multi_source` 默认关闭，开启后才做健康探测、故障切换与多源交叉比对。配置文件**不启用任何磁盘持久化**——缓存落盘仍需 `--persist-cache`，批量状态文件需 `--state` / `--resume`。公共节点可能滞后或不一致，结果以自建全节点索引为准。

## 风险等级

| 等级 | 判定规则 |
| --- | --- |
| 🔴 高风险 | 公钥已被公开 **且** 当前地址持有资产。在 Q-Day 下，该地址是 Shor 算法的候选目标。 |
| 🟡 中风险 | 存在间接暴露路径（历史暴露公钥但余额为 0、P2SH 嵌套、链下消息签名泄露等），不确定度较高。 |
| 🟢 低风险 | 只有哈希承诺上链，没有证据证明公钥公开（例如从未花费的 P2PKH/P2WPKH），不在 Shor 直接攻击面；哈希本身受 Grover 加速影响，但当前不可行。 |
| ⚪ 未知 | 数据源返回受限、交易数量截断、证据不足，无法可靠判定。 |

**重要**：评级描述的是**暴露面**，不是被攻击概率。历史暴露过公钥但当前无资产，不标记为高风险。公钥暴露 ≠ 私钥被盗，只是把地址列入未来量子攻击的候选池。

## 置信度与证据权重（v0.2）

风险等级回答「是什么」，**置信度**回答「这条判定有多可信」。每份结果还附带 `qrisk/confidence.py` 生成的评估，出现在终端、`--json` 的 `confidence` 字段、Markdown 报告，以及批量 CSV 的 `confidence` / `confidence_note` 列。

- **置信等级**：`high`（高置信）/ `medium`（中置信）/ `low`（低置信）/ `unknown`（无法判定）。
- **证据权重**按来源标注：`onchain_verified`（链上直接证据，经 hash160/keccak 校验，high）、`onchain_unverified`（未通过校验，low）、`statistical`（协议层全量统计推断，如 spent_txo_count，medium）、`indirect`（P2SH / 合约 / 链下签名，medium）。
- **不确定性来源**单独列出：交易截断、第三方索引（Blockchair）、公共 RPC 滞后、链下签名盲区等。

> **红线**：置信度**不改变风险等级**，也不代表「资产安全」——`high` 只说明判定证据强，不说明不会被攻击；`unknown` 既不代表安全也不代表已暴露。该模块只做解释性标注，不触碰 `risk.py`。

## 后量子迁移建议（v0.2）

每份扫描结果都会附带一条或多条**迁移建议**（`qrisk/migration.py`），按「风险等级 × 链 × 地址类型」绑定，并出现在文本报告、`--json` 的 `migration_tips` 字段、Markdown 报告，以及批量 CSV 的 `migration_tips` 列中。

建议分四级优先级：`now`（优先关注）、`plan`（纳入规划）、`watch`（持续观察）、`info`（背景说明）。内容涵盖：密码学敏捷性、BTC 共识层抗量子地址方案与地址复用、P2TR tweaked 公钥的特殊性、ETH 账户抽象与可升级验证器、链下签名暴露面等。

> **红线**：建议只是**研究方向与讨论清单**——不预测 Q-Day、不承诺绝对量子安全、不给出转账或资产处置步骤。PQC 算法本身也有密码假设风险。具体决策须自行研究并承担风险。该模块不改动任何风险判定逻辑。

## 风险模型与工作原理

### BTC 路径

1. 通过 Esplora API 获取地址余额、UTXO、交易统计（`spent_txo_count` 等全量字段）。
2. 遍历最近交易：
   - **Input**：花费该地址 UTXO 时，从 witness / scriptSig 提取公钥并校验 hash160；
   - **Output**：识别 P2PK、P2TR 特殊公钥输出。
3. 判定时同时校验【公钥暴露证据】+【当前余额】，避免误判空地址。
4. **P2TR 严谨性**：输出是 tweak 后的 x-only 公钥 Q = P + H(P||m)G，它≠原始 master 公钥，也不是可直接喂给 Shor 的「原始公钥」；但在 key-path 花费语义下，解出 Q 的离散对数即可推导 spending key，故仍计入高风险，报告保留此差异说明。

### ETH 路径

1. 获取该 EOA 发出的链上交易（Blockchair）；
2. 通过 RPC 获取原始交易 `v/r/s`，重建签名摘要，恢复公钥并校验地址；
3. 补充标记：链下消息签名（ecrecover）同样会泄露公钥，属于中风险线索，用 `--offchain-sig-hint` 声明；
4. 合约账户（CA）不适用这套 ECDSA 评估模型，单独标注；EIP-7702 本质仍是 EOA，按 EOA 模型评估。

### 为什么未花费的 P2PKH 是低风险

地址保存的是公钥哈希。Grover 提供平方根加速，对这类哈希的破解成本仍然极高；没有公开公钥，就不满足 Shor 算法攻击前提。

### 证据完整性降级

当数据源截断交易列表（Esplora 每地址约 25 笔 / Blockchair 触及 limit）时，标记 `evidence_incomplete=true`：靠「未发现证据」得出的低/中风险**自动降级为未知**；来自全量统计字段或已校验公钥证据的高风险不受影响。

## 数据来源与局限

| 链 | 数据源 | 局限 |
| --- | --- | --- |
| BTC | Blockstream Esplora 公开 API | 免费接口有交易返回上限，批量扫描可能截断证据 |
| ETH | 余额 / code / 签名恢复走标准 JSON-RPC；交易枚举用 Blockchair 索引 | 免费 RPC 有速率限制、缓存节点可能滞后；标准 RPC 本身**无法按地址枚举历史交易**，故交易列表必须借助索引服务 |

> **关于「ETH 使用标准 RPC」的边界**：以太坊 JSON-RPC 没有「列出某地址发出过的所有交易」这一方法（`eth_getTransactionByHash` 只能按哈希逐笔取）。因此本工具用 Blockchair 拿到交易哈希列表，**公钥恢复与余额校验完全走标准 RPC**。这一点是协议层面的硬约束，不是实现选择；换用其他索引（Dune / 自建全节点）不改变该架构。

全部数据源为公开只读接口；工具不存储私钥、不构造交易、不发送交易。结果以全节点索引为准。

## 批量扫描（v0.2）

`scripts/batch_scan.py` 复用单地址的判定逻辑，支持 CSV 批量扫描：

```bash
# 输入 CSV 需含 address / addr / 地址 列，或直接用第一列
python3 scripts/batch_scan.py addresses.csv -o results.csv \
  --workers 2 --delay 0.5 --max-tx 100
```

| 参数 | 说明 |
| --- | --- |
| `--workers N` | 并发线程数（默认 2，建议 ≤ 3） |
| `--delay 秒` | 请求最小间隔（默认 0.5），防止触发 429 |
| `--max-tx N` | 每地址最多扫描交易数（默认 100） |
| `--cache-ttl` / `--cache-size` | 共享缓存参数（跨地址复用） |
| `--persist-cache` / `--cache-db` / `--cache-backend` | 磁盘持久缓存（跨批次复用，参数同单地址扫描） |

持久缓存示例——两批扫描命中同一数据库，重复地址不再请求链上：

```bash
python3 scripts/batch_scan.py batch1.csv -o out1.csv --persist-cache
python3 scripts/batch_scan.py batch2.csv -o out2.csv --persist-cache
```

输出列：`address, chain, address_type, risk, risk_label, has_balance, balance_desc, tx_scanned, evidence_incomplete, exposure_count, exposure_txids, notes, confidence, confidence_note, migration_tips, error`。进度与警告走 stderr；单行失败记为 `error` 不中断整批；判定逻辑完全复用 `scan_btc/scan_eth`，无重复实现。

## 本地 Web Demo（v0.2）

`qrisk web` 启动一个**只监听 127.0.0.1** 的单页演示。扫描请求复用同一套 CLI 链路
（校验 → 扫描器 → 风险判定 → 置信度 → 迁移建议），返回的 JSON 与
`qrisk <address> --json` 完全一致（两者共用 `report.result_payload()`）。

```bash
pip install -r requirements-web.txt   # 可选依赖，仅 Web Demo 需要
qrisk web                      # 默认 http://127.0.0.1:8000
qrisk web --port 8765 --min-interval 1.5
```

| 参数 | 说明 |
| --- | --- |
| `--port N` | 本地端口（默认 8000） |
| `--min-interval 秒` | 两次扫描的最小间隔（默认 1.0，仅防误刷） |
| `--timeout 秒` | 单次上游请求超时（默认 25） |
| `--max-tx N` | 最多扫描交易数（默认 300） |

接口只有一个：`POST /scan`，请求体 `{"address": "...", "chain": "auto"}`。
错误统一为 `{"error": {"code", "message", "hint"}}`，可能的 code：
`invalid_address`（400）、`rate_limited`（429）、`scan_timeout`（504）、
`scan_failed`（502）、`internal_error`（500）。异常不会以堆栈形式返回前端。

**边界（写进代码与页面）**：

- 仅本地演示，**不提供公网部署方案**：host 固定 `127.0.0.1`，没有修改入口；
- **不持久化**：只用进程内 `MemoryCache`，不写磁盘、不落库，不保存输入地址与扫描结果；页面无 Cookie / localStorage；
- **刻意不复用 `--persist-cache`**：持久缓存会把地址相关信息写入磁盘，与页面上「不保存」的承诺冲突，因此 Web 端强制走内存缓存；
- 不做高并发：全局最小间隔 + 单飞互斥，仅防误刷；适合单次、少量地址；
- 关闭 `/docs` 与 `/openapi.json`，避免被当成可集成的公开 API。

> ⚠ 请勿通过反向代理、端口映射或内网穿透把该服务暴露到公网。公开部署需自行补齐鉴权、
> 限流、审计与资源隔离，本仓库不提供这些能力，也不建议这样做。

## 测试

完整测试用例、预期风险结果与边界清单见 [TESTS.md](TESTS.md)：

```bash
# 单元测试（47 项：缓存 11 + 迁移建议 9 + 置信度 13 + Web 14）
python3 -m unittest discover -s tests -v

# 13 条风险规则分支测试（纯逻辑，无需网络）
python3 - <<'PY'
from qrisk.risk import assess_btc, assess_eth
from qrisk.models import Exposure
from qrisk.models import RiskLevel as R
exp = [Exposure(txid="abc", mechanism="p2pkh_input", detail="x", verified=True)]
cases = [
 ("BTC 暴露+余额>0", assess_btc("p2pkh", True, exp, spent_count=1)[0], R.HIGH),
 ("BTC 暴露+余额=0", assess_btc("p2pkh", False, exp, spent_count=1)[0], R.MEDIUM),
 ("BTC 未暴露+截断", assess_btc("p2pkh", True, [], evidence_incomplete=True)[0], R.UNKNOWN),
 ("BTC P2TR+余额>0", assess_btc("p2tr", True, [])[0], R.HIGH),
 ("ETH 已恢复+余额>0", assess_eth(True, True, False)[0], R.HIGH),
 ("ETH 合约账户", assess_eth(True, False, True)[0], R.MEDIUM),
 ("ETH 干净+截断", assess_eth(True, False, False, evidence_incomplete=True)[0], R.UNKNOWN),
]
assert all(g == w for _, g, w in cases)
print(f"{len(cases)}/{len(cases)} passed")
PY
```

## 免责声明（红线）

1. 本工具仅用于学术与安全研究，不预测量子计算机上线时间，不代表地址会立刻被攻击；
2. 工具不托管私钥、不自动转移资产；
3. 输出结果不是正式安全审计报告，不可单独作为资产处置决策依据；
4. 后量子密码（PQC）本身也存在密码假设风险，不存在绝对"量子安全"；
5. 禁止用于攻击、盗窃、资产劫持等非法用途。

## 后续路线

**v0.2.0 已发布**，完整变更见 [CHANGELOG.md](CHANGELOG.md)：CSV 批量扫描、
SQLite / DuckDB 持久缓存、后量子迁移建议、置信度与证据权重备注、本地 Web Demo。

**v0.3 处于规划阶段（尚未开始实现）**，见 [ROADMAP.md](ROADMAP.md)：

- 多数据源与降级策略（Esplora 备选节点轮询 / 自动切换，Blockchair 降级）
- 汇总风险统计报表导出
- 更多链 / 脚本类型支持（需先单独建模，口径风险高）
- 更精细的速率控制与批量扫描并发调度

更长期候选（不在 v0.3 范围）：暴露路径时间线可视化。

## 开放数据报告

本项目附一份可复现的 BTC 量子暴露面抽样统计（对齐 `RESEARCH_PLAN.md`）：

```bash
python3 scripts/survey_btc.py --blocks 15 --sample-size 150 --seed 42
python3 scripts/aggregate.py
```

产出：`data/btc_sample.csv`、`data/btc_summary.json`、`figures/*.png`、`REPORT.md` / `REPORT_EN.md`。

本次实测（区块 978946–978951，150 地址样本）：**地址暴露率 60.7%**，价值加权暴露率 28.4%，复用放大 54 个地址（36.0%）。

## License

MIT
