"""审计级证据包（v0.4 S4）：可复算结论 + 可核对证据的只读归档。

**定位**：本包是「公钥暴露面的证据快照」，不是安全认证、不是被攻击概率、
不构成迁移或交易指令；结果以自建全节点索引为准。

**「可复现」的准确口径**：结论可复算 + 证据可核对，**不承诺重跑必然得到
同一结果**。公共节点数据可能滞后或重组、余额会变动、数据源会切换，重跑
出现差异属于正常现象，差异应记录在 sources.json 而不是被抹平。

默认不生成，需 CLI ``--audit-pack PATH`` 显式开启；不含私钥、签名、交易
构造逻辑，不自动上传，不附加调用方身份标签。
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import api
from .core import DISCLAIMER
from .models import ScanResult

FORMAT = "qrisk-audit-pack"
FORMAT_VERSION = "1"
_HASHES_NAME = "HASHES.sha256"

_REPRO_NOTE = (
    "本包支持「结论可复算 + 证据可核对」，不承诺重跑必然得到同一结果。"
    "公共节点数据可能滞后或重组、余额会变动、数据源会切换；重跑出现差异属正常现象，"
    "差异本身应记录在 sources.json 而不是被抹平。"
)
_SCOPE_NOTE = (
    "本包是公钥暴露面的证据快照，不是安全认证、不是被攻击概率、不构成迁移或交易指令；"
    "结果以自建全节点索引为准。"
)
_PACK_NOTE = (
    "pack_hash 口径：除 HASHES.sha256 自身外所有成员按路径排序后，内容顺序拼接的 sha256；"
    "result_hash 口径：result_payload() 去掉 scanned_at 后按键排序、ensure_ascii=False、"
    "separators=(',', ':') 序列化的 UTF-8 字节的 sha256。"
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_bytes(obj: Any) -> bytes:
    return (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n").encode("utf-8")


def canonical_result(payload: dict) -> bytes:
    """规范化结果字节：去掉 scanned_at，按键排序，紧凑分隔。"""
    reduced = {k: v for k, v in payload.items() if k != "scanned_at"}
    return json.dumps(reduced, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")


def result_hash(payload: dict) -> str:
    """结论哈希：不受扫描时间影响，用于比对两次扫描的结论是否一致。"""
    return hashlib.sha256(canonical_result(payload)).hexdigest()


def build_audit_pack(
    result: ScanResult,
    path: str | Path,
    *,
    payload: dict | None = None,
    params: dict | None = None,
    sources: dict | None = None,
) -> dict:
    """生成 ZIP 审计包，返回 manifest 摘要（含路径与各哈希）。

    ``payload`` 缺省时用 ``result_payload(result)``；``params`` / ``sources``
    由调用层（CLI）提供，本模块只做归档、不发起任何网络请求。
    """
    from .report import result_payload

    pl = payload if payload is not None else result_payload(result)
    params = dict(params or {})
    info = dict(sources or {})
    info.setdefault("mode", "single_source")
    info.setdefault("endpoints", [])
    info.setdefault("disagreements", list(result.source_disagreements))
    info.setdefault("events_note", "健康探测 / 熔断 / 降级事件写入结构化日志（--log-file）；本文件记录端点最终状态。")

    files: dict[str, bytes] = {}

    # 证据：逐条公钥暴露记录 + 说明性备注
    for i, exp in enumerate(result.exposures, 1):
        files[f"evidence/{i:04d}.json"] = _json_bytes({
            "index": i, **exp.as_dict(),
            "evidence_note": "来自扫描结果中的暴露证据记录，不含可重放的原始交易体。",
        })
    files["evidence/index.json"] = _json_bytes({
        "count": len(result.exposures),
        "notes": result.notes,
        "source_disagreements": list(result.source_disagreements),
        "evidence_incomplete": result.evidence_incomplete,
        "tx_scanned": result.tx_scanned,
    })

    files["result.json"] = _json_bytes(pl)
    files["sources.json"] = _json_bytes(info)

    rh = result_hash(pl)
    manifest = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "generated_at": _utc_now(),
        "address": result.address,
        "chain": result.chain,
        "address_type": result.address_type,
        "risk": result.risk.value,
        "evidence_count": len(result.exposures),
        "scanned_at": result.scanned_at,
        "params": params,
        "result_hash": rh,
        **api.versions(),
        "sdk_api_updated": api.SDK_API_UPDATED,
        "reproducibility_note": _REPRO_NOTE,
        "scope_note": _SCOPE_NOTE,
        "disclaimer": DISCLAIMER,
    }
    files["manifest.json"] = _json_bytes(manifest)

    files["README.txt"] = (
        "qrisk 审计级证据包\n"
        "==================\n\n"
        + _SCOPE_NOTE + "\n\n" + _REPRO_NOTE + "\n\n"
        "复现步骤：\n"
        "  1. 用 HASHES.sha256 逐文件核对 sha256，并核对 pack_hash 与 result_hash；\n"
        "  2. 用同版本 qrisk 的 result_payload() 复算结论，或用 assert_ruleset_match() 校验规则版本；\n"
        "  3. 逐条核对 evidence/*.json 的 txid / mechanism / pubkey_hex / verified；\n"
        "  4. 如需排查数据源分歧，查 sources.json 与结构化日志（--log-file）。\n\n"
        + _PACK_NOTE + "\n\n"
        + DISCLAIMER + "\n"
    ).encode("utf-8")

    # pack_hash 不含 HASHES.sha256 自身，避免自引用
    ordered = [files[k] for k in sorted(files)]
    pack_hash = hashlib.sha256(b"".join(ordered)).hexdigest()

    lines = [
        "# qrisk audit pack hashes (sha256)",
        "# " + _PACK_NOTE,
        f"result_hash  {rh}",
        f"pack_hash    {pack_hash}",
    ]
    for name in sorted(files):
        lines.append(f"{hashlib.sha256(files[name]).hexdigest()}  {name}")
    files[_HASHES_NAME] = ("\n".join(lines) + "\n").encode("utf-8")

    dest = Path(path).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(name, files[name])

    return {"path": str(dest), "result_hash": rh, "pack_hash": pack_hash,
            "files": sorted(files), **api.versions()}


def verify_audit_pack(path: str | Path) -> dict:
    """校验归档包哈希自洽与 manifest 完整性（只读，不联网）。

    返回 ``{"ok", "files", "result_hash", "pack_hash", "ruleset_match",
    "versions"}``；哈希或结构异常抛 ``ValueError``。
    """
    with zipfile.ZipFile(Path(path).expanduser()) as zf:
        names = zf.namelist()
        data = {n: zf.read(n) for n in names}
    if _HASHES_NAME not in data:
        raise ValueError(f"缺少 {_HASHES_NAME}")
    for needed in ("manifest.json", "result.json", "sources.json", "README.txt"):
        if needed not in data:
            raise ValueError(f"缺少 {needed}")

    recorded: dict[str, str] = {}
    special: dict[str, str] = {}
    for line in data[_HASHES_NAME].decode("utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("result_hash", "pack_hash"):
            special[parts[0]] = parts[1]
        elif len(parts) == 2:
            recorded[parts[1]] = parts[0]

    for name, expected in recorded.items():
        if name not in data:
            raise ValueError(f"HASHES 中登记的文件不存在：{name}")
        if hashlib.sha256(data[name]).hexdigest() != expected:
            raise ValueError(f"哈希不匹配：{name}")
    others = {k: v for k, v in data.items() if k != _HASHES_NAME}
    if set(others) != set(recorded):
        raise ValueError("HASHES 登记文件集合与 ZIP 成员不一致")
    pack = hashlib.sha256(b"".join(others[k] for k in sorted(others))).hexdigest()
    if pack != special.get("pack_hash"):
        raise ValueError("pack_hash 不匹配")

    pl = json.loads(data["result.json"])
    rh = result_hash(pl)
    if rh != special.get("result_hash"):
        raise ValueError("result_hash 与 result.json 不一致")
    manifest = json.loads(data["manifest.json"])
    if manifest.get("result_hash") != rh:
        raise ValueError("manifest.result_hash 与 result.json 不一致")

    from .ruleset import validate_ruleset
    return {
        "ok": True, "files": sorted(data), "result_hash": rh,
        "pack_hash": pack,
        "ruleset_match": validate_ruleset(manifest.get("ruleset_version")),
        "versions": {k: manifest.get(k) for k in
                     ("software_version", "sdk_api_version", "ruleset_version")},
    }
