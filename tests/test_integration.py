"""集成测试（v0.3 任务 40）：多数据源切换 + 批量续扫端到端冒烟。

全程离线：上游请求与扫描器用桩替换，不触达任何公共节点。
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qrisk.batch import FIELDS, main as batch_main
from qrisk.cache import MemoryCache
from qrisk.confidence import assess as assess_confidence
from qrisk.config import DEFAULT_ESPLORA, default_config
from qrisk.models import Exposure, RiskLevel, ScanResult
from qrisk.scan import scan_address
from qrisk.sources import DataSourceUnavailableError, EndpointPool
from qrisk.ruleset import RULESET_VERSION

ADDR = "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"
ADDRS = [ADDR, "1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo",
         "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045"]


def _high() -> ScanResult:
    return ScanResult(
        chain="BTC", address=ADDR, address_type="p2pkh", risk=RiskLevel.HIGH,
        has_balance=True, balance_desc="1 BTC",
        exposures=[Exposure(txid="a" * 64, mechanism="p2pkh_input",
                            detail="d", verified=True)],
        notes=["已校验公钥"], tx_scanned=1, spent_count=1,
    )


def _unknown() -> ScanResult:
    return ScanResult(
        chain="BTC", address=ADDR, address_type="p2pkh", risk=RiskLevel.UNKNOWN,
        has_balance=None, balance_desc="未能获取", notes=["数据获取失败"],
        evidence_incomplete=True,
    )


def _cfg(**kw):
    cfg = default_config()
    for k, v in kw.items():
        setattr(cfg, k, v)
    return cfg


def _row(addr):
    return {"address": addr, "chain": "BTC", "address_type": "p2pkh",
            "risk": "LOW", "risk_label": "低风险", "has_balance": False,
            "balance_desc": "0 sat", "tx_scanned": 1,
            "evidence_incomplete": False, "exposure_count": 0,
            "exposure_txids": "", "notes": "", "confidence": "high",
            "confidence_note": "", "migration_tips": "", "error": "",
            "ruleset_version": RULESET_VERSION}


class MultiSourceIntegrationTest(unittest.TestCase):
    def _pool(self):
        cfg = _cfg(esplora=[DEFAULT_ESPLORA, "https://mirror.example/api"],
                   multi_source_enabled=True)
        return EndpointPool(cfg, cache=MemoryCache())

    def test_failover_crosscheck_and_all_down(self):
        pool = self._pool()
        # ① 主源宕机 → 自动切备选
        with mock.patch.object(pool, "probe_all"), \
             mock.patch("qrisk.sources.cross_check", return_value=[]), \
             mock.patch("qrisk.scan.scan_btc", side_effect=[_unknown(), _high()]) as m:
            result = scan_address(ADDR, pool=pool, cache=MemoryCache())
        self.assertEqual(result.risk, RiskLevel.HIGH)
        self.assertEqual(m.call_args_list[-1].kwargs["esplora"],
                         "https://mirror.example/api")

        # ② 事实一致时风险等级与置信等级都不变（不改动判定内核）
        pool2 = self._pool()
        clean = _high()
        with mock.patch.object(pool2, "probe_all"), \
             mock.patch("qrisk.sources.cross_check", return_value=[]), \
             mock.patch("qrisk.scan.scan_btc", return_value=clean):
            got = scan_address(ADDR, pool=pool2, cache=MemoryCache())
        self.assertEqual(got.risk, clean.risk)
        self.assertEqual(assess_confidence(got).level, assess_confidence(clean).level)

        # ③ 全部候选不可用 → 明确错误，不输出虚假结论
        pool3 = self._pool()
        with mock.patch.object(pool3, "probe_all"), \
             mock.patch("qrisk.scan.scan_btc", return_value=_unknown()):
            with self.assertRaisesRegex(DataSourceUnavailableError, "不输出风险结论"):
                scan_address(ADDR, pool=pool3, cache=MemoryCache())


class BatchResumeIntegrationTest(unittest.TestCase):
    def test_interrupt_then_resume_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            inp = Path(d) / "in.csv"
            inp.write_text("address\n" + "\n".join(ADDRS) + "\n", encoding="utf-8")
            out, state = Path(d) / "out.csv", Path(d) / "state.json"
            summary, failed = Path(d) / "s.json", Path(d) / "failed.csv"
            base = [str(inp), "-o", str(out), "--state", str(state),
                    "--workers", "1", "--delay", "0"]

            # ① 首轮跑到第 3 个地址时「中断」
            def interrupted(address, cache, args, rate_lock, pace, pool):
                if address == ADDRS[2]:
                    raise KeyboardInterrupt("模拟中断")
                return _row(address)

            with mock.patch("qrisk.batch.scan_one", side_effect=interrupted), \
                 contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(KeyboardInterrupt):
                    batch_main(base)
            saved = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(saved["done"], ADDRS[:2])

            # ② --resume 只扫剩余 1 个，并产出汇总 / 失败文件
            with mock.patch("qrisk.batch.scan_one", side_effect=lambda a, c, ar, rl, p, po: _row(a)) as m, \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = batch_main(base + ["--resume", "--summary", str(summary),
                                       "--failed-csv", str(failed)])
            self.assertEqual(rc, 0)
            self.assertEqual(m.call_count, 1)
            self.assertEqual([c.args[0] for c in m.call_args_list], [ADDRS[2]])
            with out.open(newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, FIELDS)
                self.assertEqual(len(list(reader)), 1)
            self.assertEqual(json.loads(summary.read_text())["succeeded"], 1)
            self.assertEqual(len(list(csv.DictReader(failed.open()))), 0)

            # ③ 再 resume：无待扫地址，CSV 追加 0 行且不重复表头
            before = out.read_text(encoding="utf-8")
            with mock.patch("qrisk.batch.scan_one") as m2, \
                 contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(batch_main(base + ["--resume"]), 0)
            m2.assert_not_called()
            self.assertEqual(out.read_text(encoding="utf-8"), before)
            self.assertEqual(len(json.loads(state.read_text())["done"]), 3)


if __name__ == "__main__":
    unittest.main()
