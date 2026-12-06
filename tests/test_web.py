"""本地 Web Demo 测试（不依赖真实网络：扫描器被替换为可控桩）。

覆盖：
- 页面与健康检查可用，自动文档关闭；
- 非法 / 空地址返回规范错误 JSON，且不消耗限流配额；
- 正常扫描字段完整，并与 CLI 的 --json 共用同一序列化结果；
- 最小间隔限流、上游失败降级、扫描总超时；
- 不使用持久化存储（仅进程内 MemoryCache）。
"""
from __future__ import annotations

import time
import unittest
from unittest import mock

from fastapi.testclient import TestClient

from qrisk.cache import MemoryCache
from qrisk.models import Exposure, RiskLevel, ScanResult
from qrisk.report import result_payload
from qrisk.web import create_app


def _sample_result(address: str = "1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo") -> ScanResult:
    return ScanResult(
        chain="BTC",
        address=address,
        address_type="p2pkh",
        risk=RiskLevel.HIGH,
        has_balance=True,
        balance_desc="1.5 BTC",
        exposures=[Exposure(txid="a" * 64, mechanism="p2pkh_input", detail="d", verified=True)],
        notes=["测试用判定依据"],
        tx_scanned=3,
        spent_count=1,
    )


class WebAppTest(unittest.TestCase):
    def _client(self, **kwargs) -> TestClient:
        kwargs.setdefault("min_interval", 0.0)
        return TestClient(create_app(**kwargs))

    # ---- 基础可用性 ----
    def test_index_and_static(self):
        c = self._client()
        r = c.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["content-type"])
        self.assertIn("免责声明", r.text)
        self.assertEqual(c.get("/static/style.css").status_code, 200)
        self.assertEqual(c.get("/static/app.js").status_code, 200)

    def test_healthz_declares_no_persistence(self):
        body = self._client().get("/healthz").json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["mode"], "local-demo")
        self.assertFalse(body["persistent_storage"])

    def test_auto_docs_disabled(self):
        c = self._client()
        self.assertEqual(c.get("/docs").status_code, 404)
        self.assertEqual(c.get("/openapi.json").status_code, 404)

    # ---- 地址校验 ----
    def test_invalid_address_returns_error_json(self):
        c = self._client()
        for addr in ("abc", "0x123", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNaX"):
            r = c.post("/scan", json={"address": addr})
            self.assertEqual(r.status_code, 400, addr)
            body = r.json()
            self.assertEqual(body["error"]["code"], "invalid_address")
            self.assertIn("hint", body["error"])
            self.assertNotIn("Traceback", r.text)

    def test_empty_address_rejected(self):
        c = self._client()
        r = c.post("/scan", json={"address": "   "})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "invalid_address")

    def test_invalid_address_does_not_consume_rate_limit(self):
        c = self._client(min_interval=10.0)
        self.assertEqual(c.post("/scan", json={"address": "abc"}).status_code, 400)
        # 紧接着的合法请求不应被限流（校验在限流之前完成）
        with mock.patch("qrisk.web.scan_address", return_value=_sample_result()):
            self.assertEqual(c.post("/scan", json={"address": _sample_result().address}).status_code, 200)

    # ---- 正常扫描与一致性 ----
    def test_scan_success_and_payload_matches_cli(self):
        sample = _sample_result()
        c = self._client()
        with mock.patch("qrisk.web.scan_address", return_value=sample):
            r = c.post("/scan", json={"address": sample.address})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["risk"], "HIGH")
        self.assertEqual(body["confidence"]["level"], "high")
        self.assertTrue(body["migration_tips"])
        self.assertIn("disclaimer", body)
        # 与 CLI 的 --json 共用 result_payload，字段必须完全一致
        self.assertEqual(body, result_payload(sample))

    def test_scan_passes_chain_and_limits(self):
        sample = _sample_result()
        c = self._client(timeout=7, max_tx=42)
        with mock.patch("qrisk.web.scan_address", return_value=sample) as m:
            c.post("/scan", json={"address": sample.address, "chain": "btc"})
        args, kwargs = m.call_args
        self.assertEqual(args[1], "btc")
        self.assertEqual(kwargs["timeout"], 7)
        self.assertEqual(kwargs["max_tx"], 42)

    # ---- 限流 ----
    def test_rate_limit_between_scans(self):
        sample = _sample_result()
        c = self._client(min_interval=5.0)
        with mock.patch("qrisk.web.scan_address", return_value=sample):
            self.assertEqual(c.post("/scan", json={"address": sample.address}).status_code, 200)
            r2 = c.post("/scan", json={"address": sample.address})
        self.assertEqual(r2.status_code, 429)
        self.assertEqual(r2.json()["error"]["code"], "rate_limited")
        self.assertIn("hint", r2.json()["error"])

    def test_rate_limit_allows_after_interval(self):
        sample = _sample_result()
        c = self._client(min_interval=0.2)
        with mock.patch("qrisk.web.scan_address", return_value=sample):
            self.assertEqual(c.post("/scan", json={"address": sample.address}).status_code, 200)
            time.sleep(0.25)
            self.assertEqual(c.post("/scan", json={"address": sample.address}).status_code, 200)

    # ---- 上游异常与超时 ----
    def test_upstream_failure_returns_502(self):
        c = self._client()
        with mock.patch("qrisk.web.scan_address", side_effect=RuntimeError("boom")):
            r = c.post("/scan", json={"address": _sample_result().address})
        self.assertEqual(r.status_code, 502)
        body = r.json()["error"]
        self.assertEqual(body["code"], "scan_failed")
        self.assertNotIn("boom", body["message"])  # 不泄露内部异常细节
        self.assertNotIn("Traceback", r.text)

    def test_total_timeout_returns_504(self):
        app = create_app(min_interval=0.0)
        app.state.total_timeout = 0.05
        c = TestClient(app)

        def slow(*_a, **_kw):
            time.sleep(0.4)
            return _sample_result()

        with mock.patch("qrisk.web.scan_address", side_effect=slow):
            r = c.post("/scan", json={"address": _sample_result().address})
        self.assertEqual(r.status_code, 504)
        self.assertEqual(r.json()["error"]["code"], "scan_timeout")

    # ---- 不持久化 ----
    def test_uses_in_memory_cache_only(self):
        app = create_app()
        self.assertIsInstance(app.state.cache, MemoryCache)
        # MemoryCache 没有任何落盘接口，这里额外确认没有 db/路径属性
        self.assertFalse(hasattr(app.state.cache, "db_path"))

    def test_gate_releases_after_failure(self):
        """扫描失败后必须释放单飞锁，否则服务会永久 429。"""
        c = self._client(min_interval=0.0)
        with mock.patch("qrisk.web.scan_address", side_effect=RuntimeError("x")):
            self.assertEqual(c.post("/scan", json={"address": _sample_result().address}).status_code, 502)
        with mock.patch("qrisk.web.scan_address", return_value=_sample_result()):
            self.assertEqual(c.post("/scan", json={"address": _sample_result().address}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
