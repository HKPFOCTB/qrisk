"""v0.4 S4：审计包结构、哈希口径与校验。"""
from __future__ import annotations

import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from qrisk import auditpack
from qrisk.api import versions
from qrisk.core import DISCLAIMER
from qrisk.models import Exposure, RiskLevel, ScanResult
from qrisk.report import result_payload


def _result() -> ScanResult:
    return ScanResult(
        chain="BTC", address="1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
        address_type="p2pkh", risk=RiskLevel.HIGH, has_balance=True,
        balance_desc="1 BTC",
        exposures=[
            Exposure(txid="a" * 64, mechanism="p2pkh_input", detail="d",
                     pubkey_hex="02" + "ab" * 32, verified=True),
            Exposure(txid="b" * 64, mechanism="p2tr_keypath", detail="d2",
                     verified=False),
        ],
        notes=["已校验公钥"], tx_scanned=2, spent_count=1,
    )


class TestHashSpec(unittest.TestCase):
    def test_canonical_result_ignores_scanned_at(self):
        p = result_payload(_result())
        q = dict(p, scanned_at="1999-01-01T00:00:00+00:00")
        self.assertEqual(auditpack.canonical_result(p), auditpack.canonical_result(q))
        self.assertEqual(auditpack.result_hash(p), auditpack.result_hash(q))

    def test_result_hash_is_sha256_hex(self):
        rh = auditpack.result_hash(result_payload(_result()))
        self.assertEqual(len(rh), 64)
        self.assertEqual(rh, hashlib.sha256(
            auditpack.canonical_result(result_payload(_result()))).hexdigest())

    def test_conclusion_change_changes_hash(self):
        p = result_payload(_result())
        self.assertNotEqual(auditpack.result_hash(p),
                            auditpack.result_hash(dict(p, risk="LOW")))


class TestPackContents(unittest.TestCase):
    def _build(self, d):
        return auditpack.build_audit_pack(
            _result(), str(Path(d) / "pack.zip"),
            params={"timeout": 2},
            sources={"mode": "single_source", "endpoints": [],
                     "disagreements": ["[数据源分歧] 示例"]},
        )

    def test_six_file_groups_and_disclaimer(self):
        with tempfile.TemporaryDirectory() as d:
            info = self._build(d)
            with zipfile.ZipFile(info["path"]) as zf:
                names = zf.namelist()
                for needed in ("manifest.json", "result.json", "sources.json",
                               "HASHES.sha256", "README.txt", "evidence/index.json",
                               "evidence/0001.json", "evidence/0002.json"):
                    self.assertIn(needed, names)
                man = json.loads(zf.read("manifest.json"))
                readme = zf.read("README.txt").decode("utf-8")
                self.assertIn(DISCLAIMER[:20], readme)
                self.assertIn("不承诺", readme)
                self.assertIn("免责声明", man["disclaimer"])
                self.assertEqual(man["format"], auditpack.FORMAT)
                self.assertEqual(man["format_version"], "1")
                self.assertEqual(man["evidence_count"], 2)
                for k, v in versions().items():
                    self.assertEqual(man[k], v)
                stored = json.loads(zf.read("result.json"))
                self.assertEqual(stored["risk"], "HIGH")
                self.assertEqual(stored["ruleset_version"], man["ruleset_version"])
                self.assertIn("disclaimer", stored)
                self.assertIn("[数据源分歧] 示例",
                               json.loads(zf.read("sources.json"))["disagreements"])
            self.assertEqual(info["result_hash"], man["result_hash"])

    def test_evidence_fields(self):
        with tempfile.TemporaryDirectory() as d:
            info = self._build(d)
            with zipfile.ZipFile(info["path"]) as zf:
                e = json.loads(zf.read("evidence/0001.json"))
                self.assertEqual(e["txid"], "a" * 64)
                self.assertEqual(e["mechanism"], "p2pkh_input")
                self.assertTrue(e["verified"])
                self.assertIn("pubkey_hex", e)
                idx = json.loads(zf.read("evidence/index.json"))
                self.assertEqual(idx["count"], 2)
                self.assertEqual(idx["tx_scanned"], 2)

    def test_verify_passes(self):
        with tempfile.TemporaryDirectory() as d:
            info = self._build(d)
            v = auditpack.verify_audit_pack(info["path"])
            self.assertTrue(v["ok"])
            self.assertEqual(v["result_hash"], info["result_hash"])
            self.assertEqual(v["pack_hash"], info["pack_hash"])
            self.assertTrue(v["ruleset_match"])
            self.assertEqual(v["versions"], versions())

    def test_hash_line_format_covers_every_member(self):
        with tempfile.TemporaryDirectory() as d:
            info = self._build(d)
            with zipfile.ZipFile(info["path"]) as zf:
                lines = [l.split() for l in zf.read("HASHES.sha256").decode().splitlines()
                         if l.strip() and not l.startswith("#")]
            self.assertEqual([l[0] for l in lines[:2]], ["result_hash", "pack_hash"])
            listed = {l[1] for l in lines[2:]}
            self.assertEqual(listed, set(zf.namelist()) - {"HASHES.sha256"})

    def test_tampered_file_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            info = self._build(d)
            p = Path(info["path"])
            with zipfile.ZipFile(p) as zf:
                data = {n: zf.read(n) for n in zf.namelist()}
            data["result.json"] = data["result.json"].replace(b'"HIGH"', b'"LOW  "')
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
                for n, b in data.items():
                    zf.writestr(n, b)
            with self.assertRaises(ValueError) as ctx:
                auditpack.verify_audit_pack(p)
            self.assertIn("哈希不匹配", str(ctx.exception))

    def test_stable_result_hash_across_two_builds(self):
        with tempfile.TemporaryDirectory() as d:
            a = self._build(d)
            p = Path(a["path"]); p.rename(p.with_name("a.zip"))
            b = auditpack.build_audit_pack(_result(), str(Path(d) / "b.zip"))
        self.assertEqual(a["result_hash"], b["result_hash"])


class TestCliFlag(unittest.TestCase):
    def test_flag_present_and_default_off(self):
        from qrisk.cli import build_parser
        p = build_parser()
        a = p.parse_args(["1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa"])
        self.assertEqual(a.audit_pack, "")

    def test_cli_generates_pack_and_json_stdout_stays_pure(self):
        """回归：保存提示走 stderr，--json --audit-pack 的 stdout 仍是纯 JSON。"""
        from qrisk.cli import main
        with tempfile.TemporaryDirectory() as d:
            dest = str(Path(d) / "cli.zip")
            argv = ["qrisk", "1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa",
                    "--json", "--audit-pack", dest, "--timeout", "2"]
            buf = io.StringIO()
            with mock.patch("sys.argv", argv), \
                 mock.patch("qrisk.cli.load_config") as cfg, \
                 mock.patch("qrisk.cli.scan_address", return_value=_result()), \
                 contextlib_redirect(buf):
                cfg.return_value = _fake_cfg()
                rc = main()
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["risk"], "HIGH")
            self.assertTrue(auditpack.verify_audit_pack(dest)["ok"])


def contextlib_redirect():
    import contextlib
    return contextlib.redirect_stdout(io.StringIO())


def _fake_cfg():
    from qrisk.config import default_config
    c = default_config()
    return c


if __name__ == "__main__":
    unittest.main()
