"""批量扫描增强测试（v0.3 任务 36）：兼容、汇总统计、断点续扫、失败输出。

完全离线：`scan_one` 用桩替代，不发起任何链上请求。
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

from qrisk.batch import FIELDS, main, read_addresses, render_summary_md, summarize
from qrisk.ruleset import RULESET_VERSION

V0_2_FIELDS = [
    "address", "chain", "address_type", "risk", "risk_label", "has_balance",
    "balance_desc", "tx_scanned", "evidence_incomplete", "exposure_count",
    "exposure_txids", "notes", "confidence", "confidence_note",
    "migration_tips", "error",
]
ADDRS = [
    "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
    "1MVG5a32pzBR4r5dMd8mAucDo3vhFMtSvo",
    "0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045",
]


def _row(addr, risk="LOW", conf="high", chain="BTC", error=""):
    return {
        "address": addr, "chain": chain, "address_type": "p2pkh", "risk": risk,
        "risk_label": "低风险", "has_balance": True, "balance_desc": "0",
        "tx_scanned": 1, "evidence_incomplete": False, "exposure_count": 0,
        "exposure_txids": "", "notes": "", "confidence": conf,
        "confidence_note": "", "migration_tips": "", "error": error,
        "ruleset_version": RULESET_VERSION,
    }


class BatchCompatTest(unittest.TestCase):
    def test_csv_fields_unchanged_from_v0_2(self):
        # 任务 37 只在末尾追加 ruleset_version，原有 16 列保持不变
        self.assertEqual(FIELDS, V0_2_FIELDS + ["ruleset_version"])

    def test_read_addresses_column_detection(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "in.csv"
            p.write_text("address,note\naaa,1\nbbb,2\n", encoding="utf-8")
            self.assertEqual(read_addresses(p), ["aaa", "bbb"])
            p.write_text("first,second\nccc,x\n", encoding="utf-8")
            self.assertEqual(read_addresses(p), ["ccc"])


class SummaryTest(unittest.TestCase):
    def test_statistics_are_correct(self):
        rows = [
            _row("a", "HIGH", "high", "BTC"),
            _row("b", "LOW", "high", "BTC"),
            _row("c", "UNKNOWN", "unknown", "ETH"),
            _row("d", "MEDIUM", "medium", "ETH"),
            _row("e", "", "", "", error="RuntimeError: boom"),
        ]
        s = summarize(rows)
        self.assertEqual(s["total_rows"], 5)
        self.assertEqual(s["succeeded"], 4)
        self.assertEqual(s["errors"], 1)
        self.assertEqual(s["risk"], {"HIGH": 1, "MEDIUM": 1, "LOW": 1, "UNKNOWN": 1})
        self.assertEqual(s["confidence"], {"high": 2, "unknown": 1, "medium": 1})
        self.assertEqual(s["by_chain"], {"BTC": 2, "ETH": 2})
        self.assertEqual(s["exposure_rate"], "25.0%")
        self.assertIn("不代表全网暴露率", s["note"])

    def test_empty_batch_does_not_crash(self):
        s = summarize([])
        self.assertEqual(s["exposure_rate"], "n/a")
        self.assertEqual(s["succeeded"], 0)

    def test_markdown_report_has_disclaimer(self):
        text = render_summary_md(summarize([_row("a", "HIGH")]))
        self.assertIn("风险等级分布", text)
        self.assertIn("免责声明", text)
        self.assertIn("本批次样本", text)


class BatchRunTest(unittest.TestCase):
    def _input(self, d: str) -> Path:
        p = Path(d) / "in.csv"
        p.write_text("address\n" + "\n".join(ADDRS) + "\n", encoding="utf-8")
        return p

    def _stub(self, rows_by_addr):
        return lambda address, cache, args, rate_lock, pace, pool: rows_by_addr[address]

    def test_resume_skips_completed_addresses(self):
        with tempfile.TemporaryDirectory() as d:
            inp = self._input(d)
            out, state = Path(d) / "out.csv", Path(d) / "state.json"
            state.write_text(json.dumps({"version": 1, "done": [ADDRS[0]], "failed": []}),
                             encoding="utf-8")
            rows = {a: _row(a) for a in ADDRS}
            calls = []

            def stub(address, cache, args, rate_lock, pace, pool):
                calls.append(address)
                return rows[address]

            with mock.patch("qrisk.batch.scan_one", side_effect=stub), \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = main([str(inp), "-o", str(out), "--state", str(state), "--resume"])
            self.assertEqual(rc, 0)
            self.assertEqual(sorted(calls), sorted(ADDRS[1:]))
            with out.open(newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.assertEqual(reader.fieldnames, V0_2_FIELDS + ["ruleset_version"])
                self.assertEqual(len(list(reader)), 2)
            saved = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(len(saved["done"]), 3)

    def test_summary_and_failed_csv_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            inp = self._input(d)
            out = Path(d) / "out.csv"
            summary, summary_md, failed = (Path(d) / "s.json", Path(d) / "s.md",
                                           Path(d) / "failed.csv")
            rows = {ADDRS[0]: _row(ADDRS[0], "HIGH"),
                    ADDRS[1]: _row(ADDRS[1], "LOW"),
                    ADDRS[2]: _row(ADDRS[2], error="RuntimeError: boom")}
            with mock.patch("qrisk.batch.scan_one", side_effect=self._stub(rows)), \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = main([str(inp), "-o", str(out),
                           "--summary", str(summary), "--summary-md", str(summary_md),
                           "--failed-csv", str(failed)])
            self.assertEqual(rc, 0)
            data = json.loads(summary.read_text(encoding="utf-8"))
            self.assertEqual(data["risk"]["HIGH"], 1)
            self.assertEqual(data["errors"], 1)
            self.assertIn("免责声明", summary_md.read_text(encoding="utf-8"))
            with failed.open(newline="", encoding="utf-8") as f:
                lines = list(csv.DictReader(f))
            self.assertEqual(lines[0]["address"], ADDRS[2])
            self.assertIn("RuntimeError", lines[0]["error"])

    def test_config_defaults_applied(self):
        with tempfile.TemporaryDirectory() as d:
            inp = self._input(d)
            seen = {}

            def stub(address, cache, args, rate_lock, pace, pool):
                seen["workers"] = args.workers
                seen["delay"] = args.delay
                seen["timeout"] = args.timeout
                return _row(address)

            env = {"QRISK_BATCH_WORKERS": "3", "QRISK_BATCH_DELAY": "0.1",
                   "QRISK_TIMEOUT": "7"}
            with mock.patch.dict("os.environ", env), \
                 mock.patch("qrisk.batch.scan_one", side_effect=stub), \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = main([str(inp), "-o", str(Path(d) / "out.csv")])
            self.assertEqual(rc, 0)
            self.assertEqual(seen, {"workers": 3, "delay": 0.1, "timeout": 7})

    def test_resume_with_all_done_writes_headerless_append(self):
        with tempfile.TemporaryDirectory() as d:
            inp = self._input(d)
            out, state = Path(d) / "out.csv", Path(d) / "state.json"
            out.write_text("address,error\n" + ADDRS[0] + ",\n", encoding="utf-8")
            state.write_text(json.dumps({"version": 1, "done": ADDRS, "failed": []}),
                             encoding="utf-8")
            with mock.patch("qrisk.batch.scan_one") as m, \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = main([str(inp), "-o", str(out), "--state", str(state), "--resume"])
            self.assertEqual(rc, 0)
            m.assert_not_called()
            self.assertEqual(out.read_text(encoding="utf-8"),
                             "address,error\n" + ADDRS[0] + ",\n")


class BatchSubcommandTest(unittest.TestCase):
    def test_qrisk_batch_dispatches(self):
        from qrisk.cli import main as cli_main
        with mock.patch("sys.argv", ["qrisk", "batch", "--version"]):
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                with self.assertRaises(SystemExit) as ctx:
                    cli_main()
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("qrisk batch", buf.getvalue())

    def test_legacy_script_entrypoint(self):
        import subprocess
        r = subprocess.run(
            ["python3", "scripts/batch_scan.py", "--version"],
            capture_output=True, text=True, cwd=str(Path(__file__).resolve().parent.parent),
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn("qrisk batch", r.stdout)


if __name__ == "__main__":
    unittest.main()
