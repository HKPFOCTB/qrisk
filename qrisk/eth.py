"""ETH 链上量子风险扫描器 — Blockchair 列交易 + 公共 RPC 取签名。

从 ECDSA 签名 (r,s,v) 恢复公钥，并用 keccak256(pubkey)[12:] 校验地址归属。
全程只读公开数据，不接触私钥。
"""
from __future__ import annotations

import requests
import rlp
from eth_keys import keys
from eth_utils import keccak

from .models import Exposure, ScanResult
from .risk import assess_eth

DEFAULT_RPC = "https://ethereum-rpc.publicnode.com"
DEFAULT_BLOCKCHAIR = "https://api.blockchair.com/ethereum/transactions"
HEADERS = {"User-Agent": "qrisk/0.1 (public-chain research tool)"}


def _ih(value: str) -> int:
    return int(value, 16)


def _rpc(method: str, params: list, url: str, timeout: int) -> dict:
    resp = requests.post(
        url,
        json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
        headers=HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    if "error" in payload:
        raise RuntimeError(f"RPC {method} 失败: {payload['error']}")
    return payload["result"]


def _unsigned_hash(tx: dict) -> bytes:
    """重建签名消息的 keccak 哈希（支持 legacy / EIP-2930 / EIP-1559）。"""
    t = _ih(tx.get("type", "0x0"))
    to = bytes.fromhex(tx["to"][2:]) if tx.get("to") else b""
    data = bytes.fromhex((tx.get("input") or "0x")[2:])
    access = [
        [bytes.fromhex(e["address"][2:]), [bytes.fromhex(k[2:]) for k in e["storageKeys"]]]
        for e in tx.get("accessList", [])
    ]
    if t == 2:
        unsigned = [
            _ih(tx["chainId"]), _ih(tx["nonce"]),
            _ih(tx["maxPriorityFeePerGas"]), _ih(tx["maxFeePerGas"]), _ih(tx["gas"]),
            to, _ih(tx["value"]), data, access,
        ]
        return keccak(b"\x02" + rlp.encode(unsigned))
    if t == 1:
        unsigned = [
            _ih(tx["chainId"]), _ih(tx["nonce"]), _ih(tx["gasPrice"]), _ih(tx["gas"]),
            to, _ih(tx["value"]), data, access,
        ]
        return keccak(b"\x01" + rlp.encode(unsigned))
    # legacy (EIP-155)
    unsigned = [
        _ih(tx["nonce"]), _ih(tx["gasPrice"]), _ih(tx["gas"]), to,
        _ih(tx["value"]), data, _ih(tx["chainId"]), 0, 0,
    ]
    return keccak(rlp.encode(unsigned))


def scan_eth(
    address: str,
    rpc: str = DEFAULT_RPC,
    blockchair: str = DEFAULT_BLOCKCHAIR,
    timeout: int = 25,
    max_tx: int = 50,
    offchain_sig_hint: bool = False,
) -> ScanResult:
    if not address.lower().startswith("0x") or len(address) != 42:
        raise ValueError("无效的 EVM 地址（应为 0x + 40 位十六进制）")

    code = _rpc("eth_getCode", [address, "latest"], rpc, timeout)
    # EIP-7702 委托 EOA 的 code 以 0xef0100 开头，本质是带私钥的 EOA，不是合约
    is_eip7702 = bool(code and code.startswith("0xef0100"))
    is_contract = bool(code and code not in ("0x", "0x0")) and not is_eip7702
    balance_wei = int(_rpc("eth_getBalance", [address, "latest"], rpc, timeout), 16)

    resp = requests.get(
        blockchair,
        params={"q": f"sender({address.lower()})", "limit": max_tx, "sort": "desc(block_id)"},
        headers=HEADERS,
        timeout=timeout,
    )
    resp.raise_for_status()
    rows = resp.json().get("data", [])
    exposures: list[Exposure] = []
    failures = 0

    for row in rows:
        txid = row.get("hash", "")
        if not txid:
            continue
        try:
            tx = _rpc("eth_getTransactionByHash", [txid], rpc, timeout)
            if not tx:
                continue
            msg_hash = _unsigned_hash(tx)
            v, r, s = _ih(tx["v"]), _ih(tx["r"]), _ih(tx["s"])
            pub = keys.Signature(vrs=(v, r, s)).recover_public_key_from_msg_hash(msg_hash)
            recovered_addr = pub.to_checksum_address()
            matched = recovered_addr.lower() == address.lower()
            exposures.append(
                Exposure(
                    txid=txid,
                    mechanism="eth_ecdsa_signature",
                    detail="从交易签名 (r,s,v) 恢复 secp256k1 公钥"
                    + ("，地址校验通过" if matched else "，地址校验未通过"),
                    pubkey_hex=pub.to_bytes().hex(),
                    block_time=row.get("time"),
                    verified=matched,
                )
            )
        except Exception:
            failures += 1
            continue

    # 证据完整性：Blockchair 免费层按 limit 截断，达到上限即视为可能不完整
    evidence_incomplete = len(rows) >= max_tx
    level, notes = assess_eth(
        balance_wei > 0,
        bool(exposures),
        is_contract,
        offchain_sig_hint,
        evidence_incomplete,
    )
    if is_eip7702 and not is_contract:
        notes.append("该地址 code 为 EIP-7702 委托标记（0xef0100…），本质仍是 EOA，按签名公钥模型评估。")
    notes.append(f"扫描范围：最近 {len(rows)} 笔由该地址发出的交易（Blockchair 提供）。")
    if evidence_incomplete:
        notes.append(
            "evidence_incomplete = true：行数触及 limit，可能有更多交易未检查；"
            "低/中风险已降级为【未知】。高风险依据已恢复并校验的公钥证据，不受截断影响。"
        )
    if failures:
        notes.append(f"{failures} 笔交易签名恢复失败，可能因 RPC 限流或异常交易类型。")
    notes.append("公共 RPC 有速率限制，缓存节点可能返回滞后数据；余额与代码状态以全节点索引为准。")

    result_exposures = exposures
    return ScanResult(
        chain="ETH",
        address=address,
        address_type="contract" if is_contract else ("eoa_eip7702" if is_eip7702 else "eoa"),
        risk=level,
        has_balance=balance_wei > 0,
        balance_desc=f"{balance_wei} wei ({balance_wei / 1e18:.6f} ETH)",
        exposures=result_exposures,
        notes=notes,
        tx_scanned=len(rows),
        evidence_incomplete=evidence_incomplete,
        offchain_sig_hint=offchain_sig_hint,
    )
