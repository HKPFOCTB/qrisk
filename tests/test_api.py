"""v0.4 S2：稳定 facade / core 纯函数层 / 统一异常体系。"""
from __future__ import annotations

import socket
import unittest
from unittest import mock

import qrisk
from qrisk import api, core
from qrisk.errors import QRiskError, SDKContractError
from qrisk.models import Exposure, RiskLevel, ScanResult


def _result() -> ScanResult:
    return ScanResult(
        chain="BTC", address="1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
        address_type="p2pkh", risk=RiskLevel.HIGH, has_balance=True,
        balance_desc="1 BTC",
        exposures=[Exposure(txid="a" * 64, mechanism="p2pkh_input",
                            detail="d", verified=True)],
        notes=["已校验公钥"], tx_scanned=1, spent_count=1,
    )


class TestVersions(unittest.TestCase):
    def test_three_versions_independent(self):
        self.assertEqual(qrisk.__version__, "0.4.0")
        self.assertEqual(api.SDK_API_VERSION, "0.1.0")
        self.assertEqual(api.RULESET_VERSION, "0.3.1")
        self.assertEqual(len({qrisk.__version__, api.SDK_API_VERSION,
                               api.RULESET_VERSION}), 3)

    def test_versions_helper(self):
        self.assertEqual(api.versions(), {
            "software_version": "0.4.0",
            "sdk_api_version": "0.1.0",
            "ruleset_version": "0.3.1",
        })

    def test_init_exports_sdk_version(self):
        self.assertEqual(qrisk.SDK_API_VERSION, "0.1.0")
        self.assertIn("SDK_API_VERSION", qrisk.__all__)
        self.assertIn("validate_address", qrisk.__all__)


class TestFacade(unittest.TestCase):
    def test_api_all_resolvable(self):
        for name in api.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(api, name))

    def test_core_all_resolvable(self):
        for name in core.__all__:
            with self.subTest(name=name):
                self.assertTrue(hasattr(core, name))

    def test_api_reexports_core_identity(self):
        self.assertIs(api.validate_address, core.validate_address)
        self.assertIs(api.result_payload, core.result_payload)
        self.assertIs(api.assess_btc, core.assess_btc)
        self.assertIs(api.assess_confidence, core.assess_confidence)
        self.assertIs(api.recommendations, core.recommendations)

    def test_same_payload_as_cli(self):
        from qrisk.report import result_payload
        self.assertEqual(api.result_payload(_result()), result_payload(_result()))


class TestErrorHierarchy(unittest.TestCase):
    def test_all_native_errors_caught_by_qrisk_error(self):
        from qrisk.config import ConfigError
        from qrisk.pcache import PersistentCacheError
        from qrisk.ruleset import RulesetMismatchError
        from qrisk.sources import DataSourceUnavailableError
        for cls in (core.InvalidAddressError,
                    ConfigError, RulesetMismatchError,
                    DataSourceUnavailableError, PersistentCacheError,
                    SDKContractError):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(issubclass(cls, QRiskError))
                with self.assertRaises(QRiskError):
                    raise cls("probe")

    def test_legacy_valueerror_compatibility(self):
        from qrisk.config import ConfigError
        from qrisk.ruleset import RulesetMismatchError
        from qrisk.sources import DataSourceUnavailableError
        self.assertTrue(issubclass(core.InvalidAddressError, ValueError))
        self.assertTrue(issubclass(ConfigError, ValueError))
        self.assertTrue(issubclass(RulesetMismatchError, ValueError))
        self.assertTrue(issubclass(DataSourceUnavailableError, RuntimeError))
        self.assertTrue(issubclass(SDKContractError, ValueError))

    def test_ruleset_mismatch_still_raises_legacy_type(self):
        with self.assertRaises(QRiskError):
            api.assert_ruleset_match({"ruleset_version": "0.0.0"})


class TestLegacyImportPaths(unittest.TestCase):
    def test_scan_still_exports_validation_symbols(self):
        from qrisk import scan
        self.assertIs(scan.InvalidAddressError, core.InvalidAddressError)
        self.assertIs(scan.detect_chain, core.detect_chain)
        self.assertIs(scan.resolve_chain, core.resolve_chain)
        self.assertEqual(scan.detect_chain("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"), "btc")

    def test_v0_3_modules_untouched(self):
        from qrisk import confidence, migration, report, risk, ruleset
        self.assertEqual(ruleset.RULESET_VERSION, "0.3.1")
        self.assertEqual(report.result_payload(_result())["ruleset_version"], "0.3.1")
        self.assertTrue(callable(risk.assess_btc) and callable(migration.recommendations))
        self.assertTrue(callable(confidence.assess))


class TestValidateAddress(unittest.TestCase):
    def test_valid_btc_legacy(self):
        info = api.validate_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
        self.assertTrue(info.valid)
        self.assertEqual(info.chain, "btc")
        self.assertEqual(info.address_type, "p2pkh")
        self.assertIsNone(info.witness_version)

    def test_valid_eth_has_no_guessed_type(self):
        info = api.validate_address("0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045")
        self.assertTrue(info.valid)
        self.assertEqual(info.chain, "eth")
        self.assertEqual(info.address_type, "")  # EOA/合约需在线数据，离线不猜

    def test_invalid_strict_raises(self):
        with self.assertRaises(core.InvalidAddressError):
            api.validate_address("not-an-address")
        with self.assertRaises(core.InvalidAddressError):
            api.validate_address("")

    def test_invalid_non_strict_returns_reason(self):
        info = api.validate_address("not-an-address", strict=False)
        self.assertFalse(info.valid)
        self.assertTrue(info.reason)
        self.assertEqual(info.chain, "")

    def test_explicit_chain_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            api.validate_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", chain="eth")


class TestCoreIsOffline(unittest.TestCase):
    def test_pure_layer_never_opens_socket(self):
        with mock.patch.object(socket, "socket", side_effect=AssertionError("network used")):
            api.validate_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
            api.assess_btc("p2pkh", True, [], evidence_incomplete=False)
            api.assess_confidence(_result())
            api.recommendations(_result())
            api.result_payload(_result())
            api.assert_ruleset_match(api.result_payload(_result()))


if __name__ == "__main__":
    unittest.main()
