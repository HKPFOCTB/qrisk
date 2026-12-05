"""命令行入口：qrisk <address> [--chain auto|btc|eth]"""
from __future__ import annotations

import argparse
import json
import sys

from .btc import DEFAULT_ESPLORA, scan_btc
from .eth import DEFAULT_RPC, scan_eth
from .models import ScanResult
from .report import DISCLAIMER, render_markdown, render_terminal


def detect_chain(address: str) -> str:
    a = address.strip()
    if a.lower().startswith("0x") and len(a) == 42:
        return "eth"
    return "btc"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qrisk",
        description="链上量子风险扫描工具 — 识别公钥已上链且仍有资产的地址（研究用途）",
        epilog="注意：本工具不存储私钥、不构造交易、不预测攻击时间。",
    )
    parser.add_argument("address", help="BTC 或 ETH 地址")
    parser.add_argument("--chain", choices=["auto", "btc", "eth"], default="auto")
    parser.add_argument("--md", metavar="FILE", help="导出 Markdown 报告到指定文件")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出完整结果")
    parser.add_argument("--max-tx", type=int, default=300, help="最多扫描的交易数（默认 300）")
    parser.add_argument("--rpc", default=DEFAULT_RPC, help="以太坊 RPC 端点")
    parser.add_argument("--esplora", default=DEFAULT_ESPLORA, help="Esplora API 基址")
    parser.add_argument("--timeout", type=int, default=25, help="单次请求超时（秒）")
    parser.add_argument(
        "--offchain-sig-hint",
        action="store_true",
        help="ETH：已知该 EOA 曾签名链下消息（EIP-191/712），按中风险线索评估",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    address = args.address.strip()
    chain = args.chain if args.chain != "auto" else detect_chain(address)

    try:
        if chain == "btc":
            result: ScanResult = scan_btc(
                address, esplora=args.esplora, timeout=args.timeout, max_tx=args.max_tx
            )
        else:
            result = scan_eth(
                address,
                rpc=args.rpc,
                timeout=args.timeout,
                max_tx=min(args.max_tx, 100),
                offchain_sig_hint=args.offchain_sig_hint,
            )
    except Exception as exc:
        print(f"扫描失败：{exc}", file=sys.stderr)
        return 2

    if args.json:
        print(
            json.dumps(
                {
                    "chain": result.chain,
                    "address": result.address,
                    "address_type": result.address_type,
                    "risk": result.risk.value,
                    "risk_label": result.risk.label,
                    "has_balance": result.has_balance,
                    "balance_desc": result.balance_desc,
                    "tx_scanned": result.tx_scanned,
                    "evidence_incomplete": result.evidence_incomplete,
                    "offchain_sig_hint": result.offchain_sig_hint,
                    "scanned_at": result.scanned_at,
                    "exposures": [e.as_dict() for e in result.exposures],
                    "notes": result.notes,
                    "disclaimer": DISCLAIMER,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(render_terminal(result))

    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_markdown(result))
        print(f"Markdown 报告已保存：{args.md}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
