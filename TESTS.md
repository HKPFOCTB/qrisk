# qrisk 测试用例与预期结果（v0.1 基线）

本文档定义可复现的测试用例。**风险等级描述的是「公钥暴露面」，不是被攻击概率**；
断言的是规则输出，不代表真实世界会被攻击。

运行前：`pip install -r requirements.txt`，在仓库根目录执行。

---

## 1. 风险规则单元测试（13 条，纯逻辑、无需网络）

直接验证 `risk.py` 的所有判定分支，最快、最稳定：

```bash
python3 - <<'PY'
from qrisk.risk import assess_btc, assess_eth
from qrisk.models import Exposure
from qrisk.models import RiskLevel as R
exp = [Exposure(txid="abc", mechanism="p2pkh_input", detail="x", verified=True)]
cases = [
 ("BTC 暴露+余额>0", assess_btc("p2pkh", True, exp, spent_count=1)[0], R.HIGH),
 ("BTC 暴露+余额=0", assess_btc("p2pkh", False, exp, spent_count=1)[0], R.MEDIUM),
 ("BTC 未暴露+余额>0+截断", assess_btc("p2pkh", True, [], evidence_incomplete=True)[0], R.UNKNOWN),
 ("BTC 未暴露+余额>0+完整", assess_btc("p2pkh", True, [], evidence_incomplete=False)[0], R.LOW),
 ("BTC P2TR+余额>0", assess_btc("p2tr", True, [])[0], R.HIGH),
 ("BTC P2TR+余额=0", assess_btc("p2tr", False, [])[0], R.LOW),
 ("BTC P2SH+余额>0", assess_btc("p2sh", True, [])[0], R.MEDIUM),
 ("ETH 已恢复+余额>0", assess_eth(True, True, False)[0], R.HIGH),
 ("ETH 已恢复+余额=0", assess_eth(False, True, False)[0], R.MEDIUM),
 ("ETH 链下签名线索", assess_eth(True, False, False, offchain_sig_hint=True)[0], R.MEDIUM),
 ("ETH 合约账户", assess_eth(True, False, True)[0], R.MEDIUM),
 ("ETH 干净+完整", assess_eth(True, False, False, evidence_incomplete=False)[0], R.LOW),
 ("ETH 干净+截断", assess_eth(True, False, False, evidence_incomplete=True)[0], R.UNKNOWN),
]
ok = sum(1 for _, g, w in cases if g == w)
for n, g, w in cases: print(f"  [{'PASS' if g==w else 'FAIL'}] {n}: {g.value}")
print(f"\n{ok}/{len(cases)} passed")
assert ok == len(cases)
PY
```

**预期**：13/13 passed。

---

## 2. 地址合法性校验测试

```bash
python3 - <<'PY'
from qrisk.utils import validate_eth_address, address_script
from qrisk.cli import detect_chain

def full_check(addr):
    """与 CLI 入口等价：先识别链类型，再做该链的完整性校验。"""
    chain = detect_chain(addr)  # 前缀识别
    (validate_eth_address if chain == "eth" else address_script)(addr)  # 完整校验
    return chain

valid = [
    ("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045", "eth"),
    ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "btc"),
    ("bc1qq2mvrp4g3ugd424dw4xv53rgsf8szkrv853jrc", "btc"),
    ("bc1pge0tgdp5c9wmjlq3ge694fne4jterr773u9amv0m4jum2cxa255s3r7k2j", "btc"),
]
for addr, want in valid:
    got = full_check(addr)
    assert got == want, (addr, got, want)
    print(f"  [PASS] {addr[:20]}... -> {got}")

invalid = ["0xZZZZ", "0x123", "hello123", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNaX"]
for addr in invalid:
    try:
        full_check(addr)
    except ValueError:
        print(f"  [PASS] 拒绝非法地址 {addr[:20]}...")
    else:
        raise AssertionError(f"未拒绝非法地址: {addr}")
PY
```

**预期**：4 个合法地址识别正确，4 个非法地址（含 checksum 错误）被拒绝。

---

## 3. 端到端测试地址（真实链上数据，结果随时间可能变化）

> 注意：余额与交易状态会随链上变化；以下为 **2026-12-06** 实测快照。
> `inc=true`（evidence_incomplete）时，低/中风险会降级为未知。

