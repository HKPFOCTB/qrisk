"""BTC 地址 / 脚本解析工具。纯研究用途，不处理任何私钥。"""
from __future__ import annotations

import hashlib

_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_GEN = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)


def sha256(b: bytes) -> bytes:
    return hashlib.sha256(b).digest()


def hash160(b: bytes) -> bytes:
    return hashlib.new("ripemd160", sha256(b)).digest()


def validate_eth_address(address: str) -> str:
    """校验 EVM 地址：0x + 40 位十六进制，返回规范化小写形式。"""
    a = address.strip()
    if not (a.startswith("0x") or a.startswith("0X")) or len(a) != 42:
        raise ValueError("无效的 EVM 地址（应为 0x + 40 位十六进制）")
    body = a[2:]
    if any(c not in "0123456789abcdefABCDEF" for c in body):
        raise ValueError("无效的 EVM 地址（含非十六进制字符）")
    return a.lower()


def b58decode(s: str) -> bytes:
    n = 0
    for ch in s:
        n = n * 58 + _B58.index(ch)
    zeros = len(s) - len(s.lstrip("1"))
    body = n.to_bytes((n.bit_length() + 7) // 8, "big") if n else b""
    return b"\x00" * zeros + body


def _polymod(values: list[int]) -> int:
    chk = 1
    for v in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ v
        for i in range(5):
            if (top >> i) & 1:
                chk ^= _GEN[i]
    return chk


def _hrp_expand(hrp: str) -> list[int]:
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _convertbits(data: list[int], frm: int, to: int, pad: bool = True) -> list[int]:
    acc = bits = 0
    out: list[int] = []
    maxv = (1 << to) - 1
    for value in data:
        if value < 0 or value >> frm:
            raise ValueError("invalid bech32 data")
        acc = (acc << frm) | value
        bits += frm
        while bits >= to:
            bits -= to
            out.append((acc >> bits) & maxv)
    if pad:
        if bits:
            out.append((acc << (to - bits)) & maxv)
    elif bits >= frm or ((acc << (to - bits)) & maxv):
        raise ValueError("invalid bech32 padding")
    return out


def bech32_decode(addr: str) -> tuple[int, bytes]:
    """解码 segwit 地址，返回 (witness_version, program)。含校验和验证。"""
    s = addr.lower()
    pos = s.rfind("1")
    if pos < 1:
        raise ValueError("no bech32 separator")
    hrp, tail = s[:pos], s[pos + 1 :]
    data = [_B32.find(c) for c in tail]
    if any(x < 0 for x in data) or len(data) < 6:
        raise ValueError("invalid bech32 characters")
    checksum = _polymod(_hrp_expand(hrp) + data)
    if checksum not in (1, 0x2BC830A3):
        raise ValueError("invalid bech32 checksum")
    payload = data[:-6]
    version = payload[0]
    program = bytes(_convertbits(payload[1:], 5, 8, False))
    return version, program


def _validate_b58_checksum(s: str) -> None:
    """校验 Base58Check 地址：double-SHA256 前 4 字节 == 尾部 4 字节校验和。"""
    if any(c not in _B58 for c in s):
        raise ValueError("invalid base58 character")
    raw = b58decode(s)
    if len(raw) < 5:
        raise ValueError("invalid base58 address length")
    payload, checksum = raw[:-4], raw[-4:]
    if sha256(sha256(payload))[:4] != checksum:
        raise ValueError("invalid base58 checksum")


def address_script(address: str) -> tuple[str, str]:
    """返回 (脚本类型, 地址承诺的 hex：hash160 或 taproot program)。含合法性校验。"""
    a = address.strip()
    if not a:
        raise ValueError("empty address")
    if a[0] in "13":
        _validate_b58_checksum(a)
        raw = b58decode(a)
        if len(raw) != 25 or raw[0] != 0x00:
            raise ValueError("invalid base58 address version/length")
        return ("p2pkh" if a[0] == "1" else "p2sh"), raw[1:21].hex()
    if a.lower().startswith(("bc1", "tb1", "bcrt1")):
        version, prog = bech32_decode(a)
        if version == 0 and len(prog) == 20:
            return "p2wpkh", prog.hex()
        if version == 0 and len(prog) == 32:
            return "p2wsh", prog.hex()
        if version == 1 and len(prog) == 32:
            return "p2tr", prog.hex()
        # BIP-360（P2QRH）等后量子地址草案：这里**只做地址格式识别**。
        # 草案的最终 witness version / 编码尚未定案，因此仅对
        # "witness v2 + 32 字节程序" 标注为实验性后量子脚本候选；
        # 不推断密码学强度、不承诺量子安全、不改 risk.py 判定内核。
        if version == 2 and len(prog) == 32:
            return "pqc_candidate", prog.hex()
        if 2 <= version <= 16:
            return f"unknown-witness-v{version}", prog.hex()
        raise ValueError(f"unsupported witness version {version}")
    raise ValueError(f"unsupported address prefix: {address[:4]}")


def parse_pushdata(script_hex: str) -> list[bytes]:
    """解析脚本中的 push 数据段，遇到非 push 操作码即停止。"""
    try:
        b = bytes.fromhex(script_hex)
    except ValueError:
        return []
    out: list[bytes] = []
    i = 0
    while i < len(b):
        op = b[i]
        i += 1
        if op == 0:
            out.append(b"")
            continue
        if 1 <= op <= 75:
            n = op
        elif op == 0x4C:
            if i >= len(b):
                break
            n = b[i]
            i += 1
        elif op == 0x4D:
            if i + 2 > len(b):
                break
            n = int.from_bytes(b[i : i + 2], "little")
            i += 2
        elif op == 0x4E:
            if i + 4 > len(b):
                break
            n = int.from_bytes(b[i : i + 4], "little")
            i += 4
        else:
            break
        if i + n > len(b):
            break
        out.append(b[i : i + n])
        i += n
    return out
