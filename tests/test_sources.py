"""数据源层测试（v0.3 任务 35）：打分、健康探测、熔断切换、交叉比对、降级报错。

全部用桩替代网络，不发起真实请求。
"""
from __future__ import annotations

import unittest
from unittest import mock

from qrisk.cache import MemoryCache
from qrisk.config import DEFAULT_ESPLORA, DEFAULT_EVM_RPC, default_config
from qrisk.confidence import assess as assess_confidence
from qrisk.models import Exposure, RiskLevel, ScanResult
from qrisk.scan import scan_address
from qrisk.sources import (
    TIER_OFFICIAL,
    TIER_PUBLIC,
    TIER_SELF_HOSTED,
    DataSourceUnavailableError,
    EndpointPool,
    EsploraSource,
    cross_check,
)

ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"


def _cfg(**kwargs):
    cfg = default_config()
    for k, v in kwargs.items():
        setattr(cfg, k, v)
    return cfg


def _high_result() -> ScanResult:
    return ScanResult(
        chain="BTC", address=ADDR, address_type="p2pkh", risk=RiskLevel.HIGH,
        has_balance=True, balance_desc="1 BTC",
        exposures=[Exposure(txid="a" * 64, mechanism="p2pkh_input", detail="d", verified=True)],
        notes=["已校验公钥"], tx_scanned=1, spent_count=1,
    )


def _unknown_result() -> ScanResult:
    return ScanResult(
        chain="BTC", address=ADDR, address_type="p2pkh", risk=RiskLevel.UNKNOWN,
        has_balance=None, balance_desc="未能获取", notes=["数据获取失败"],
        evidence_incomplete=True,
    )


class EndpointPoolTest(unittest.TestCase):
    def test_scoring_self_hosted_over_official_over_public(self):
        cfg = _cfg(
            esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
            self_hosted_esplora=["http://127.0.0.1:3000"],
            evm_rpc=[DEFAULT_EVM_RPC],
            multi_source_enabled=True,
        )
        pool = EndpointPool(cfg, cache=MemoryCache())
        tiers = [s.endpoint.tier for s in pool.candidates("esplora")]
        self.assertEqual(tiers, [TIER_SELF_HOSTED, TIER_OFFICIAL, TIER_PUBLIC])
        self.assertEqual(pool.candidates("esplora")[0].url, "http://127.0.0.1:3000")
        self.assertTrue(pool.enabled)

    def test_default_config_pool_disabled(self):
        pool = EndpointPool(default_config(), cache=MemoryCache())
        self.assertFalse(pool.enabled)

    def test_probe_all_records_alive(self):
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        # 所有类型的 probe 都替换成桩，测试完全离线
        with mock.patch.object(EsploraSource, "probe", side_effect=[True, False]), \
             mock.patch("qrisk.sources.EvmRpcSource.probe", return_value=False), \
             mock.patch("qrisk.sources.BlockchairSource.probe", return_value=False):
            status = pool.probe_all(5)
        self.assertTrue(status["esplora:official"])
        self.assertFalse(status["esplora:public"])
        self.assertEqual(pool.candidates("esplora")[0].endpoint.alive, True)

    def test_failure_threshold_trips_circuit_breaker(self):
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        first, second = pool.candidates("esplora")
        pool.mark_failure(first, "模拟超时")
        self.assertEqual(len(pool.candidates("esplora")), 2)
        pool.mark_failure(first, "模拟超时")
        self.assertEqual([s.url for s in pool.candidates("esplora")], [second.url])
        pool.mark_success(first)
        self.assertEqual(len(pool.candidates("esplora")), 2)


