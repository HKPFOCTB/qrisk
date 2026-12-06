"""证据权重与置信度模块单元测试：分级映射、因子生成、不确定性来源、红线。

运行：python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk.confidence import EvidenceFactor, assess
from qrisk.models import Exposure, RiskLevel, ScanResult


def mk(risk, chain="BTC", atype="p2pkh", exposures=None, spent=0,
       incomplete=False, offchain=False, has_balance=True):
    return ScanResult(
        chain=chain, address="dummy", address_type=atype, risk=risk,
        has_balance=has_balance, balance_desc="test",
        exposures=exposures or [], spent_count=spent,
        evidence_incomplete=incomplete, offchain_sig_hint=offchain,
    )


def verified_exp():
    return Exposure(txid="t", mechanism="p2pkh_input", detail="d", verified=True)


def unverified_exp():
    return Exposure(txid="t", mechanism="p2pkh_input", detail="d", verified=False)


class ConfidenceTests(unittest.TestCase):
    def test_high_with_verified_is_high(self):
        a = assess(mk(RiskLevel.HIGH, exposures=[verified_exp()]))
        self.assertEqual(a.level, "high")
        self.assertEqual(a.label, "高置信")

    def test_high_statistical_is_medium(self):
        a = assess(mk(RiskLevel.HIGH, spent=5))
        self.assertEqual(a.level, "medium")
        self.assertTrue(any(f.source == "statistical" for f in a.factors))

    def test_medium_indirect_is_medium(self):
        self.assertEqual(assess(mk(RiskLevel.MEDIUM, atype="p2sh")).level, "medium")
        self.assertEqual(assess(mk(RiskLevel.MEDIUM, chain="ETH", atype="contract")).level, "medium")

    def test_low_complete_is_high(self):
        a = assess(mk(RiskLevel.LOW, has_balance=False))
        self.assertEqual(a.level, "high")
        self.assertIn("不等于绝对安全", a.summary)

    def test_low_incomplete_is_low(self):
        # 正常流程会被 risk 层降级为 UNKNOWN，这里直接构造以覆盖分支
        a = assess(mk(RiskLevel.LOW, has_balance=False, incomplete=True))
        self.assertEqual(a.level, "low")

    def test_unknown_is_unknown(self):
        a = assess(mk(RiskLevel.UNKNOWN, incomplete=True))
        self.assertEqual(a.level, "unknown")
        self.assertIn("不代表「安全」", a.summary)

    def test_unverified_factor_is_low(self):
        a = assess(mk(RiskLevel.HIGH, exposures=[unverified_exp()]))
        f = next(x for x in a.factors if x.source == "onchain_unverified")
        self.assertEqual(f.weight, "low")
        self.assertEqual(f.count, 1)

    def test_offchain_factor_and_uncertainty(self):
        a = assess(mk(RiskLevel.MEDIUM, chain="ETH", atype="eth", offchain=True))
        self.assertTrue(any(f.source == "indirect" for f in a.factors))
        self.assertTrue(any("链下签名" in u for u in a.uncertainty_sources))

    def test_incomplete_adds_uncertainty(self):
        a = assess(mk(RiskLevel.HIGH, spent=2, incomplete=True))
        self.assertTrue(any("截断" in u for u in a.uncertainty_sources))

    def test_chain_specific_uncertainty(self):
        btc = assess(mk(RiskLevel.LOW, chain="BTC", has_balance=False))
        eth = assess(mk(RiskLevel.LOW, chain="ETH", atype="eth", has_balance=False))
        self.assertTrue(any("Esplora" in u for u in btc.uncertainty_sources))
        self.assertTrue(any("Blockchair" in u for u in eth.uncertainty_sources))

    def test_as_dict_shape(self):
        a = assess(mk(RiskLevel.HIGH, exposures=[verified_exp()]))
        d = a.as_dict()
        self.assertEqual(set(d), {"level", "label", "summary", "factors", "uncertainty_sources"})
        self.assertEqual(set(d["factors"][0]), {"source", "weight", "count", "detail"})

    def test_does_not_change_risk(self):
        r = mk(RiskLevel.HIGH, exposures=[verified_exp()])
        assess(r)
        self.assertEqual(r.risk, RiskLevel.HIGH)

    def test_no_banned_wording(self):
        blob = ""
        for risk in RiskLevel:
            a = assess(mk(risk))
            blob += a.summary + " ".join(a.uncertainty_sources)
        for banned in ("绝对安全", "保证安全", "立即转账"):
            # 「不等于绝对安全」是允许的否定表述
            self.assertNotIn(f"{banned}。", blob)
            self.assertNotIn(f"是{banned}", blob)


if __name__ == "__main__":
    unittest.main()
