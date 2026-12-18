# qrisk — 链上量子风险扫描工具 (v0.4.0)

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

## 多数据源与交叉校验（v0.3，显式开关）

`qrisk/sources.py` 把 Esplora、EVM RPC、Blockchair、自建 Bitcoin Core RPC 统一包装为 `DataSource`，并提供 `EndpointPool`。**默认关闭**（`[features].multi_source = true` 或 `QRISK_MULTI_SOURCE=1` 开启）；关闭时完全沿用 v0.2 单源路径。

开启后：

- 扫描前健康探测，连续失败 2 次熔断 30 秒；按打分选端点：**可靠自建节点(3) > 官方索引(2) > 公共第三方(1)**；失败自动切备选；
- 关键事实（当前余额、BTC spent / 公钥是否曾暴露、ETH 是否合约）在备选源上交叉比对；不一致时写入 `confidence.summary` 与 CSV 的 `confidence_note`、不确定性来源，**绝不覆盖风险等级**；
- 全部候选不可用 → 抛 `DataSourceUnavailableError`：CLI 报「数据源不可用」退出码 2，Web 返回统一错误 JSON，批量记为 `error` 行，**不输出虚假风险结论**。

> **风险提示**：开启等于向更多第三方节点发请求，请自行核对服务条款；公共节点可能因重组/滞后给出**互相矛盾**的数据，多源只提升**可用性**，不提高判定准确性；结果仍以自建全节点索引为准。自建 Bitcoin RPC 目前只参与探测与打分，关键事实比对走 Esplora 兼容端点。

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

输出列：`address, chain, address_type, risk, risk_label, has_balance, balance_desc, tx_scanned, evidence_incomplete, exposure_count, exposure_txids, notes, confidence, confidence_note, migration_tips, error, ruleset_version`（末列于 v0.3 追加，原有 16 列不变，旧脚本兼容）。进度与警告走 stderr；单行失败记为 `error` 不中断整批；判定逻辑完全复用 `scan_btc/scan_eth`，无重复实现。

### v0.3 批量增强

`qrisk batch` 子命令与 `scripts/batch_scan.py` 同源（同一个 `main`），参数与 CSV 结构一致：

```bash
qrisk batch addresses.csv -o results.csv --state results.state.json
qrisk batch addresses.csv -o results.csv --state results.state.json --resume \
  --summary summary.json --summary-md summary.md --failed-csv failed.csv
```

| 参数 | 说明 |
| --- | --- |
| `--state PATH` | 断点续扫状态文件（显式开关；不指定则不写任何状态文件） |
| `--resume` | 跳过状态文件里已完成的地址；输出 CSV 追加且不重复表头 |
| `--summary PATH` / `--summary-md PATH` | 汇总统计报表（JSON / Markdown） |
| `--failed-csv PATH` | 单独输出失败地址 `address,error` |
| `--log-file PATH` | 结构化日志（同 CLI / Web） |
| `--workers` / `--delay` | 显式覆盖配置里的 `batch.workers` / `batch.delay` |

汇总报表统计高/中/低/未知数量、置信度分布、按链分组、错误与证据不完整数；分母为成功扫描数，UNKNOWN 与错误单列，**仅代表本批次样本，不代表全网暴露率**。并发上限 + 全局最小间隔防止触发上游风控；状态文件用原子替换写，中断后可接着跑。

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
# 单元测试（148 项：v0.2 的 47 + v0.3 的 62 + v0.4 的 39；分解见 TESTS.md）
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

## SDK 与审计级证据包（v0.4）

安装后可直接作为库调用，核心层零网络、零配置：

```bash
pip install -e .        # 核心 5 依赖；Web 可选：pip install -e ".[web]"
qrisk contract          # 校验 SDK 契约快照与三个独立版本
```

```python
from qrisk import api
info = api.validate_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
payload = api.result_payload(api.scan_address(info.address))
print(api.versions())   # software_version / sdk_api_version / ruleset_version
```

接口契约见 [SDK_SPEC.md](SDK_SPEC.md)。`qrisk.api` 是稳定门面，`qrisk.core` 是可离线复用的纯函数层（判定 / 置信度 / 迁移建议 / 载荷）；异常统一继承 `QRiskError`，同时保留 `ValueError` / `RuntimeError` 兼容。三个版本互相独立：`__version__`（软件）、`SDK_API_VERSION`（接口契约）、`RULESET_VERSION`（判定规则）。