class ScanWithPoolTest(unittest.TestCase):
    def _pool(self, **kwargs):
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True, **kwargs)
        return EndpointPool(cfg, cache=MemoryCache())

    def test_single_node_down_switches_to_backup(self):
        pool = self._pool()
        with mock.patch.object(pool, "probe_all"), \
             mock.patch("qrisk.sources.cross_check", return_value=[]), \
             mock.patch("qrisk.scan.scan_btc", side_effect=[_unknown_result(), _high_result()]) as m:
            result = scan_address(ADDR, pool=pool, cache=MemoryCache())
        self.assertEqual(result.risk, RiskLevel.HIGH)
        self.assertEqual(m.call_count, 2)
        self.assertEqual(m.call_args_list[1].kwargs["esplora"], "https://mirror.example/api")
        self.assertFalse(result.source_disagreements)

    def test_all_sources_down_raises_clear_error(self):
        pool = self._pool()
        with mock.patch.object(pool, "probe_all"), \
             mock.patch("qrisk.scan.scan_btc", return_value=_unknown_result()):
            with self.assertRaisesRegex(DataSourceUnavailableError, "不输出风险结论"):
                scan_address(ADDR, pool=pool, cache=MemoryCache())

    def test_default_single_source_path_unchanged_when_pool_disabled(self):
        pool = EndpointPool(default_config(), cache=MemoryCache())  # enabled=False
        with mock.patch("qrisk.scan.scan_btc", return_value=_high_result()) as m:
            result = scan_address(ADDR, pool=pool, cache=MemoryCache())
        self.assertEqual(result.risk, RiskLevel.HIGH)
        self.assertEqual(m.call_args.kwargs["esplora"], DEFAULT_ESPLORA)

    def test_self_hosted_endpoint_selected_first(self):
        cfg = _cfg(esplora=[DEFAULT_ESPLORA], self_hosted_esplora=["http://127.0.0.1:3000"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        with mock.patch.object(pool, "probe_all"), \
             mock.patch("qrisk.sources.cross_check", return_value=[]), \
             mock.patch("qrisk.scan.scan_btc", return_value=_high_result()) as m:
            scan_address(ADDR, pool=pool, cache=MemoryCache())
        self.assertEqual(m.call_args.kwargs["esplora"], "http://127.0.0.1:3000")


class CrossCheckTest(unittest.TestCase):
    def test_disagreement_lands_in_confidence_note_not_risk(self):
        result = _high_result()
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        note = "[数据源分歧] 当前余额 > 0：主源 True，备选 False；已保留主源判定"
        with mock.patch("qrisk.sources.cross_check", return_value=[note]), \
             mock.patch.object(pool, "probe_all"), \
             mock.patch("qrisk.scan.scan_btc", return_value=_high_result()):
            got = scan_address(ADDR, pool=pool, cache=MemoryCache())
        self.assertEqual(got.risk, RiskLevel.HIGH)  # 风险等级不被覆盖
        conf = assess_confidence(got)
        self.assertIn("数据源分歧", conf.summary)      # confidence_note 带不一致来源
        self.assertIn(note, conf.uncertainty_sources)
        self.assertEqual(conf.level, "high")          # 置信等级也不变

    def test_cross_check_detects_balance_conflict(self):
        result = _high_result()
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        with mock.patch.object(EsploraSource, "key_facts",
                               return_value={"has_balance": False,
                                             "pubkey_likely_exposed": True,
                                             "spent_count": 1}):
            notes = cross_check(result, pool, ADDR, "btc", timeout=5,
                                cache=MemoryCache(), exclude_url=DEFAULT_ESPLORA)
        self.assertEqual(len(notes), 1)
        self.assertIn("当前余额 > 0", notes[0])
        self.assertIn("不覆盖风险等级", notes[0])

    def test_facts_consistent_produces_no_disagreement(self):
        result = _high_result()
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        pool = EndpointPool(cfg, cache=MemoryCache())
        with mock.patch.object(EsploraSource, "key_facts",
                               return_value={"has_balance": True,
                                             "pubkey_likely_exposed": True,
                                             "spent_count": 1}):
            notes = cross_check(result, pool, ADDR, "btc", timeout=5,
                                cache=MemoryCache(), exclude_url=DEFAULT_ESPLORA)
        self.assertEqual(notes, [])
        self.assertEqual(assess_confidence(result).level, "high")


if __name__ == "__main__":
    unittest.main()
