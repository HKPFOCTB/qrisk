"""结构化日志测试（v0.3 任务 38）：级别、结构、独立可控、Web 异常观测。"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from qrisk import slog
from qrisk.models import RiskLevel, ScanResult
from qrisk.web import create_app


class SlogTest(unittest.TestCase):
    def tearDown(self):
        slog.configure()  # 恢复默认：不打印、不落盘

    def test_level_filtering(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            slog.configure(level="info", path=p)
            slog.debug("cache_hit", source="https://a.example")
            slog.warning("upstream_request_failed", address="addr1",
                         source="https://a.example", error="timeout")
            lines = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(lines), 1)
            self.assertEqual(lines[0]["level"], "warning")

    def test_record_structure_has_address_and_source(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            slog.configure(level="debug", path=p)
            slog.error("web_scan_failed", address="0xabc", source="https://rpc.example",
                       error="RuntimeError: boom")
            rec = json.loads(p.read_text(encoding="utf-8").strip())
            self.assertEqual(set(["ts", "level", "event", "address", "source", "error"]),
                             set(rec))
            self.assertEqual(rec["event"], "web_scan_failed")
            self.assertEqual(rec["address"], "0xabc")
            self.assertEqual(rec["source"], "https://rpc.example")

    def test_console_switch_and_default_silence(self):
        buf = io.StringIO()
        slog.configure(level="info")
        with contextlib.redirect_stderr(buf):
            slog.info("nothing")
        self.assertEqual(buf.getvalue(), "")  # 默认不打印

        slog.configure(level="debug", console=True)
        with contextlib.redirect_stderr(buf):
            slog.debug("cache_hit", source="https://a.example")
        self.assertIn('"event": "cache_hit"', buf.getvalue())

    def test_normal_cli_scan_emits_no_extra_terminal_output(self):
        from qrisk.cli import main as cli_main
        ok = ScanResult(chain="BTC", address="1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
                        address_type="p2pkh", risk=RiskLevel.LOW, has_balance=False,
                        balance_desc="0 sat", notes=["仅哈希承诺"])
        buf_err = io.StringIO()
        with mock.patch("sys.argv", ["qrisk", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa", "--json"]), \
             mock.patch("qrisk.cli.scan_address", return_value=ok), \
             contextlib.redirect_stderr(buf_err), \
             contextlib.redirect_stdout(io.StringIO()):
            rc = cli_main()
        self.assertEqual(rc, 0)
        self.assertEqual(buf_err.getvalue(), "")

    def test_log_file_receives_validation_failure(self):
        from qrisk.cli import main as cli_main
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            with mock.patch("sys.argv", ["qrisk", "not-an-address", "--log-file", str(p)]), \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = cli_main()
            self.assertEqual(rc, 2)
            rec = json.loads(p.read_text(encoding="utf-8").strip())
            self.assertEqual(rec["event"], "address_validation_failed")
            self.assertEqual(rec["address"], "not-an-address")


class WebObservabilityTest(unittest.TestCase):
    def tearDown(self):
        slog.configure()

    def test_web_internal_exception_logged_but_frontend_gets_uniform_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "log.jsonl"
            slog.configure(level="info", path=p)
            client = TestClient(create_app(min_interval=0.0))
            with mock.patch("qrisk.web.scan_address", side_effect=RuntimeError("boom")):
                r = client.post("/scan", json={"address": "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"})
            self.assertEqual(r.status_code, 502)
            self.assertEqual(set(r.json()), {"error"})
            self.assertEqual(r.json()["error"]["code"], "scan_failed")
            self.assertNotIn("Traceback", r.text)
            rec = json.loads(p.read_text(encoding="utf-8").strip())
            self.assertEqual(rec["event"], "web_scan_failed")


if __name__ == "__main__":
    unittest.main()
