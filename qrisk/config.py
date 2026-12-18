"""配置模块（v0.3 任务 34）：把硬编码参数外移为可配置值。

加载优先级（后者覆盖前者）：**内置默认值 → ./qrisk.toml → 环境变量 QRISK_***。

设计边界（对应前置约定）：
- 不指定任何配置时，默认值与 v0.2 的硬编码行为**完全一致**，回归不受影响；
- 外部数据源列表、自建节点、多源交叉校验均为**显式开关**：默认只用原有公共端点，
  多源功能默认关闭，启用后会在文档中提示公共节点抖动与数据分歧风险；
- 持久化参数只在此登记，是否落盘仍由调用方显式开关（--persist-cache / --state）；
- 本模块只做「解析 + 校验」，不发起任何网络请求，不接触私钥。

TOML 结构见 README 的「配置文件」章节与 `qrisk.toml.example`。
"""
from __future__ import annotations

from .errors import QRiskError

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

ENV_PREFIX = "QRISK_"
DEFAULT_FILENAME = "qrisk.toml"

# 与 btc.DEFAULT_ESPLORA / eth.DEFAULT_RPC / eth.DEFAULT_BLOCKCHAIR 保持一致
DEFAULT_ESPLORA = "https://blockstream.info/api"
DEFAULT_EVM_RPC = "https://ethereum-rpc.publicnode.com"
DEFAULT_BLOCKCHAIR = "https://api.blockchair.com/ethereum/transactions"

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


class ConfigError(QRiskError, ValueError):
    """配置非法：面向使用者的友好错误（CLI 会转成退出码 2）。"""


@dataclass
class Config:
    """当前生效配置。`origins` 记录每个字段来自 default / file / env。"""

    # 数据源
    esplora: list[str] = field(default_factory=lambda: [DEFAULT_ESPLORA])
    evm_rpc: list[str] = field(default_factory=lambda: [DEFAULT_EVM_RPC])
    blockchair: str = DEFAULT_BLOCKCHAIR
    self_hosted_esplora: list[str] = field(default_factory=list)
    self_hosted_evm_rpc: list[str] = field(default_factory=list)
    bitcoin_rpc: str = ""
    # 网络
    timeout: int = 25
    retries: int = 0
    # 批量
    batch_workers: int = 2
    batch_delay: float = 0.5
    # Web
    web_rate_limit_enabled: bool = True
    web_min_interval: float = 1.0
    # 缓存（仅参数；是否持久化由调用方决定）
    cache_ttl: int = 300
    cache_size: int = 512
    # 显式开关
    multi_source_enabled: bool = False
    # 元信息
    config_file: str = ""
    origins: dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> dict:
        """用于 `qrisk config show`：分组展示 + 来源标注。"""
        return {
            "config_file": self.config_file or "(未加载，使用内置默认)",
            "sources": {
                "esplora": self.esplora,
                "evm_rpc": self.evm_rpc,
                "blockchair": self.blockchair,
                "self_hosted_esplora": self.self_hosted_esplora,
                "self_hosted_evm_rpc": self.self_hosted_evm_rpc,
                "bitcoin_rpc": self.bitcoin_rpc or "(未配置)",
            },
            "network": {"timeout": self.timeout, "retries": self.retries},
            "batch": {"workers": self.batch_workers, "delay": self.batch_delay},
            "web": {
                "rate_limit_enabled": self.web_rate_limit_enabled,
                "min_interval": self.web_min_interval,
            },
            "cache": {"ttl": self.cache_ttl, "size": self.cache_size},
            "features": {"multi_source": self.multi_source_enabled},
            "origins": dict(self.origins),
        }


def default_config() -> Config:
    """内置默认值（与 v0.2 行为一致）。"""
    cfg = Config()
    cfg.origins = {k: "default" for k in _FIELD_KEYS}
    return cfg


# 可由配置文件 / 环境变量覆盖的字段
_FIELD_KEYS = (
    "esplora", "evm_rpc", "blockchair", "self_hosted_esplora",
    "self_hosted_evm_rpc", "bitcoin_rpc", "timeout", "retries",
    "batch_workers", "batch_delay", "web_rate_limit_enabled",
    "web_min_interval", "cache_ttl", "cache_size", "multi_source_enabled",
)

