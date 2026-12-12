"""配置模块测试（v0.3 任务 34）：解析、优先级、环境变量覆盖、非法配置友好报错。

不发起任何网络请求；临时配置文件用完即删。
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qrisk import btc, eth
from qrisk.cli import handle_config_command
from qrisk.config import (
    ConfigError,
    default_config,
    load_config,
    resolve_config_path,
)


def _write_toml(text: str) -> Path:
    f = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False, encoding="utf-8")
    f.write(text)
    f.close()
    return Path(f.name)


class ConfigDefaultsTest(unittest.TestCase):
    def test_defaults_match_v0_2_hardcoded_behaviour(self):
        cfg = default_config()
        self.assertEqual(cfg.esplora, [btc.DEFAULT_ESPLORA])
        self.assertEqual(cfg.evm_rpc, [eth.DEFAULT_RPC])
        self.assertEqual(cfg.blockchair, eth.DEFAULT_BLOCKCHAIR)
        self.assertEqual(cfg.timeout, 25)
        self.assertEqual(cfg.retries, 0)
        self.assertEqual(cfg.batch_workers, 2)
        self.assertEqual(cfg.batch_delay, 0.5)
        self.assertTrue(cfg.web_rate_limit_enabled)
        self.assertEqual(cfg.web_min_interval, 1.0)
        self.assertEqual((cfg.cache_ttl, cfg.cache_size), (300, 512))
        self.assertFalse(cfg.multi_source_enabled)
        self.assertEqual(set(cfg.origins.values()), {"default"})

    def test_no_config_no_env_keeps_defaults(self):
        cfg = load_config(path=None, env={})
        self.assertEqual(cfg.esplora, [btc.DEFAULT_ESPLORA])
        self.assertEqual(cfg.timeout, 25)
        self.assertEqual(cfg.config_file, "")


class ConfigFileTest(unittest.TestCase):
    def setUp(self):
        self.path = _write_toml(
            """
