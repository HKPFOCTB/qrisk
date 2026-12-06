#!/usr/bin/env python3
"""BTC 链上量子暴露面抽样统计 — qrisk 开放数据附件。

方法（对齐 RESEARCH_PLAN.md §3）：
  1. 取最近 N 个区块的全部交易输出，提取 scriptpubkey_address 作为抽样框。
  2. 按脚本类型分层（p2pkh / p2wpkh / p2tr / p2sh / p2wsh / p2pk）。
  3. 每层内按 value 加权随机抽样（大地址优先，但保留小样本）。
  4. 对抽中地址调用 Esplora /address/:addr 的全量统计字段。
  5. 复用 qrisk.risk.assess_btc 的分类逻辑，直接按协议层事实判定暴露。
  6. 导出 CSV + summary.json，固定随机种子保证可复现。

只读公开数据，不接触私钥，不构造交易。
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import requests

# 让脚本可从仓库根目录以 `python3 scripts/survey_btc.py` 运行
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk import __version__ as QRISK_VERSION
from qrisk.models import RiskLevel
from qrisk.risk import assess_btc
from qrisk.utils import address_script

ESPLORA = "https://blockstream.info/api"
HEADERS = {"User-Agent": f"qrisk-survey/{QRISK_VERSION} (public-chain research)"}

# Esplora 的 scriptpubkey_type 与 qrisk 内部类型对齐
_TYPE_ALIAS = {
    "v0_p2wpkh": "p2wpkh",
    "v0_p2wsh": "p2wsh",
    "v1_p2tr": "p2tr",
    "p2wpkh": "p2wpkh",
    "p2wsh": "p2wsh",
    "p2tr": "p2tr",
    "p2pkh": "p2pkh",
    "p2pk": "p2pk",
    "p2sh": "p2sh",
}


def normalize_type(t: str) -> str:
    return _TYPE_ALIAS.get(t, t)


def _get(path: str, timeout: int = 25, retries: int = 3, as_text: bool = False):
    """带重试的 GET，429/5xx 退避。as_text=True 时返回纯文本（如 /block-height）。"""
    last = None
    for attempt in range(retries):
        try:
            resp = requests.get(ESPLORA + path, headers=HEADERS, timeout=timeout)
            if resp.status_code == 429 or resp.status_code >= 500:
                time.sleep(1.5 * (attempt + 1))
                last = RuntimeError(f"HTTP {resp.status_code}")
                continue
            resp.raise_for_status()
            return resp.text.strip() if as_text else resp.json()
        except requests.RequestException as exc:
            last = exc
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"请求 {path} 失败: {last}")


def sample_addresses(blocks: int, sample_size: int, seed: int, timeout: int):
    """从最近 N 个区块构造地址池，按类型分层 + 价值加权抽样。"""
    tip = _get("/blocks/tip/height", timeout)
    # Esplora 的 /blocks 返回最近 15 个区块摘要；更多需逐高度取 hash
    recent = _get("/blocks", timeout)
    block_meta: list[tuple[int, str]] = []
    if blocks <= len(recent):
        for b in recent[:blocks]:
            block_meta.append((b["height"], b["id"]))
    else:
        # 先覆盖 /blocks 给出的，再往前补
        for b in recent:
            block_meta.append((b["height"], b["id"]))
        h = recent[0]["height"] - 1
        while len(block_meta) < blocks and h >= 0:
            bh = _get(f"/block-height/{h}", timeout, as_text=True)
            block_meta.append((h, bh))
            h -= 1

    rng = random.Random(seed)
    # address -> (type, value_sat)
    addr_pool: dict[str, tuple[str, int]] = {}
    # 区块级脚本类型分布（全量 output，非抽样）
    block_type_count: Counter[str] = Counter()
    block_type_value: defaultdict[str, int] = defaultdict(int)
    tx_total = 0

    for height, bhash in block_meta:
        txs = _get(f"/block/{bhash}/txs", timeout)
        tx_total += len(txs)
        for tx in txs:
            for vout in tx.get("vout", []):
                vtype = normalize_type(vout.get("scriptpubkey_type", "unknown"))
                val = vout.get("value", 0)
                block_type_count[vtype] += 1
                block_type_value[vtype] += val
                addr = vout.get("scriptpubkey_address")
                if not addr:
                    continue
                try:
                    atype, _ = address_script(addr)
                except Exception:
                    atype = vtype
                # 同一地址在区块内多次出现，累计 value
                if addr in addr_pool:
                    pt, pv = addr_pool[addr]
                    addr_pool[addr] = (pt, pv + val)
                else:
                    addr_pool[addr] = (atype, val)

    # 按类型分层
    by_type: defaultdict[str, list[tuple[str, int]]] = defaultdict(list)
    for addr, (atype, val) in addr_pool.items():
        by_type[atype].append((addr, val))

    # 比例分配样本量，每层至少 1 个（若存在），大层向上取整余量
    total_addr = len(addr_pool)
    sample_size = min(sample_size, total_addr)
    quota: dict[str, int] = {}
    assigned = 0
    types = sorted(by_type.keys())
    for t in types:
        q = max(1, round(sample_size * len(by_type[t]) / total_addr))
        quota[t] = q
        assigned += q
    # 修正总数偏差
    while assigned > sample_size:
        t = max(quota, key=lambda k: quota[k])
        if quota[t] > 1:
            quota[t] -= 1
            assigned -= 1
        else:
            break
    while assigned < sample_size:
        t = max(types, key=lambda k: len(by_type[k]) - quota.get(k, 0))
        if quota.get(t, 0) < len(by_type[t]):
            quota[t] = quota.get(t, 0) + 1
            assigned += 1
        else:
            break

    # 层内加权抽样：60% 按 value 降序取头部，40% 纯随机
    sampled: list[tuple[str, str, int]] = []
    for t in types:
        q = quota.get(t, 0)
        pool = by_type[t]
        if q <= 0:
            continue
        head_n = int(q * 0.6)
        head = sorted(pool, key=lambda x: x[1], reverse=True)[:head_n]
        rest_candidates = [x for x in pool if x not in head]
        rand_n = min(q - len(head), len(rest_candidates))
        rest = rng.sample(rest_candidates, rand_n)
        for addr, val in head + rest:
            sampled.append((addr, t, val))

    return {
        "tip": tip,
        "block_meta": block_meta,
        "tx_total": tx_total,
        "block_type_count": dict(block_type_count),
        "block_type_value": dict(block_type_value),
        "pool_size": total_addr,
        "sampled": sampled,
        "by_type_size": {t: len(v) for t, v in by_type.items()},
        "quota": quota,
    }


def classify(addr: str, atype: str, value: int, timeout: int) -> dict:
    """对单个地址取全量统计字段，复用 qrisk 风险规则分类。"""
    stats = _get(f"/address/{addr}", timeout)
    chain = stats.get("chain_stats", {})
    mempool = stats.get("mempool_stats", {})
    funded = chain.get("funded_txo_sum", 0) + mempool.get("funded_txo_sum", 0)
    spent = chain.get("spent_txo_sum", 0) + mempool.get("spent_txo_sum", 0)
    balance = funded - spent
    spent_count = chain.get("spent_txo_count", 0) + mempool.get("spent_txo_count", 0)
    tx_count = chain.get("tx_count", 0) + mempool.get("tx_count", 0)

    # 复用 qrisk 判定：无 exposures（不做逐笔抽样），只靠全量统计字段
    level, notes = assess_btc(
        atype, balance > 0, [], spent_count=spent_count, evidence_incomplete=False
    )

    # 映射到 RESEARCH_PLAN §3.3 的 A/B/C/D 四类
    pubkey_exposed = spent_count > 0 or atype in ("p2pk", "p2tr") or atype.startswith("unknown-witness")
    has_balance = balance > 0
    if pubkey_exposed and has_balance:
        category = "A"
    elif pubkey_exposed and not has_balance:
        category = "B"
    elif not pubkey_exposed and has_balance:
        category = "C"
    else:
        category = "D"

    return {
        "address": addr,
        "type": atype,
        "pool_value_sat": value,
        "funded_sat": funded,
        "spent_sat": spent,
        "balance_sat": balance,
        "balance_btc": round(balance / 1e8, 8),
        "spent_txo_count": spent_count,
        "tx_count": tx_count,
        "pubkey_exposed": pubkey_exposed,
        "has_balance": has_balance,
        "risk": level.value,
        "category": category,
        "evidence_notes": " | ".join(notes[:2]),
    }


def main():
    ap = argparse.ArgumentParser(description="BTC 链上量子暴露面抽样统计")
    ap.add_argument("--blocks", type=int, default=15, help="回溯区块数（默认 15）")
    ap.add_argument("--sample-size", type=int, default=120, help="抽样地址数（默认 120）")
    ap.add_argument("--seed", type=int, default=42, help="随机种子（默认 42，保证可复现）")
    ap.add_argument("--timeout", type=int, default=25, help="单次请求超时（秒）")
    ap.add_argument("--out", default=str(ROOT / "data"), help="输出目录")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    print(f"[1/4] 构造抽样框：最近 {args.blocks} 个区块 ...")
    frame = sample_addresses(args.blocks, args.sample_size, args.seed, args.timeout)
    print(f"      tip 高度 {frame['tip']}，交易 {frame['tx_total']} 笔，"
          f"地址池 {frame['pool_size']}，抽样 {len(frame['sampled'])}")

    print(f"[2/4] 逐地址判定（{len(frame['sampled'])} 个请求，带重试）...")
    rows: list[dict] = []
    failed = 0
    for i, (addr, atype, val) in enumerate(frame["sampled"], 1):
        try:
            rows.append(classify(addr, atype, val, args.timeout))
        except Exception as exc:
            failed += 1
            print(f"      [{i}/{len(frame['sampled'])}] 失败 {addr[:16]}...: {exc}")
        if i % 20 == 0:
            print(f"      [{i}/{len(frame['sampled'])}] 已处理")
        time.sleep(0.05)  # 轻微限速，友好访问公共 API

    print(f"[3/4] 导出 CSV + summary.json ...")
    csv_path = out / "btc_sample.csv"
    fields = ["address", "type", "pool_value_sat", "funded_sat", "spent_sat",
              "balance_sat", "balance_btc", "spent_txo_count", "tx_count",
              "pubkey_exposed", "has_balance", "risk", "category", "evidence_notes"]
    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in fields})

    # 汇总
    risk_dist = Counter(r["risk"] for r in rows)
    cat_dist = Counter(r["category"] for r in rows)
    type_dist = Counter(r["type"] for r in rows)
    values = [r["balance_sat"] for r in rows if r["balance_sat"] > 0]
    exposed_rows = [r for r in rows if r["pubkey_exposed"]]
    reused_rows = [r for r in rows if r["spent_txo_count"] > 0 and r["has_balance"]]
    total_value = sum(r["balance_sat"] for r in rows)
    exposed_value = sum(r["balance_sat"] for r in exposed_rows)

    summary = {
        "meta": {
            "tool": "qrisk",
            "version": QRISK_VERSION,
            "chain": "BTC",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "esplora": ESPLORA,
            "tip_height": frame["tip"],
            "blocks_scanned": len(frame["block_meta"]),
            "block_range": [frame["block_meta"][-1][0], frame["block_meta"][0][0]],
            "tx_in_blocks": frame["tx_total"],
            "address_pool": frame["pool_size"],
            "sample_size": len(rows),
            "failed_requests": failed,
            "seed": args.seed,
            "sampling": "按脚本类型分层 + 层内 60% 价值加权 / 40% 随机",
        },
        "block_script_distribution": {
            "counts": frame["block_type_count"],
            "value_sat": frame["block_type_value"],
        },
        "sample_type_distribution": dict(type_dist),
        "risk_distribution": dict(risk_dist),
        "category_distribution": dict(cat_dist),
        "exposure_metrics": {
            "sample_address_exposure_rate": round(len(exposed_rows) / len(rows), 4) if rows else 0,
            "value_weighted_exposure_rate": round(exposed_value / total_value, 4) if total_value else 0,
            "reuse_amplification_count": len(reused_rows),
            "reuse_amplification_rate": round(len(reused_rows) / len(rows), 4) if rows else 0,
            "median_balance_btc": round(statistics.median(values) / 1e8, 8) if values else 0,
            "total_sample_balance_btc": round(total_value / 1e8, 4),
        },
        "limitations": [
            "抽样框仅覆盖近期区块的收款地址，不代表全 UTXO 集",
            "P2PK 输出无标准地址，Esplora 区块统计计入类型分布但不进入地址抽样",
            "公钥暴露判定来自协议层全量统计（spent_txo_count / 脚本类型），非逐笔交易抽样",
            "未做 hash160 逐笔校验；如需证据级复核请对单地址运行 qrisk 扫描",
            "公共 API 可能返回滞后数据，结果以全节点索引为准",
            "公钥暴露 ≠ 私钥被盗，不预测量子攻击时间",
        ],
    }
    summary_path = out / "btc_summary.json"
    with open(summary_path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)

    print(f"[4/4] 完成")
    print(f"      CSV:     {csv_path}")
    print(f"      Summary: {summary_path}")
    print("\n=== 关键指标 ===")
    print(f"  样本地址数: {len(rows)}  (失败 {failed})")
    print(f"  风险分布:   {dict(risk_dist)}")
    print(f"  四类分布:   {dict(cat_dist)}")
    print(f"  地址暴露率: {summary['exposure_metrics']['sample_address_exposure_rate']:.2%}")
    print(f"  价值加权暴露率: {summary['exposure_metrics']['value_weighted_exposure_rate']:.2%}")
    print(f"  复用放大:   {len(reused_rows)} 个地址 ({summary['exposure_metrics']['reuse_amplification_rate']:.2%})")


if __name__ == "__main__":
    main()