| 地址 | 链 / 类型 | 预期风险 | 说明 |
| --- | --- | --- | --- |
| `1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa` | BTC / P2PKH | ⚪ UNKNOWN（曾为 🟢 低） | 中本聪创世地址，`spent_txo_count=0` 从未花费；因交易数超过 Esplora 上限被截断，按规则降级为未知。手动设 `--max-tx` 也无法绕过 API 截断。 |
| `bc1qq2mvrp4g3ugd424dw4xv53rgsf8szkrv853jrc` | BTC / P2WPKH | 🔴 HIGH | 高频复用地址，witness 中公钥可提取并经 hash160 校验，且有余额。 |
| `bc1pge0tgdp5c9wmjlq3ge694fne4jterr773u9amv0m4jum2cxa255s3r7k2j` | BTC / P2TR | 🔴 HIGH | Taproot 输出含 tweaked x-only 公钥，收款即暴露，且有余额。 |
| `0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045` | ETH / EOA（EIP-7702） | 🔴 HIGH | Vitalik 地址，签名公钥可恢复且校验通过；code 为 `0xef0100…` 委托标记，按 EOA 评估。 |
| `0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48` | ETH / 合约（USDC） | 🟡 MEDIUM | 合约账户无 ECDSA 私钥，标记「不适用本模型」，保守中风险。 |

复现命令：

```bash
python3 -m qrisk <地址> --max-tx 2 --json
```

---

## 4. 缓存测试

```bash
python3 - <<'PY'
from qrisk.btc import scan_btc
from qrisk.cache import CACHE
CACHE.clear()
a = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
r1 = scan_btc(a, max_tx=2); s1 = CACHE.stats()
r2 = scan_btc(a, max_tx=2); s2 = CACHE.stats()
assert r1.risk == r2.risk
assert s2["hits"] > s1["hits"], "第二次扫描应命中缓存"
print("  [PASS] 缓存命中:", s2)
PY
```

**预期**：第二次扫描 hits 增加，风险结果一致。CLI 另可用 `--no-cache` 禁用、`--cache-stats` 查看统计。

### 4.1 持久缓存测试（v0.2，SQLite 默认）

```bash
# 单元测试（47 项：缓存 11 + 迁移建议 9 + 置信度 13 + Web 14）
python3 -m unittest discover -s tests -v

# 跨进程复用烟测：同一 DB 跑两次，第二次应 100% 命中且风险一致
DB=$(mktemp -u /tmp/qrisk-pc-XXXX.sqlite3)
A=1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo
for i in 1 2; do
  python3 -m qrisk "$A" --persist-cache --cache-db "$DB" --cache-stats --json \
    >/tmp/qrisk-pc-$i.json 2>/tmp/qrisk-pc-$i.err
  grep '缓存统计' /tmp/qrisk-pc-$i.err
done
diff <(python3 -c "import json;print(json.load(open('/tmp/qrisk-pc-1.json'))['risk'])") \
     <(python3 -c "import json;print(json.load(open('/tmp/qrisk-pc-2.json'))['risk'])")
```

**预期**：47 项单测全过；第一次 `hits=0`，第二次 `hits>0`（命中率 100%），两次 `risk` 相同；数据库文件落在 `--cache-db` 路径。批量脚本同样支持 `--persist-cache`，两批共享同一数据库。

### 4.2 增强统计与降级 / 清理子命令（v0.2）

```bash
# 统计字段两种缓存一致：backend / entries / hits / misses / expired / evictions / hit_rate
python3 -m qrisk <addr> --cache-stats --quiet --json >/dev/null 2>/tmp/st.err
grep '缓存统计' /tmp/st.err   # backend=memory，含 expired/evictions

# DuckDB 未安装：警告降级到 SQLite，扫描继续（退出码 0，risk 正常）
python3 -m qrisk <addr> --persist-cache --cache-backend duckdb \
  --cache-db /tmp/dg.sqlite3 --cache-stats --quiet --json >/tmp/dg.json 2>/tmp/dg.err
grep -E 'WARN|downgraded' /tmp/dg.err
python3 -c "import json;print(json.load(open('/tmp/dg.json'))['risk'])"  # 正常输出 HIGH/...

# cache clear：删指定文件 / 全部默认文件，不触发扫描
python3 -m qrisk cache clear --cache-db /tmp/dg.sqlite3
python3 -m qrisk cache clear --all
```

**预期**：统计字典含 `expired`/`evictions`；DuckDB 缺失时 stderr 有 `[WARN]` 且 `downgraded: true`，退出码 0、报告正常；`cache clear` 删除文件并打印路径，不存在时跳过不报错。

---

## 5. 容错测试

- **超时 / 429 / 解析失败**：扫描器应返回 ⚪ UNKNOWN 报告（`evidence_incomplete=true`），而非进程崩溃。
  可将 `--esplora`/`--rpc` 指向一个不可达地址验证：

  ```bash
  python3 -m qrisk 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa --esplora http://127.0.0.1:9 --json
  # 预期：risk = UNKNOWN，进程正常退出（退出码 0）
  ```