[sources]
esplora = ["https://a.example/api", "https://b.example/api"]
self_hosted_evm_rpc = ["http://127.0.0.1:8545"]
[network]
timeout = 9
retries = 2
[batch]
workers = 4
delay = 1.5
[web]
rate_limit_enabled = false
min_interval = 2.0
[features]
multi_source = true
"""
        )

    def tearDown(self):
        self.path.unlink(missing_ok=True)

    def test_file_values_applied_with_origin(self):
        cfg = load_config(path=self.path, env={})
        self.assertEqual(cfg.esplora, ["https://a.example/api", "https://b.example/api"])
        self.assertEqual(cfg.self_hosted_evm_rpc, ["http://127.0.0.1:8545"])
        self.assertEqual((cfg.timeout, cfg.retries), (9, 2))
        self.assertEqual((cfg.batch_workers, cfg.batch_delay), (4, 1.5))
        self.assertFalse(cfg.web_rate_limit_enabled)
        self.assertTrue(cfg.multi_source_enabled)
        self.assertEqual(cfg.origins["timeout"], "file")
        self.assertEqual(cfg.config_file, str(self.path))
        # 未出现的项仍是内置默认
        self.assertEqual(cfg.origins["blockchair"], "default")

    def test_env_overrides_file_and_defaults(self):
        env = {
            "QRISK_TIMEOUT": "12",
            "QRISK_ESPLORA": "https://env1.example/api,https://env2.example/api",
            "QRISK_MULTI_SOURCE": "false",
            "QRISK_BATCH_WORKERS": "3",
        }
        cfg = load_config(path=self.path, env=env)
        self.assertEqual(cfg.timeout, 12)
        self.assertEqual(cfg.origins["timeout"], "env")
        self.assertEqual(cfg.esplora, ["https://env1.example/api", "https://env2.example/api"])
        self.assertFalse(cfg.multi_source_enabled)  # env 覆盖文件里的 true
        self.assertEqual(cfg.batch_workers, 3)
        self.assertEqual(cfg.batch_delay, 1.5)  # 文件值保留

    def test_env_bool_and_numeric_parsing(self):
        cfg = load_config(path=None, env={
            "QRISK_WEB_RATE_LIMIT": "0",
            "QRISK_WEB_MIN_INTERVAL": "0.25",
            "QRISK_CACHE_TTL": "60",
        })
        self.assertFalse(cfg.web_rate_limit_enabled)
        self.assertEqual(cfg.web_min_interval, 0.25)
        self.assertEqual(cfg.cache_ttl, 60)

    def test_explicit_missing_path_is_error(self):
        with self.assertRaisesRegex(ConfigError, "配置文件不存在"):
            load_config(path=self.path.with_name("nope.toml"), env={})

    def test_malformed_toml_is_friendly_error(self):
        p = _write_toml("[network\ntimeout = ")
        try:
            with self.assertRaisesRegex(ConfigError, "读取配置文件"):
                load_config(path=p, env={})
        finally:
            p.unlink(missing_ok=True)


class ConfigValidationTest(unittest.TestCase):
    def test_invalid_timeout(self):
        with self.assertRaisesRegex(ConfigError, "timeout 应在 1-300"):
            load_config(path=None, env={"QRISK_TIMEOUT": "0"})

    def test_invalid_workers(self):
        with self.assertRaisesRegex(ConfigError, "workers 应在 1-16"):
            load_config(path=None, env={"QRISK_BATCH_WORKERS": "0"})

    def test_invalid_url(self):
        with self.assertRaisesRegex(ConfigError, "http:// 或 https://"):
            load_config(path=None, env={"QRISK_ESPLORA": "ftp://example.com"})

    def test_invalid_bool(self):
        with self.assertRaisesRegex(ConfigError, "true/false"):
            load_config(path=None, env={"QRISK_MULTI_SOURCE": "maybe"})

    def test_empty_esplora_list(self):
        with self.assertRaisesRegex(ConfigError, "至少要有一个"):
            load_config(path=None, env={"QRISK_ESPLORA": " , "})

    def test_unknown_env_var(self):
        with self.assertRaisesRegex(ConfigError, "未知环境变量"):
            load_config(path=None, env={"QRISK_TYPO": "1"})

    def test_unknown_toml_section_and_key(self):
        p = _write_toml("[typo]\nx = 1\n")
        try:
            with self.assertRaisesRegex(ConfigError, "未知小节"):
                load_config(path=p, env={})
        finally:
            p.unlink(missing_ok=True)
        p = _write_toml("[network]\ntimeuot = 3\n")
        try:
            with self.assertRaisesRegex(ConfigError, "未知配置项"):
                load_config(path=p, env={})
        finally:
            p.unlink(missing_ok=True)


class ConfigShowTest(unittest.TestCase):
    def test_show_json_and_text(self):
        p = _write_toml("[network]\ntimeout = 7\n")
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = handle_config_command(["show", "--config", str(p), "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(buf.getvalue())
            self.assertEqual(data["network"]["timeout"], 7)
            self.assertEqual(data["origins"]["timeout"], "file")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = handle_config_command(["show", "--config", str(p)])
            self.assertEqual(rc, 0)
            self.assertIn("[network]", buf.getvalue())
            self.assertIn("(file)", buf.getvalue())
        finally:
            p.unlink(missing_ok=True)

    def test_show_invalid_config_returns_2(self):
        buf_err = io.StringIO()
        with mock.patch.dict(os.environ, {"QRISK_TIMEOUT": "-1"}, clear=True):
            with contextlib.redirect_stderr(buf_err):
                rc = handle_config_command(["show"])
        self.assertEqual(rc, 2)
        self.assertIn("配置加载失败", buf_err.getvalue())

    def test_resolve_config_path_from_env(self):
        self.assertEqual(
            resolve_config_path(env={"QRISK_CONFIG": "/tmp/my.toml"}),
            Path("/tmp/my.toml"),
        )
        self.assertEqual(resolve_config_path("/tmp/a.toml", env={}), Path("/tmp/a.toml"))


if __name__ == "__main__":
    unittest.main()