# TOML [section] key → Config 字段
_FILE_MAP: dict[tuple[str, str], str] = {
    ("sources", "esplora"): "esplora",
    ("sources", "evm_rpc"): "evm_rpc",
    ("sources", "blockchair"): "blockchair",
    ("sources", "self_hosted_esplora"): "self_hosted_esplora",
    ("sources", "self_hosted_evm_rpc"): "self_hosted_evm_rpc",
    ("sources", "bitcoin_rpc"): "bitcoin_rpc",
    ("network", "timeout"): "timeout",
    ("network", "retries"): "retries",
    ("batch", "workers"): "batch_workers",
    ("batch", "delay"): "batch_delay",
    ("web", "rate_limit_enabled"): "web_rate_limit_enabled",
    ("web", "min_interval"): "web_min_interval",
    ("cache", "ttl"): "cache_ttl",
    ("cache", "size"): "cache_size",
    ("features", "multi_source"): "multi_source_enabled",
}

# 环境变量后缀 → (Config 字段, 类型)
_ENV_MAP: dict[str, tuple[str, str]] = {
    "ESPLORA": ("esplora", "list"),
    "EVM_RPC": ("evm_rpc", "list"),
    "BLOCKCHAIR": ("blockchair", "str"),
    "SELF_HOSTED_ESPLORA": ("self_hosted_esplora", "list"),
    "SELF_HOSTED_EVM_RPC": ("self_hosted_evm_rpc", "list"),
    "BITCOIN_RPC": ("bitcoin_rpc", "str"),
    "TIMEOUT": ("timeout", "int"),
    "RETRIES": ("retries", "int"),
    "BATCH_WORKERS": ("batch_workers", "int"),
    "BATCH_DELAY": ("batch_delay", "float"),
    "WEB_RATE_LIMIT": ("web_rate_limit_enabled", "bool"),
    "WEB_MIN_INTERVAL": ("web_min_interval", "float"),
    "CACHE_TTL": ("cache_ttl", "int"),
    "CACHE_SIZE": ("cache_size", "int"),
    "MULTI_SOURCE": ("multi_source_enabled", "bool"),
}

_LIST_FIELDS = {
    "esplora", "evm_rpc", "self_hosted_esplora", "self_hosted_evm_rpc",
}
_INT_FIELDS = {"timeout", "retries", "batch_workers", "cache_ttl", "cache_size"}
_FLOAT_FIELDS = {"batch_delay", "web_min_interval"}
_BOOL_FIELDS = {"web_rate_limit_enabled", "multi_source_enabled"}


def _coerce(field_name: str, value: object, where: str) -> object:
    """把原始值转成字段类型，非法时抛带上下文的 ConfigError。"""
    label = f"{where} 的 {field_name}"
    try:
        if field_name in _LIST_FIELDS:
            if isinstance(value, str):
                items = [s.strip() for s in value.split(",") if s.strip()]
            elif isinstance(value, (list, tuple)):
                items = [str(s).strip() for s in value if str(s).strip()]
            else:
                raise ConfigError(f"{label} 应为字符串列表或逗号分隔字符串")
            return items
        if field_name in _INT_FIELDS:
            if isinstance(value, bool):
                raise ConfigError("不接受布尔值")
            return int(value)
        if field_name in _FLOAT_FIELDS:
            if isinstance(value, bool):
                raise ConfigError("不接受布尔值")
            return float(value)
        if field_name in _BOOL_FIELDS:
            if isinstance(value, bool):
                return value
            s = str(value).strip().lower()
            if s in _TRUE:
                return True
            if s in _FALSE:
                return False
            raise ConfigError(f"{label} 应为 true/false（或 1/0）")
        return str(value).strip()
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"{label} 取值非法：{value!r}（{exc}）") from exc


