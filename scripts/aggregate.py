#!/usr/bin/env python3
"""聚合统计 + 可视化 + 中英双语报告生成。

读取 survey_btc.py 导出的 CSV / summary.json，产出：
  - figures/*.png（脚本类型分布、风险分布、暴露率、价值分层）
  - REPORT.md / REPORT_EN.md（含方法、数据、局限、免责声明）

只读数据，不接触私钥。
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 加载项目内置的中文字体（保证跨平台可复现），缺失时回退系统字体
from matplotlib import font_manager

_FONT_CANDIDATES = [
    ROOT / "assets" / "qrisk-cjk-subset.otf",
]
for _fp in _FONT_CANDIDATES:
    if _fp.exists():
        font_manager.fontManager.addfont(str(_fp))
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=str(_fp)).get_name()
        break
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

RISK_COLORS = {"HIGH": "#d62728", "MEDIUM": "#ff7f0e", "LOW": "#2ca02c", "UNKNOWN": "#7f7f7f"}
RISK_LABELS = {"HIGH": "高风险", "MEDIUM": "中风险", "LOW": "低风险", "UNKNOWN": "未知"}
CATEGORY_LABELS = {
    "A": "A 暴露+有余额",
    "B": "B 暴露+无余额",
    "C": "C 仅哈希+有余额",
    "D": "D 仅哈希+无余额",
}


def load(data_dir: Path):
    rows = list(csv.DictReader(open(data_dir / "btc_sample.csv", encoding="utf-8")))
    summary = json.load(open(data_dir / "btc_summary.json", encoding="utf-8"))
    for r in rows:
        r["balance_sat"] = int(r["balance_sat"])
        r["balance_btc"] = float(r["balance_btc"])
        r["spent_txo_count"] = int(r["spent_txo_count"])
        r["pubkey_exposed"] = r["pubkey_exposed"] == "True"
        r["has_balance"] = r["has_balance"] == "True"
    return rows, summary


def fig_types(summary, out: Path):
    counts = summary["block_script_distribution"]["counts"]
    # 过滤噪音类型，按数量排序
    items = sorted(((k, v) for k, v in counts.items() if v > 0 and k != "op_return"),
                   key=lambda x: -x[1])[:8]
    if not items:
        return
    labels = [x[0] for x in items]
    vals = [x[1] for x in items]
    plt.figure(figsize=(8, 4.5))
    bars = plt.bar(labels, vals, color="#1f77b4")
    for b, v in zip(bars, vals):
        plt.text(b.get_x() + b.get_width() / 2, v, str(v), ha="center", va="bottom", fontsize=9)
    plt.title("BTC 近期区块输出类型分布（全量 output）")
    plt.ylabel("输出数量")
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(out / "01_script_type_dist.png", dpi=130)
    plt.close()


def fig_risk(rows, out: Path):
    rc = Counter(r["risk"] for r in rows)
    order = ["HIGH", "MEDIUM", "LOW", "UNKNOWN"]
    labels = [RISK_LABELS[k] for k in order if rc.get(k)]
    vals = [rc[k] for k in order if rc.get(k)]
    colors = [RISK_COLORS[k] for k in order if rc.get(k)]
    plt.figure(figsize=(6.5, 4.5))
    plt.bar(labels, vals, color=colors)
    for i, v in enumerate(vals):
        plt.text(i, v, str(v), ha="center", va="bottom")
    plt.title("样本地址风险等级分布")
    plt.ylabel("地址数")
    plt.tight_layout()
    plt.savefig(out / "02_risk_dist.png", dpi=130)
    plt.close()


def fig_exposure_by_type(rows, out: Path):
    by = defaultdict(lambda: [0, 0])  # type -> [total, exposed]
    for r in rows:
        by[r["type"]][0] += 1
        by[r["type"]][1] += int(r["pubkey_exposed"])
    types = sorted(by, key=lambda t: -by[t][0])[:8]
    rates = [by[t][1] / by[t][0] for t in types]
    plt.figure(figsize=(8, 4.5))
    bars = plt.bar(types, [x * 100 for x in rates], color="#9467bd")
    for b, v in zip(bars, rates):
        plt.text(b.get_x() + b.get_width() / 2, v * 100, f"{v:.0%}", ha="center", va="bottom", fontsize=9)
    plt.title("各脚本类型公钥暴露率（样本）")
    plt.ylabel("暴露率 (%)")
    plt.ylim(0, 115)
    plt.xticks(rotation=30, ha="right")
    plt.tight_layout()
    plt.savefig(out / "03_exposure_by_type.png", dpi=130)
    plt.close()


def fig_value_buckets(rows, out: Path):
    buckets = [(0, 0.001), (0.001, 0.1), (0.1, 1), (1, 10), (10, float("inf"))]
    labels = ["<0.001", "0.001-0.1", "0.1-1", "1-10", ">10 BTC"]
    stats = defaultdict(lambda: [0, 0])
    for r in rows:
        v = r["balance_btc"]
        for i, (lo, hi) in enumerate(buckets):
            if lo <= v < hi:
                stats[i][0] += 1
                stats[i][1] += int(r["pubkey_exposed"])
                break
    rates = [(stats[i][1] / stats[i][0] * 100) if stats[i][0] else 0 for i in range(len(buckets))]
    counts = [stats[i][0] for i in range(len(buckets))]
    plt.figure(figsize=(8, 4.5))
    bars = plt.bar(labels, rates, color="#2ca02c")
    for b, rate, c in zip(bars, rates, counts):
        plt.text(b.get_x() + b.get_width() / 2, rate, f"{rate:.0f}%\n(n={c})",
                 ha="center", va="bottom", fontsize=8)
    plt.title("按余额分层的公钥暴露率")
    plt.ylabel("暴露率 (%)")
    plt.ylim(0, 125)
    plt.tight_layout()
    plt.savefig(out / "04_exposure_by_value.png", dpi=130)
    plt.close()


def build_report(rows, summary, out_dir: Path, lang: str):
    meta = summary["meta"]
    em = summary["exposure_metrics"]
    rc = summary["risk_distribution"]
    cc = summary["category_distribution"]
    types = summary["sample_type_distribution"]
    is_cn = lang == "zh"

    if is_cn:
        lines = [
            "# BTC 链上量子暴露面抽样报告",
            "",
            f"> 生成时间：{meta['generated_at']} ｜ 工具：qrisk v{meta['version']} ｜ 区块高度：{meta['tip_height']}",
            "",
            "## 摘要（结论先行）",
            "",
            f"对最近 **{meta['blocks_scanned']} 个区块**（{meta['block_range'][0]}–{meta['block_range'][1]}，共 {meta['tx_in_blocks']} 笔交易）"
            f"的地址输出建立抽样框，按脚本类型分层抽取 **{meta['sample_size']} 个地址**，"
            f"用 qrisk 的协议层规则判定公钥暴露面。核心发现：",
            "",
            f"- **地址暴露率 {em['sample_address_exposure_rate']:.1%}**：样本中公钥已上链的地址占比。",
            f"- **价值加权暴露率 {em['value_weighted_exposure_rate']:.1%}**：按当前余额加权，大额地址的暴露程度。",
            f"- **复用放大 {em['reuse_amplification_count']} 个地址（{em['reuse_amplification_rate']:.1%}）**："
            "既曾花费（公钥已暴露）又仍有余额——这是最需要关注的群体。",
            "",
            "> ⚠️ 公钥暴露 ≠ 私钥被盗。本报告不预测量子攻击时间，评级描述的是暴露面而非被攻击概率。",
            "",
            "## 方法",
            "",
            "1. **抽样框**：取最近区块全部交易输出，提取 `scriptpubkey_address`，去重得地址池。",
            f"2. **分层抽样**：按脚本类型分层；层内 60% 按 value 降序（大地址优先）、40% 随机，固定种子 `{meta['seed']}`。",
            "3. **判定**：对抽中地址读取 Esplora 全量统计字段（`spent_txo_count` 等），复用 `qrisk.risk.assess_btc`。",
            "4. **证据级别**：判定来自协议层事实——P2PKH/P2WPKH 的花费必然在 scriptSig/witness 披露公钥，"
            "P2PK/P2TR 的输出脚本本身含公钥。未做逐笔 hash160 校验（单地址复核请用 `qrisk scan`）。",
            "",
            "## 核心数据",
            "",
            "### 风险等级分布",
            "",
            "| 等级 | 地址数 | 占比 |",
            "| --- | --- | --- |",
        ]
        total = len(rows)
        for k in ["HIGH", "MEDIUM", "LOW", "UNKNOWN"]:
            if rc.get(k):
                lines.append(f"| {RISK_LABELS[k]} | {rc[k]} | {rc[k]/total:.1%} |")
        lines += [
            "",
            "![风险分布](figures/02_risk_dist.png)",
            "",
            "### 四类暴露分类",
            "",
            "| 类别 | 含义 | 地址数 |",
            "| --- | --- | --- |",
        ]
        for k in ["A", "B", "C", "D"]:
            lines.append(f"| {CATEGORY_LABELS[k]} | — | {cc.get(k, 0)} |")
        lines += [
            "",
            "### 地址类型分布（样本）",
            "",
            "| 类型 | 地址数 |",
            "| --- | --- |",
        ]
        for t, n in sorted(types.items(), key=lambda x: -x[1]):
            lines.append(f"| {t} | {n} |")
        lines += [
            "",
            "![脚本类型分布](figures/01_script_type_dist.png)",
            "",
            "![各类型暴露率](figures/03_exposure_by_type.png)",
            "",
            "![按余额分层暴露率](figures/04_exposure_by_value.png)",
            "",
            "## 与迁移工作的关联",
            "",
            "- **P2PK / P2TR** 地址公钥在收款时即暴露，对应 BIP-360 / Bitcoin Security Consortium 关注的存量风险敞口。",
            "- **P2PKH / P2WPKH 未花费地址**仅哈希上链，是迁移优先级最低的群体；但一旦复用即进入暴露池。",
            "- **复用放大系数**量化了「历史暴露污染当前 UTXO」的规模，是钱包侧提示用户避免地址复用的数据依据。",
            "",
            "## 局限性",
            "",
        ]
        for lim in summary["limitations"]:
            lines.append(f"1. {lim}" if lines[-1].startswith("## 局限性") or lines[-1][:2].rstrip(".").isdigit() == "" else f"- {lim}")
        # 修正上面对局限列表的编号（统一用 1. 2. 3.）
        idx = next(i for i, l in enumerate(lines) if l == "## 局限性")
        fixed = []
        for j, l in enumerate(lines[idx + 1:]):
            if l.startswith(("1. ", "- ")):
                fixed.append(f"{len(fixed)+1}. {l.split(' ', 1)[1]}")
        lines = lines[:idx + 1] + fixed
        lines += [
            "",
            "## 免责声明",
            "",
            "本报告为学术与安全研究产物，不是安全审计报告，不构成资产处置建议。"
            "不预测量子计算机上线时间，不代表任何地址会被立即攻击。禁止用于攻击、盗窃等非法用途。",
            "",
        ]
        return "\n".join(lines)
    else:
        lines = [
            "# Bitcoin On-Chain Quantum Exposure — Sample Report",
            "",
            f"> Generated: {meta['generated_at']} | Tool: qrisk v{meta['version']} | Tip height: {meta['tip_height']}",
            "",
            "## Summary (bottom line up front)",
            "",
            f"We built a sampling frame from output addresses in the most recent **{meta['blocks_scanned']} blocks** "
            f"({meta['block_range'][0]}–{meta['block_range'][1]}, {meta['tx_in_blocks']} transactions) and drew "
            f"**{meta['sample_size']} addresses** stratified by script type, then applied qrisk's protocol-level "
            "public-key exposure rules. Key findings:",
            "",
            f"- **Address exposure rate {em['sample_address_exposure_rate']:.1%}**: share of sampled addresses whose public key is on-chain.",
            f"- **Value-weighted exposure {em['value_weighted_exposure_rate']:.1%}**: exposure weighted by current balance.",
            f"- **Reuse amplification {em['reuse_amplification_count']} addresses ({em['reuse_amplification_rate']:.1%})**: "
            "previously spent (key exposed) yet still holding funds — the group that matters most.",
            "",
            "> ⚠️ Public-key exposure ≠ private key theft. This report does not predict attack timelines; "
            "ratings describe exposure surface, not probability of attack.",
            "",
            "## Methodology",
            "",
            "1. **Frame**: extract `scriptpubkey_address` from all outputs in recent blocks, deduplicate.",
            f"2. **Stratified sampling**: by script type; within each stratum 60% by descending value, 40% random, fixed seed `{meta['seed']}`.",
            "3. **Classification**: read Esplora full stats (`spent_txo_count`, etc.) and reuse `qrisk.risk.assess_btc`.",
            "4. **Evidence level**: based on protocol facts — P2PKH/P2WPKH spending necessarily reveals the key in "
            "scriptSig/witness; P2PK/P2TR embed the key in the output script. No per-tx hash160 check (use `qrisk scan` for that).",
            "",
            "## Key Data",
            "",
            "### Risk distribution",
            "",
            "| Level | Count | Share |",
            "| --- | --- | --- |",
        ]
        total = len(rows)
        en_labels = {"HIGH": "High", "MEDIUM": "Medium", "LOW": "Low", "UNKNOWN": "Unknown"}
        for k in ["HIGH", "MEDIUM", "LOW", "UNKNOWN"]:
            if rc.get(k):
                lines.append(f"| {en_labels[k]} | {rc[k]} | {rc[k]/total:.1%} |")
        lines += [
            "",
            "### Exposure categories",
            "",
            "| Category | Meaning | Count |",
            "| --- | --- | --- |",
        ]
        en_cat = {"A": "exposed + funded", "B": "exposed + empty", "C": "hash-only + funded", "D": "hash-only + empty"}
        for k in ["A", "B", "C", "D"]:
            lines.append(f"| {k} | {en_cat[k]} | {cc.get(k, 0)} |")
        lines += [
            "",
            "![Script type distribution](figures/01_script_type_dist.png)",
            "",
            "![Exposure by type](figures/03_exposure_by_type.png)",
            "",
            "![Exposure by value](figures/04_exposure_by_value.png)",
            "",
            "## Relevance to Migration Work",
            "",
            "- **P2PK / P2TR** expose the public key on receipt, matching the legacy exposure concern behind BIP-360 / BSC.",
            "- **Unspent P2PKH / P2WPKH** carry only a hash and are the lowest migration priority — until reused.",
            "- The **reuse amplification factor** quantifies how historical exposure contaminates current UTXOs, "
            "usable as wallet-side evidence against address reuse.",
            "",
            "## Limitations",
            "",
        ]
        for i, lim in enumerate(summary["limitations"], 1):
            lines.append(f"{i}. {lim}")
        lines += [
            "",
            "## Disclaimer",
            "",
            "This report is an academic/security research artifact, not a security audit or asset advice. "
            "It does not predict quantum computing timelines or imply any address will be attacked. "
            "No use for attacking, theft, or other illegal purposes is permitted.",
            "",
        ]
        return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--figures", default=str(ROOT / "figures"))
    ap.add_argument("--out", default=str(ROOT))
    args = ap.parse_args()

    data_dir, fig_dir, out_dir = Path(args.data), Path(args.figures), Path(args.out)
    fig_dir.mkdir(parents=True, exist_ok=True)
    rows, summary = load(data_dir)

    print("生成图表 ...")
    fig_types(summary, fig_dir)
    fig_risk(rows, fig_dir)
    fig_exposure_by_type(rows, fig_dir)
    fig_value_buckets(rows, fig_dir)

    print("生成报告 ...")
    (out_dir / "REPORT.md").write_text(build_report(rows, summary, out_dir, "zh"), encoding="utf-8")
    (out_dir / "REPORT_EN.md").write_text(build_report(rows, summary, out_dir, "en"), encoding="utf-8")
    print(f"完成：figures/*.png, REPORT.md, REPORT_EN.md")


if __name__ == "__main__":
    main()