- **无效地址**：退出码 2，stderr 输出「地址校验失败」。

---

## 6. 批量扫描测试（v0.2）

```bash
cat > /tmp/batch.csv <<'EOF'
address
1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
bc1pge0tgdp5c9wmjlq3ge694fne4jterr773u9amv0m4jum2cxa255s3r7k2j
0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045
invalid_address_xyz
EOF
python3 scripts/batch_scan.py /tmp/batch.csv -o /tmp/batch_out.csv \
  --workers 2 --delay 0.3 --max-tx 2
```

**预期**：输出 4 行（保持输入顺序），前三行风险与单地址扫描一致（UNKNOWN / HIGH / HIGH），
第四行 `error` 非空且其他行为空；进度与缓存统计在 stderr，不在结果 CSV 中。

---

## 6.1 后量子迁移建议测试（v0.2）

```bash
# 9 项单测：分级绑定 / 链绑定 / P2TR / 合约 / 链下签名 / 去重 / 红线 / 三输出
python3 -m unittest discover -s tests -v

# 三种输出都带迁移建议
ADDR=1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo
python3 -m qrisk "$ADDR" --quiet --json 2>/dev/null \
  | python3 -c "import json,sys;d=json.load(sys.stdin);assert d['migration_tips'];print(d['risk'],len(d['migration_tips']))"
python3 -m qrisk "$ADDR" --quiet --md /tmp/mig.md >/dev/null 2>&1
grep -q "后量子迁移建议" /tmp/mig.md && echo "MD 段落 OK"
python3 -m qrisk "$ADDR" --quiet 2>/dev/null | grep -q "迁移建议" && echo "终端段落 OK"
```

**预期**：4 个风险等级均有建议且去重；高风险首条为「优先评估暴露面」、未知风险首条为「补全证据」；BTC 出共识层建议、ETH 出账户抽象建议；结尾始终为「本报告不是迁移或交易指令」，无「绝对安全/保证安全/立即转账」措辞。单地址 JSON / Markdown / 终端与批量 CSV 均带 `migration_tips`。

---

## 6.2 置信度与证据权重测试（v0.2）

```bash
# 13 项单测：分级映射 / 因子生成 / 不确定性来源 / 不改等级 / 红线
python3 -m unittest discover -s tests -v

# 四份输出都带置信度，且风险等级不变
ADDR=1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo
python3 -m qrisk "$ADDR" --quiet --json 2>/dev/null | python3 -c "
import json,sys
d=json.load(sys.stdin)
assert d['confidence']['level'] in ('high','medium','low','unknown')
assert d['confidence']['factors'] or d['risk']=='UNKNOWN'
print('risk=',d['risk'],'confidence=',d['confidence']['level'])
"
python3 -m qrisk "$ADDR" --quiet --md /tmp/conf.md >/dev/null 2>&1
grep -q "## 置信度与证据权重" /tmp/conf.md && echo "MD 段落 OK"
```

**预期**：高风险 + 已校验证据 → `high`；高风险 + 仅统计推断 → `medium`；低风险 + 数据完整 → `high`；`UNKNOWN` → `unknown`。终端/MD/JSON/批量 CSV 均含置信度，且 `risk` 与开启该模块前一致（不改等级）。

---

## 6.3 本地 Web Demo 测试（v0.2）

```bash
# 14 项单测：页面/健康检查、地址校验、限流、超时、上游失败、不持久化
# 扫描器以桩替换，不依赖真实网络
python3 -m unittest discover -s tests -p "test_web.py" -v

# 手动烟测（另开终端，服务会独占当前终端）
python3 -m qrisk web --port 8765
```

