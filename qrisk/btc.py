"""BTC 链上量子风险扫描器 — 基于 Blockstream Esplora API。

只读公开链上数据；不接触私钥、不构造交易。
"""
from __future__ import annotations

import requests

from . import slog
from .cache import CACHE, MemoryCache, cache_key
from .log import debug
from .models import Exposure, ScanResult, RiskLevel
from .risk import assess_btc
from .utils import address_script, hash160, parse_pushdata

DEFAULT_ESPLORA = "https://blockstream.info/api"
HEADERS = {"User-Agent": "qrisk/0.1 (public-chain research tool)"}


def _addr_from_path(path: str) -> str:
    parts = path.strip("/").split("/")
    return parts[1] if len(parts) >= 2 and parts[0] == "address" else ""


def _get(path: str, base: str, timeout: int, cache: MemoryCache = CACHE):
    key = cache_key(base, path)
    hit = cache.get(key)
    if hit is not None:
        return hit
    debug(f"GET {base + path}")
    address = _addr_from_path(path)
    try:
        resp = requests.get(base + path, headers=HEADERS, timeout=timeout)
        if resp.status_code == 404:
            raise RuntimeError("地址无历史记录或地址无效")
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException as exc:
        slog.warning("upstream_request_failed", address=address, source=base,
                     path=path, error=f"{type(exc).__name__}: {exc}")
        raise RuntimeError(f"Esplora 请求失败: {exc}") from exc
    except ValueError as exc:
        slog.warning("upstream_parse_failed", address=address, source=base,
                     path=path, error=f"{type(exc).__name__}: {exc}")
        raise RuntimeError(f"Esplora 响应解析失败: {exc}") from exc
    cache.set(key, data)
    return data


