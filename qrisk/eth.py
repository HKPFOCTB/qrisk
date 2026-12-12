"""ETH 链上量子风险扫描器 — Blockchair 列交易 + 公共 RPC 取签名。

从 ECDSA 签名 (r,s,v) 恢复公钥，并用 keccak256(pubkey)[12:] 校验地址归属。
全程只读公开数据，不接触私钥、不构造交易。
"""
from __future__ import annotations

import requests
import rlp
from eth_keys import keys
from eth_utils import keccak

from . import slog
from .cache import CACHE, MemoryCache, cache_key
from .log import debug
from .models import Exposure, ScanResult, RiskLevel
from .risk import assess_eth
from .utils import validate_eth_address

DEFAULT_RPC = "https://ethereum-rpc.publicnode.com"
DEFAULT_BLOCKCHAIR = "https://api.blockchair.com/ethereum/transactions"
HEADERS = {"User-Agent": "qrisk/0.1 (public-chain research tool)"}


def _ih(value: str) -> int:
    return int(value, 16)


def _rpc(
    method: str, params: list, url: str, timeout: int, cache: MemoryCache = CACHE
) -> dict:
    key = cache_key(url, method, {"params": repr(params)})
    hit = cache.get(key)
    if hit is not None:
        return hit
    debug(f"RPC {method} -> {url}")
    address = params[0] if params and isinstance(params[0], str) and params[0].startswith("0x") else ""
    try:
        resp = requests.post(
            url,
            json={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
            headers=HEADERS,
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError) as exc:
        slog.warning("upstream_rpc_failed", address=address, source=url,
                     method=method, error=f"{type(exc).__name__}: {exc}")
        raise
    if "error" in payload:
        slog.warning("upstream_rpc_error", address=address, source=url,
                     method=method, error=str(payload["error"]))
        raise RuntimeError(f"RPC {method} 失败: {payload['error']}")
    result = payload["result"]
    cache.set(key, result)
    return result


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


def _unknown_result(address: str, reason: str, source: str = "") -> ScanResult:
    """数据获取失败时返回 UNKNOWN 报告，而不是让整个命令崩溃。"""
    slog.warning("scan_degraded_unknown", address=address, source=source, reason=reason)
    return ScanResult(
        chain="ETH",
        address=address,
        address_type="unknown",
        risk=RiskLevel.UNKNOWN,
        has_balance=None,
        balance_desc="未能获取",
        notes=[
            f"数据获取失败，无法可靠判定：{reason}。",
            "按「不强行定级」原则标记为【未知】，请稍后重试或更换数据源端点。",
        ],
        evidence_incomplete=True,
    )


def scan_eth(
    address: str,
    rpc: str = DEFAULT_RPC,
    blockchair: str = DEFAULT_BLOCKCHAIR,
    timeout: int = 25,
    max_tx: int = 50,
    offchain_sig_hint: bool = False,
    cache: MemoryCache = CACHE,
) -> ScanResult:
    validate_eth_address(address)

    # 关键数据获取失败 → 降级 UNKNOWN，不抛异常中断
    try:
        code = _rpc("eth_getCode", [address, "latest"], rpc, timeout, cache)
        balance_wei = int(_rpc("eth_getBalance", [address, "latest"], rpc, timeout, cache), 16)
    except Exception as exc:
        return _unknown_result(address, f"RPC 不可用或超时: {exc}", source=rpc)

    # EIP-7702 委托 EOA 的 code 以 0xef0100 开头，本质是带私钥的 EOA，不是合约
    is_eip7702 = bool(code and code.startswith("0xef0100"))
    is_contract = bool(code and code not in ("0x", "0x0")) and not is_eip7702

    bc_params = {
        "q": f"sender({address.lower()})",
        "limit": max_tx,
        "sort": "desc(block_id)",
    }
    bc_key = cache_key(blockchair, "", bc_params)
    bc_hit = cache.get(bc_key)
    if bc_hit is not None:
        rows = bc_hit
    else:
        debug(f"GET {blockchair} q={bc_params['q']}")
        try:
            resp = requests.get(
                blockchair, params=bc_params, headers=HEADERS, timeout=timeout
            )
            resp.raise_for_status()
            rows = resp.json().get("data", [])
        except Exception as exc:
            slog.warning("upstream_index_failed", address=address, source=blockchair,
                         error=f"{type(exc).__name__}: {exc}")
            return _unknown_result(address, f"交易索引不可用或解析失败: {exc}",
                                   source=blockchair)
        cache.set(bc_key, rows)

    exposures: list[Exposure] = []
    failures = 0
    for row in rows:
        txid = row.get("hash", "")
        if not txid:
            continue
        try:
            tx = _rpc("eth_getTransactionByHash", [txid], rpc, timeout, cache)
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
    evidence_incomplete = len(rows) >= max_tx or failures > 0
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
            "evidence_incomplete = true：行数触及 limit 或存在签名恢复失败；"
            "低/中风险已降级为【未知】。高风险依据已恢复并校验的公钥证据，不受影响。"
        )
    if failures:
        notes.append(f"{failures} 笔交易签名恢复失败，可能因 RPC 限流或异常交易类型。")
    notes.append("公共 RPC 有速率限制，缓存节点可能返回滞后数据；余额与代码状态以全节点索引为准。")

    return ScanResult(
        chain="ETH",
        address=address,
        address_type="contract" if is_contract else ("eoa_eip7702" if is_eip7702 else "eoa"),
        risk=level,
        has_balance=balance_wei > 0,
        balance_desc=f"{balance_wei} wei ({balance_wei / 1e18:.6f} ETH)",
        exposures=exposures,
        notes=notes,
        tx_scanned=len(rows),
        evidence_incomplete=evidence_incomplete,
        offchain_sig_hint=offchain_sig_hint,
    )
