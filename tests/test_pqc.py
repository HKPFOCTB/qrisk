"""PQC 地址格式识别测试（v0.3 任务 39，轻量）：只识别格式，不新增猜测性判定。"""
from __future__ import annotations

import unittest
from unittest import mock

from qrisk.btc import scan_btc
from qrisk.migration import recommendations
from qrisk.models import RiskLevel
from qrisk.report import result_payload
from qrisk.ruleset import RULESET_VERSION
from qrisk.scan import detect_chain, resolve_chain
from qrisk.utils import _B32, _convertbits, _hrp_expand, _polymod, address_script

PROGRAM = bytes(range(32))


def _bech32m(hrp: str = "bc", version: int = 2, program: bytes = PROGRAM,
             bech32m: bool = True) -> str:
    """生成合法 bech32m（或 bech32）地址，用作样例 PQC 测试地址。"""
    data = [version] + _convertbits(list(program), 8, 5, True)
    const = 0x2BC830A3 if bech32m else 1
    chk = _polymod(_hrp_expand(hrp) + data + [0] * 6) ^ const
    checksum = [(chk >> (5 * (5 - i))) & 31 for i in range(6)]
    return hrp + "1" + "".join(_B32[d] for d in data + checksum)


PQC_ADDR = _bech32m()


class PqcFormatTest(unittest.TestCase):
    def test_sample_pqc_address_recognized(self):
        atype, commitment = address_script(PQC_ADDR)
        self.assertEqual(atype, "pqc_candidate")
        self.assertEqual(commitment, PROGRAM.hex())
        self.assertEqual(detect_chain(PQC_ADDR), "btc")
        self.assertEqual(resolve_chain(PQC_ADDR), "btc")

    def test_legacy_addresses_unaffected(self):
        cases = [
            ("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "p2pkh"),
            (_bech32m(version=0, program=bytes(range(20)), bech32m=False), "p2wpkh"),
            (_bech32m(version=1, program=PROGRAM), "p2tr"),
        ]
        for addr, expected in cases:
            with self.subTest(addr=addr[:20]):
                self.assertEqual(address_script(addr)[0], expected)
        # v0.1 起就存在的既有边界：Base58 version 0x05 的 P2SH 地址被
        # address_script 的 version 检查拒绝。任务 39 不改变这一行为。
        with self.assertRaisesRegex(ValueError, "invalid base58 address version"):
            address_script("3J98t1WpEZ73CNmQviecrnyiWrnqRhWNLy")

    def test_other_high_witness_versions_unchanged(self):
        self.assertEqual(address_script(_bech32m(version=3))[0], "unknown-witness-v3")

    def test_invalid_checksum_still_rejected(self):
        broken = PQC_ADDR[:-1] + ("q" if PQC_ADDR[-1] != "q" else "p")
        with self.assertRaises(ValueError):
            address_script(broken)


class PqcReportTest(unittest.TestCase):
    def _fake_get(self, path, base, timeout, cache):
        if path.endswith("/txs"):
            return []
        return {"chain_stats": {"funded_txo_sum": 0, "spent_txo_sum": 0,
                               "tx_count": 0, "spent_txo_count": 0},
                "mempool_stats": {"funded_txo_sum": 0, "spent_txo_sum": 0,
                                  "tx_count": 0, "spent_txo_count": 0}}

    def test_scan_has_tag_advice_and_no_guess(self):
        with mock.patch("qrisk.btc._get", side_effect=self._fake_get):
            result = scan_btc(PQC_ADDR)
        self.assertEqual(result.address_type, "pqc_candidate")
        # 不做猜测性判定：沿用「未知脚本类型」的既有 UNKNOWN 分支
        self.assertEqual(result.risk, RiskLevel.UNKNOWN)
        joined = " || ".join(result.notes)
        self.assertIn("[标签] 实验性后量子脚本（PQC 草案格式）", joined)
        self.assertIn("不承诺绝对量子安全", joined)
        self.assertIn("密码假设风险", joined)

        tips = recommendations(result)
        pqc = [t for t in tips if "实验性后量子脚本" in t.title]
        self.assertEqual(len(pqc), 1)
        self.assertEqual(pqc[0].priority, "watch")
        detail = pqc[0].detail
        for phrase in ("不预测 Q-Day", "不提供转账步骤", "密码假设风险", "草案"):
            self.assertIn(phrase, detail)

        payload = result_payload(result)
        self.assertEqual(payload["ruleset_version"], RULESET_VERSION)
        self.assertIn("实验性后量子脚本", str(payload["migration_tips"]))

    def test_ruleset_bumped_after_migration_change(self):
        # 任务 37 约定：修改迁移建议必须提升规则版本
        self.assertEqual(RULESET_VERSION, "0.3.1")


if __name__ == "__main__":
    unittest.main()