def scan_btc(
    address: str,
    esplora: str = DEFAULT_ESPLORA,
    timeout: int = 25,
    max_tx: int = 300,
    cache: MemoryCache = CACHE,
) -> ScanResult:
    atype, commitment = address_script(address)  # 地址合法性校验失败直接抛 ValueError

    try:
        stats = _get(f"/address/{address}", esplora, timeout, cache)
        txs = _get(f"/address/{address}/txs", esplora, timeout, cache)
    except Exception as exc:
        slog.warning("scan_degraded_unknown", address=address, source=esplora,
                     reason=f"{type(exc).__name__}: {exc}")
        return ScanResult(
            chain="BTC", address=address, address_type=atype,
            risk=RiskLevel.UNKNOWN, has_balance=None, balance_desc="未能获取",
            notes=[
                f"数据获取失败，无法可靠判定：{exc}。",
                "按「不强行定级」原则标记为【未知】，请稍后重试或更换 Esplora 端点。",
            ],
            evidence_incomplete=True,
        )
    chain, mempool = stats.get("chain_stats", {}), stats.get("mempool_stats", {})
    funded = chain.get("funded_txo_sum", 0) + mempool.get("funded_txo_sum", 0)
    spent = chain.get("spent_txo_sum", 0) + mempool.get("spent_txo_sum", 0)
    balance = funded - spent
    tx_count = chain.get("tx_count", 0) + mempool.get("tx_count", 0)
    spent_count = chain.get("spent_txo_count", 0) + mempool.get("spent_txo_count", 0)

    selected = txs[:max_tx]
    exposures: list[Exposure] = []

    for tx in selected:
        block_time = (tx.get("status") or {}).get("block_time")
        txid = tx["txid"]

        # ① input 侧：花费该地址 UTXO 时，公钥进入 scriptSig / witness
        for vin in tx.get("vin", []):
            if vin.get("is_coinbase"):
                continue
            prev = vin.get("prevout") or {}
            if prev.get("scriptpubkey_address") != address:
                continue
            ptype = prev.get("scriptpubkey_type", "")
            pubkey: bytes | None = None
            if ptype in ("p2wpkh", "v0_p2wpkh"):
                witness = vin.get("witness") or []
                if len(witness) >= 2:
                    try:
                        pubkey = bytes.fromhex(witness[-1])
                    except ValueError:
                        pass
            elif ptype == "p2pkh":
                items = parse_pushdata(vin.get("scriptsig", ""))
                if len(items) >= 2:
                    pubkey = items[-1]
            elif ptype == "p2sh":  # 多为 P2SH-P2WPKH 嵌套
                witness = vin.get("witness") or []
                if len(witness) >= 2:
                    try:
                        pubkey = bytes.fromhex(witness[-1])
                    except ValueError:
                        pass

            if pubkey and len(pubkey) in (33, 65):
                verified = hash160(pubkey).hex() == commitment
                where = "scriptSig" if ptype == "p2pkh" else "witness"
                exposures.append(
                    Exposure(
                        txid=txid,
                        mechanism=f"{ptype}_input",
                        detail=f"花费该地址 UTXO 时公钥出现在 {where} 中",
                        pubkey_hex=pubkey.hex(),
                        block_time=block_time,
                        verified=verified,
                    )
                )

        # ② output 侧：P2PK 公钥直写 / P2TR tweaked x-only 公钥
        for vout in tx.get("vout", []):
            vtype = vout.get("scriptpubkey_type", "")
            spk = vout.get("scriptpubkey", "")
            if vtype == "p2pk" or spk.startswith(("21", "41")):
                try:
                    n = 33 if spk.startswith("21") else 65
                    pk = bytes.fromhex(spk[2 : 2 + n * 2])
                    if len(pk) == n and hash160(pk).hex() == commitment:
                        exposures.append(
                            Exposure(
                                txid=txid,
                                mechanism="p2pk_output",
                                detail="公钥直接编码在该地址的收款输出脚本中",
                                pubkey_hex=pk.hex(),
                                block_time=block_time,
                                verified=True,
                            )
                        )
                except ValueError:
                    pass
            elif vtype in ("v1_p2tr", "p2tr") and vout.get("scriptpubkey_address") == address:
                exposures.append(
                    Exposure(
                        txid=txid,
                        mechanism="p2tr_output",
                        detail="tweaked x-only 公钥编码在收款输出脚本中，创建即暴露",
                        pubkey_hex=spk[4:68] if len(spk) >= 68 else None,
                        block_time=block_time,
                        verified=True,
                    )
                )

    # 按 (txid, 机制, 公钥) 去重
    seen: set[tuple[str, str, str | None]] = set()
    unique: list[Exposure] = []
    for exp in exposures:
        key = (exp.txid, exp.mechanism, exp.pubkey_hex)
        if key not in seen:
            seen.add(key)
            unique.append(exp)

    # 证据完整性：交易列表被截断时，靠"未发现证据"得出的低/中风险必须降级为未知；
    # 但来自全量统计字段（spent_count）或已校验正向证据的高风险不受影响。
    evidence_incomplete = len(selected) < tx_count
    level, notes = assess_btc(
        atype, balance > 0, unique, spent_count, evidence_incomplete
    )
    notes.append(
        f"Esplora 每地址最多返回最近约 25 笔交易（本次 {len(selected)} 笔）；"
        f"地址共 {tx_count} 笔交易，全量证据需自建索引。"
    )
    if evidence_incomplete:
        notes.append(
            "evidence_incomplete = true：交易列表被截断。低/中风险已降级为【未知】；"
            "若判定为高风险，其依据是链上全量统计或已校验的公钥证据，不受截断影响。"
        )
    if spent_count and not any(e.verified for e in unique):
        notes.append(
            f"链上统计确认 {spent_count} 个 UTXO 已被花费，但具体签名未在抽样交易中；"
            "判定依据为协议层面的必然暴露（全量统计字段），非抽样遗漏。"
        )
    notes.append("公共索引节点可能返回滞后数据；最终结果应以自建全节点索引为准。")
    if atype == "pqc_candidate":
        # 任务 39：只给标签与红线说明，不新增猜测性风险判定
        notes.insert(0, "[标签] 实验性后量子脚本（PQC 草案格式）：仅识别地址格式，不代表量子安全")
        notes.append(
            "BIP-360（P2QRH）等后量子地址规范仍为草案，witness version 与编码方式尚未定案；"
            "本工具只按地址格式识别，不推断其密码学强度、不预测 Q-Day、不承诺绝对量子安全。"
        )
        notes.append("PQC 算法本身也有密码假设风险；具体安全性须以最终定案规范与独立审计为准。")

    return ScanResult(
        chain="BTC",
        address=address,
        address_type=atype,
        risk=level,
        has_balance=balance > 0,
        balance_desc=f"{balance} sat ({balance / 1e8:.8f} BTC)",
        exposures=unique,
        notes=notes,
        tx_scanned=len(selected),
        evidence_incomplete=evidence_incomplete,
        spent_count=spent_count,
    )