def _validate(cfg: Config) -> None:
    """集中校验：给出可直接照做的友好错误信息。"""
    def check(cond: bool, msg: str) -> None:
        if not cond:
            raise ConfigError(msg)

    check(1 <= cfg.timeout <= 300, f"network.timeout 应在 1-300 秒之间，当前 {cfg.timeout}")
    check(0 <= cfg.retries <= 5, f"network.retries 应在 0-5 之间，当前 {cfg.retries}")
    check(1 <= cfg.batch_workers <= 16, f"batch.workers 应在 1-16 之间，当前 {cfg.batch_workers}")
    check(0 <= cfg.batch_delay <= 60, f"batch.delay 应在 0-60 秒之间，当前 {cfg.batch_delay}")
    check(cfg.web_min_interval >= 0, f"web.min_interval 不能为负，当前 {cfg.web_min_interval}")
    check(cfg.cache_ttl >= 0, f"cache.ttl 不能为负，当前 {cfg.cache_ttl}")
    check(cfg.cache_size >= 1, f"cache.size 应 >= 1，当前 {cfg.cache_size}")
    check(bool(cfg.esplora), "sources.esplora 至少要有一个 Esplora 端点")
    check(bool(cfg.evm_rpc), "sources.evm_rpc 至少要有一个 EVM RPC 端点")

    for name in ("esplora", "evm_rpc", "self_hosted_esplora", "self_hosted_evm_rpc"):
        for url in getattr(cfg, name):
            check(
                url.startswith(("http://", "https://")),
                f"sources.{name} 端点必须以 http:// 或 https:// 开头：{url!r}",
            )
    for name, url in (
        ("blockchair", cfg.blockchair),
        ("bitcoin_rpc", cfg.bitcoin_rpc),
    ):
        if url:
            check(
                url.startswith(("http://", "https://")),
                f"sources.{name} 必须以 http:// 或 https:// 开头：{url!r}",
            )


def _apply_file(cfg: Config, data: Mapping, path: Path) -> None:
    """把 TOML 内容覆盖到配置上，未知键直接报错（避免拼写错误被静默忽略）。"""
    known_sections = {s for s, _ in _FILE_MAP}
    for section, body in data.items():
        if section not in known_sections:
            raise ConfigError(
                f"配置文件 {path} 含未知小节 [{section}]；可用小节：{', '.join(sorted(known_sections))}"
            )
        if not isinstance(body, Mapping):
            raise ConfigError(f"配置文件 {path} 的 [{section}] 应为键值表")
        for key, value in body.items():
            field_name = _FILE_MAP.get((section, key))
            if field_name is None:
                allowed = ", ".join(sorted(k for s, k in _FILE_MAP if s == section))
                raise ConfigError(
                    f"配置文件 {path} 的 [{section}].{key} 是未知配置项；可用项：{allowed}"
                )
            setattr(cfg, field_name, _coerce(field_name, value, f"配置文件 {path}"))
            cfg.origins[field_name] = "file"


def _apply_env(cfg: Config, env: Mapping[str, str]) -> None:
    for key, value in env.items():
        if not key.startswith(ENV_PREFIX):
            continue
        suffix = key[len(ENV_PREFIX):]
        if suffix == "CONFIG":
            continue  # 指定配置文件路径，单独处理
        entry = _ENV_MAP.get(suffix)
        if entry is None:
            raise ConfigError(
                f"未知环境变量 {key}；可用项见 README「配置」章节（{ENV_PREFIX}*）"
            )
        field_name, _ = entry
        setattr(cfg, field_name, _coerce(field_name, value, f"环境变量 {key}"))
        cfg.origins[field_name] = "env"


def resolve_config_path(explicit: str = "", env: Mapping[str, str] | None = None) -> Path | None:
    """决定配置文件路径：显式参数 > QRISK_CONFIG > 当前目录 qrisk.toml。"""
    env = os.environ if env is None else env
    if explicit:
        return Path(explicit).expanduser()
    if env.get(ENV_PREFIX + "CONFIG"):
        return Path(env[ENV_PREFIX + "CONFIG"]).expanduser()
    candidate = Path.cwd() / DEFAULT_FILENAME
    return candidate if candidate.is_file() else None


def load_config(
    path: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Config:
    """加载配置：内置默认 → TOML 文件 → 环境变量。

    - `path` 为 None 时自动按 `resolve_config_path()` 查找；
    - 显式传入的路径不存在会报错（静默忽略会让用户以为配置生效了）；
    - `env` 可注入，便于单测。
    """
    env = os.environ if env is None else env
    cfg = default_config()

    if path is None:
        resolved = resolve_config_path(env=env)
    else:
        resolved = Path(path).expanduser()
    if resolved is not None:
        if not resolved.is_file():
            raise ConfigError(f"配置文件不存在：{resolved}")
        try:
            with resolved.open("rb") as f:
                data = tomllib.load(f)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise ConfigError(f"读取配置文件 {resolved} 失败：{exc}") from exc
        _apply_file(cfg, data, resolved)
        cfg.config_file = str(resolved)

    _apply_env(cfg, env)
    _validate(cfg)
    return cfg
