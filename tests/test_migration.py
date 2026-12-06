"""迁移建议模块单元测试：分级绑定、链绑定、去重、红线。

运行：python3 -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from qrisk.migration import MigrationTip, recommendations
from qrisk.models import RiskLevel, ScanResult


def make_result(level, chain="BTC", atype="p2pkh", offchain=False):
    return ScanResult(
        chain=chain, address="dummy", address_type=atype, risk=level,
        has_balance=True, balance_desc="test", offchain_sig_hint=offchain,
    )


class MigrationTests(unittest.TestCase):
    def test_all_levels_have_tips(self):
        for level in RiskLevel:
            tips = recommendations(make_result(level))
            self.assertTrue(tips, f"{level} 无建议")
            for t in tips:
                self.assertIsInstance(t, MigrationTip)
                self.assertTrue(t.title and t.detail)

    def test_high_uris_exposure_tip(self):
        tips = recommendations(make_result(RiskLevel.HIGH))
        self.assertIn("优先评估暴露面", tips[0].title)
        self.assertEqual(tips[0].priority, "now")

    def test_unknown_says_complete_evidence_first(self):
        tips = recommendations(make_result(RiskLevel.UNKNOWN))
        self.assertTrue(any("补全证据" in t.title for t in tips))
        self.assertEqual(tips[0].priority, "now")

    def test_chain_specific(self):
        btc = recommendations(make_result(RiskLevel.LOW, "BTC", "p2wpkh"))
        eth = recommendations(make_result(RiskLevel.LOW, "ETH", "eth"))
        self.assertTrue(any("共识层" in t.title for t in btc))
        self.assertTrue(any("账户抽象" in t.title for t in eth))
        self.assertFalse(any("账户抽象" in t.title for t in btc))

    def test_p2tr_and_contract_specific(self):
        p2tr = recommendations(make_result(RiskLevel.MEDIUM, "BTC", "p2tr"))
        self.assertTrue(any("tweaked" in t.title for t in p2tr))
        contract = recommendations(make_result(RiskLevel.MEDIUM, "ETH", "contract"))
        self.assertTrue(any("合约账户" in t.title for t in contract))
        eip7702 = recommendations(make_result(RiskLevel.MEDIUM, "ETH", "eip7702"))
        self.assertTrue(any("合约账户" in t.title for t in eip7702))

    def test_offchain_hint(self):
        with_hint = recommendations(make_result(RiskLevel.MEDIUM, "ETH", "eth", True))
        without = recommendations(make_result(RiskLevel.MEDIUM, "ETH", "eth", False))
        self.assertTrue(any("链下签名" in t.title for t in with_hint))
        self.assertFalse(any("链下签名" in t.title for t in without))

    def test_dedup_and_redline(self):
        tips = recommendations(make_result(RiskLevel.HIGH, "BTC", "p2tr"))
        titles = [t.title for t in tips]
        self.assertEqual(len(titles), len(set(titles)), "标题应去重")
        # 红线：始终以「不是迁移或交易指令」提示收尾
        self.assertIn("不是迁移或交易指令", tips[-1].title)
        # 红线：不出现「保证安全」类措辞
        blob = " ".join(t.detail + t.title for t in tips)
        for banned in ("绝对安全", "保证安全", "立即转账"):
            self.assertNotIn(banned, blob)

    def test_as_dict_fields(self):
        tip = recommendations(make_result(RiskLevel.HIGH))[0]
        d = tip.as_dict()
        self.assertEqual(set(d), {"priority", "priority_label", "title", "detail"})
        self.assertEqual(d["priority_label"], "优先关注")

    def test_render_outputs_contain_tips(self):
        from qrisk.report import render_markdown, render_terminal
        r = make_result(RiskLevel.HIGH)
        self.assertIn("迁移建议", render_terminal(r))
        self.assertIn("后量子迁移建议", render_markdown(r))


if __name__ == "__main__":
    unittest.main()