**审计包**（默认关闭，显式开关）：

```bash
qrisk 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa --audit-pack /path/to/pack.zip
```

ZIP 含 `manifest.json`、`result.json`、`evidence/`、`sources.json`、`HASHES.sha256`、`README.txt`；`result_hash` 由规范化 JSON（去掉 `scanned_at`）计算，可用 `qrisk.auditpack.verify_audit_pack(path)` 校验哈希自洽。**「可复现」= 结论可复算 + 证据可核对，不承诺重跑必然得到同一结果**（公共节点滞后 / 重组、余额变动、数据源切换都会造成差异）。包内附同源免责，不含私钥 / 签名 / 交易构造，不自动上传；生成的归档需自行管理留存与权限。保存提示走 stderr，`--json --audit-pack` 的 stdout 仍是纯 JSON。

## 规则版本与审计追溯（v0.3）

`qrisk/ruleset.py` 定义 `RULESET_VERSION`（当前 `0.3.1`），与软件版本相互独立，绑定 `risk.py` / `confidence.py` / `migration.py` 三类判定规则。终端、Markdown、JSON、批量 CSV 四份输出都带 `ruleset_version`；变更清单见 [`ruleset-changes.md`](ruleset-changes.md)（含 BIP/EIP 依据与改动原因）。校验用 `assert_ruleset_match(payload)`，不匹配抛 `RulesetMismatchError`。

> 修改风险判定、置信映射或迁移建议时，必须同步提升规则版本、追加变更记录、更新单测断言——这样每份报告都能追溯到「用哪套规则算出来的」。

## 结构化日志（v0.3）

`qrisk/slog.py` 输出 JSON Lines，字段含 `ts/level/event/address/source/...`，级别 `debug/info/warning/error`，默认 `info`。**默认不写终端、不落盘**，正常扫描零额外打印；`--verbose` 开启 debug 并输出到 stderr，`--log-file PATH` 显式写入文件（CLI / `qrisk web` / `qrisk batch` 均支持）。

覆盖事件：`upstream_request_failed` / `upstream_rpc_failed` / `upstream_index_failed` / `scan_degraded_unknown` / `source_probe` / `source_degraded` / `address_validation_failed` / `cache_hit|miss|expired|set` / `batch_row_failed` / `web_scan_failed` / `web_unhandled` 等。

> **风险提示**：`--log-file` 会把地址与端点信息写入本地文件，属于显式持久化开关，请自行管理文件权限与留存；日志不含私钥，工具不构造交易。Web 内部异常只写日志，前端始终返回统一错误 JSON。

## 免责声明（红线）

1. 本工具仅用于学术与安全研究，不预测量子计算机上线时间，不代表地址会立刻被攻击；
2. 工具不托管私钥、不自动转移资产；
3. 输出结果不是正式安全审计报告，不可单独作为资产处置决策依据；
4. 后量子密码（PQC）本身也存在密码假设风险，不存在绝对"量子安全"；
5. 禁止用于攻击、盗窃、资产劫持等非法用途。

## 后续路线

**v0.2.0 已发布**，完整变更见 [CHANGELOG.md](CHANGELOG.md)：CSV 批量扫描、
SQLite / DuckDB 持久缓存、后量子迁移建议、置信度与证据权重备注、本地 Web Demo。

**v0.3.0 已发布**（见 [CHANGELOG.md](CHANGELOG.md)）：配置模块、数据源重构与多源交叉校验、批量续扫与汇总报表、规则版本与审计追溯、结构化日志、PQC 地址格式识别。实现范围与取舍见 [ROADMAP.md](ROADMAP.md)（已转为已交付记录）。

**v0.4.0 已发布**（见 [CHANGELOG.md](CHANGELOG.md)）：SDK 稳定化、契约快照、审计级证据包、wheel 静态页打包。实现规范见 [SDK_SPEC.md](SDK_SPEC.md)（S1–S5 已全部交付）。

**v0.5 及以后（规划稿，未实现）**：Web 私有部署增强、风险维度扩展、生态底座方向，见 [ROADMAP_NEXT.md](ROADMAP_NEXT.md)；该文为**规划文档**，不代表已交付功能。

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
