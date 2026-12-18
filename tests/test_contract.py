"""v0.4 S3：契约快照、兼容校验与版本随预期变更。"""
from __future__ import annotations

import unittest
from unittest import mock

from qrisk import api, contract
from qrisk.errors import QRiskError, SDKContractError


class TestSnapshot(unittest.TestCase):
    def test_sdk_api_version_is_frozen_value(self):
        self.assertEqual(api.SDK_API_VERSION, "0.1.0")
        self.assertEqual(contract.CONTRACT_SNAPSHOT["sdk_api_version"], "0.1.0")

    def test_verify_contract_passes(self):
        r = contract.verify_contract()
        self.assertTrue(r["ok"])
        self.assertEqual(r["sdk_api_version"], "0.1.0")
        self.assertEqual(r["checks"], 18)  # 10 签名 + 6 dataclass + 2 集合

    def test_snapshot_is_literal_not_dynamic(self):
        # 冻结清单必须是字面值，不能引用 api.__all__，否则接口变了也不会被发现
        self.assertIsInstance(contract.CONTRACT_SNAPSHOT["api_all"], list)
        self.assertEqual(contract.CONTRACT_SNAPSHOT["api_all"], sorted(api.__all__))

    def test_payload_keys_frozen(self):
        keys = contract.CONTRACT_SNAPSHOT["payload_keys"]
        self.assertEqual(len(keys), 17)
        self.assertIn("ruleset_version", keys)   # v0.3 追加在末尾
        self.assertIn("disclaimer", keys)

    def test_signature_shapes_frozen(self):
        # 特别是 v0.4 复核修正过的 assess_eth 参数名与顺序
        eth = contract.CONTRACT_SNAPSHOT["signatures"]["assess_eth"]
        self.assertEqual([p[0] for p in eth],
                         ["has_balance", "recovered_pubkeys", "is_contract",
                          "offchain_sig_hint", "evidence_incomplete"])
        self.assertEqual([p[0] for p in contract.CONTRACT_SNAPSHOT["signatures"]["validate_address"]],
                         ["address", "chain", "strict"])


class TestDriftDetection(unittest.TestCase):
    def test_version_bump_without_snapshot_is_detected(self):
        with mock.patch.object(api, "SDK_API_VERSION", "0.2.0"):
            with self.assertRaises(SDKContractError) as ctx:
                contract.verify_contract()
        self.assertIn("SDK_API_VERSION", str(ctx.exception))
        self.assertIsInstance(ctx.exception, QRiskError)
        self.assertIsInstance(ctx.exception, ValueError)

    def test_extra_api_export_is_detected(self):
        with mock.patch.object(api, "__all__", list(api.__all__) + ["brand_new_fn"]):
            with self.assertRaises(SDKContractError) as ctx:
                contract.verify_contract()
        self.assertIn("brand_new_fn", str(ctx.exception))

    def test_payload_key_change_is_detected(self):
        with mock.patch("qrisk.contract.result_payload",
                        side_effect=lambda r: {"chain": "BTC", "new_field": 1}):
            with self.assertRaises(SDKContractError) as ctx:
                contract.verify_contract()
        self.assertIn("payload_keys", str(ctx.exception))

    def test_ruleset_check_is_independent_of_contract(self):
        from qrisk.ruleset import assert_ruleset_match
        with self.assertRaises(QRiskError):
            assert_ruleset_match({"ruleset_version": "0.0.0"})
        self.assertTrue(contract.verify_contract()["ok"])


class TestVersionsHelper(unittest.TestCase):
    def test_three_independent_versions(self):
        v = api.versions()
        self.assertEqual(v, {"software_version": "0.4.0",
                            "sdk_api_version": "0.1.0",
                            "ruleset_version": "0.3.1"})
        self.assertEqual(len(set(v.values())), 3)


if __name__ == "__main__":
    unittest.main()
