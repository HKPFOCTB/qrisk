"""规则版本测试（v0.3 任务 37）：四份输出携带版本、版本校验、版本随规则变更。

`test_version_matches_expected` 是**刻意硬编码**的：改动判定规则却忘记提升
RULESET_VERSION（或忘记更新 ruleset-changes.md）时，这条会失败提醒同步。
"""
from __future__ import annotations

import unittest

from qrisk.batch import FIELDS, render_summary_md, summarize
from qrisk.models import RiskLevel, ScanResult
from qrisk.report import render_markdown, render_terminal, result_payload
from qrisk.ruleset import (
    RULESET_COMPONENTS,
    RULESET_VERSION,
    RulesetMismatchError,
    assert_ruleset_match,
    validate_ruleset,
)


def _result() -> ScanResult:
    return ScanResult(
        chain="BTC", address="1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
        address_type="p2pkh", risk=RiskLevel.LOW, has_balance=False,
        balance_desc="0 sat", notes=["仅哈希承诺"], tx_scanned=1,
    )


class RulesetVersionTest(unittest.TestCase):
    def test_version_matches_expected(self):
        # 任务 39 新增迁移建议后按规则提升至 0.3.1（同步 ruleset-changes.md）
        self.assertEqual(RULESET_VERSION, "0.3.1")

    def test_components_bound_to_three_modules(self):
        self.assertEqual(set(RULESET_COMPONENTS), {"risk", "confidence", "migration"})
        self.assertTrue(all(v.endswith(".py") for v in RULESET_COMPONENTS.values()))

    def test_validate_ruleset(self):
        self.assertTrue(validate_ruleset(RULESET_VERSION))
        self.assertFalse(validate_ruleset("0.2.0"))
        self.assertFalse(validate_ruleset(None))
        self.assertFalse(validate_ruleset(""))

    def test_assert_ruleset_match(self):
        self.assertEqual(assert_ruleset_match({"ruleset_version": RULESET_VERSION}),
                         RULESET_VERSION)
        with self.assertRaisesRegex(RulesetMismatchError, "规则版本不匹配"):
            assert_ruleset_match({"ruleset_version": "0.1.0"})
        with self.assertRaises(RulesetMismatchError):
            assert_ruleset_match({})


class ReportCarriesVersionTest(unittest.TestCase):
    def test_json_payload(self):
        payload = result_payload(_result())
        self.assertEqual(payload["ruleset_version"], RULESET_VERSION)
        assert_ruleset_match(payload)

    def test_terminal_and_markdown(self):
        self.assertIn(f"规则版本   : {RULESET_VERSION}", render_terminal(_result()))
        self.assertIn(f"| 规则版本 | `{RULESET_VERSION}`", render_markdown(_result()))

    def test_batch_csv_field_appended_at_end(self):
        self.assertEqual(FIELDS[-1], "ruleset_version")
        # 原有 16 列的列名与顺序不变（旧脚本兼容）
        self.assertEqual(FIELDS[:-1], [
            "address", "chain", "address_type", "risk", "risk_label", "has_balance",
            "balance_desc", "tx_scanned", "evidence_incomplete", "exposure_count",
            "exposure_txids", "notes", "confidence", "confidence_note",
            "migration_tips", "error",
        ])

    def test_summary_carries_version(self):
        s = summarize([])
        self.assertEqual(s["ruleset_version"], RULESET_VERSION)
        self.assertIn(f"| 规则版本 | `{RULESET_VERSION}`", render_summary_md(s))

    def test_changes_doc_records_current_version(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        text = (root / "ruleset-changes.md").read_text(encoding="utf-8")
        self.assertIn(f"| {RULESET_VERSION} |", text)
        self.assertIn("BIP", text)
        self.assertIn("EIP", text)


if __name__ == "__main__":
    unittest.main()