```bash
# 1) 页面可访问且带免责声明
curl -sS -o /tmp/index.html -w "HTTP %{http_code}\n" http://127.0.0.1:8765/
grep -q "免责声明" /tmp/index.html && echo "页面含免责 OK"

# 2) 健康检查：声明不持久化
curl -sS http://127.0.0.1:8765/healthz

# 3) 只监听 127.0.0.1（不应出现 0.0.0.0）
ss -ltn 2>/dev/null | grep 8765

# 4) 非法地址 → 400 + 规范错误 JSON（无堆栈）
curl -sS -X POST http://127.0.0.1:8765/scan \
  -H 'Content-Type: application/json' -d '{"address":"abc"}' -w "\nHTTP %{http_code}\n"

# 5) 合法地址 → 200，字段与 CLI 一致
curl -sS -X POST http://127.0.0.1:8765/scan \
  -H 'Content-Type: application/json' \
  -d '{"address":"1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo"}' -o /tmp/web.json
python3 -m qrisk 1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo --quiet --json > /tmp/cli.json
python3 - <<'PY'
import json
a = json.load(open("/tmp/web.json")); b = json.load(open("/tmp/cli.json"))
a.pop("scanned_at"); b.pop("scanned_at")
assert a == b, "web 与 CLI 输出不一致"
print("web 与 CLI 输出一致")
PY

# 6) 限流（可选）：需 min-interval 大于单次扫描耗时才能稳定观察
#    默认 1s 时，扫描本身通常已超过 1s，连续请求会正常返回 200——这符合
#    「两次扫描之间至少间隔 N 秒」的语义，不是缺陷。
#    若要看 429，请用较大间隔启动：qrisk web --port 8765 --min-interval 15
curl -sS -o /dev/null -w "HTTP %{http_code}\n" -X POST http://127.0.0.1:8765/scan \
  -H 'Content-Type: application/json' \
  -d '{"address":"1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo"}'
```

**预期**：

| 检查项 | 预期 |
| --- | --- |
| `GET /` | 200，HTML 含「免责声明」 |
| `GET /healthz` | `{"ok":true,"mode":"local-demo","persistent_storage":false}` |
| 监听地址 | 只有 `127.0.0.1:<port>`，无 `0.0.0.0` |
| 非法地址 | 400，`error.code=invalid_address`，响应无 `Traceback` |
| 合法地址 | 200，含 `risk` / `confidence` / `migration_tips` / `disclaimer` |
| 与 CLI 一致 | 除 `scanned_at` 外所有字段完全相同 |
| 限流 | `--min-interval 15` 启动时，第二次连续请求返回 429 / `rate_limited`；默认 1s 时通常不触发（扫描耗时已超过间隔） |
| `GET /docs` `/openapi.json` | 404（不暴露 API 文档） |
| 持久化 | 仅进程内缓存，不生成数据库文件；页面无 Cookie / localStorage |

> Web 单测里扫描器被替换为桩，因此可离线运行；`test_scan_success_and_payload_matches_cli`
> 直接断言 `POST /scan` 的响应等于 `report.result_payload(sample)`，从代码层面锁住
> 「Web 与 CLI 输出一致」这一约束。

---

## 7. 边界 case（建议后续提为 GitHub issue）

> 以下为本基线已知但未覆盖的边界，按项目规范应逐条建 issue 跟踪。

| # | 边界 case | 现状 | 类型 |
| --- | --- | --- | --- |
| 1 | Esplora 每地址仅返回约 25 笔交易，无法分页 | 用 `spent_txo_count` 全量字段兜底；交易抽样仍可能遗漏 | 数据源局限 |
| 2 | ETH 链下签名（EIP-191/712）无法从链上枚举 | 仅支持 `--offchain-sig-hint` 人工声明 | 覆盖盲区 |
| 3 | P2SH / P2WSH 嵌套脚本未完整解析 | 保守标中风险 | 判定精度 |
| 4 | P2TR tweaked x-only 公钥与原始公钥的语义差异 | 报告中已加严谨说明，仍计入高风险 | 密码学严谨性 |
| 5 | Bech32m / 未来 witness 版本（v2+） | 识别为 `unknown-witness-vN`，按 P2TR 路径处理 | 前瞻兼容 |
| 6 | 公共 RPC 缓存节点可能返回滞后余额 | 报告注明「以全节点索引为准」 | 数据新鲜度 |
| 7 | ETH 纯标准 JSON-RPC 无法按地址枚举交易历史 | 交易索引用 Blockchair；余额/code/签名恢复用 RPC | 架构约束 |

---

## 8. 覆盖率小结

| 维度 | 覆盖情况 |
| --- | --- |
| 风险规则分支 | 13/13 |
| 地址校验 | 4 合法 + 4 非法 |
| 端到端地址 | BTC 3 类 + ETH 2 类 |
| 缓存 / 容错 | 内存缓存已覆盖 |
| 持久缓存 | 11 项单测 + 跨进程命中烟测 + DuckDB 降级 + cache clear |
| 迁移建议 | 9 项单测（分级/链/去重/红线）+ 三输出 smoke |
| 置信度 | 13 项单测（分级/因子/不确定性/不改等级）+ 四输出 smoke |
| 本地 Web Demo | 14 项单测（路由/校验/限流/超时/失败/不持久化）+ 真实 HTTP 烟测 |
| 批量扫描 | 4 地址混合测试 + 重复地址缓存复用 |
| 输出格式 | 文本 / `--json` / `--md` / 批量 CSV 均可用（均含迁移建议） |
