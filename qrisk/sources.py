"""数据源层（v0.3 任务 35）：统一包装、健康探测、熔断切换、多源交叉校验。

设计边界（对应前置约定）：
- **显式开关**：只有 `Config.multi_source_enabled=True` 时才启用本层；关闭时
  `scan_address` 完全走 v0.2 的单源路径，参数与结果一字不变；
- **不改动判定内核**：本层只选择「向哪个端点取数」，不参与 risk / confidence /
  migration 的判定；交叉比对只产出解释性备注，绝不覆盖风险等级；
- **数据源打分**：可靠自建节点(3) > 官方索引(2) > 公共第三方节点(1)；
- **不输出虚假结论**：所有候选不可用时抛 `DataSourceUnavailableError`，
  由 CLI / Web / 批量层转成明确错误，而不是构造一份「看似安全」的报告；
- 全程只读，不接触私钥、不构造交易。

自建 Bitcoin Core RPC 目前只参与健康探测与优先级打分：Bitcoin Core 没有
「按地址取余额」的轻量只读方法，关键事实比对仍走 Esplora 兼容端点。
"""
from __future__ import annotations

from .errors import QRiskError

import abc
import threading
import time
from dataclasses import dataclass
from typing import Any

import requests

from . import slog
from .cache import CACHE, MemoryCache, cache_key
from .config import DEFAULT_BLOCKCHAIR, DEFAULT_ESPLORA, DEFAULT_EVM_RPC, Config
from .log import debug, warn

HEADERS = {"User-Agent": "qrisk/0.3 (public-chain research tool)"}

TIER_SELF_HOSTED = 3
TIER_OFFICIAL = 2
TIER_PUBLIC = 1
_FAILURE_THRESHOLD = 2
_COOLDOWN_SECONDS = 30.0


class DataSourceUnavailableError(QRiskError, RuntimeError):
    """所有候选数据源均不可用；此时绝不输出风险结论。"""


@dataclass
class Endpoint:
    url: str
    kind: str
    tier: int
    label: str
    failures: int = 0
    cooldown_until: float = 0.0
    alive: bool | None = None  # None=未探测 / True / False

    def available(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return self.failures < _FAILURE_THRESHOLD and now >= self.cooldown_until

    def as_dict(self) -> dict:
        return {
            "url": self.url, "kind": self.kind, "tier": self.tier,
            "label": self.label, "failures": self.failures, "alive": self.alive,
        }


class _HttpMixin:
    """统一的只读 HTTP 请求（带配置化重试与可选缓存）。"""

    def _fetch(
        self,
        url: str,
        *,
        method: str = "GET",
        params: dict | None = None,
        body: dict | None = None,
        timeout: int = 25,
        cache: MemoryCache | None = None,
        key: str | None = None,
        text: bool = False,
    ) -> Any:
        cacheable = method == "GET" and cache is not None and key is not None
        if cacheable:
            hit = cache.get(key)
            if hit is not None:
                return hit
        last: Exception | None = None
        for attempt in range(max(0, self.retries) + 1):
            try:
                resp = requests.request(
                    method, url, params=params, json=body, headers=HEADERS, timeout=timeout
                )
                resp.raise_for_status()
                data: Any = resp.text if text else resp.json()
                if body is not None and isinstance(data, dict):
                    if "error" in data:
                        raise RuntimeError(f"JSON-RPC error: {data['error']}")
                    data = data.get("result")
                if cacheable:
                    cache.set(key, data)
                return data
            except (requests.RequestException, ValueError, RuntimeError) as exc:
                last = exc
                debug(f"{self.name} 请求失败（第 {attempt + 1} 次）：{exc}")
        raise RuntimeError(f"{self.name} 请求失败：{last}")


class DataSource(_HttpMixin, abc.ABC):
    """数据源统一接口：健康探测 + 关键事实读取。"""

    kind = "base"

    def __init__(self, endpoint: Endpoint, retries: int = 0):
        self.endpoint = endpoint
        self.retries = retries

    @property
    def name(self) -> str:
        return f"{self.kind}:{self.endpoint.label}"

    @property
    def url(self) -> str:
        return self.endpoint.url

    @abc.abstractmethod
    def probe(self, timeout: int, cache: MemoryCache | None = None) -> bool:
        """扫描前探测节点是否存活（轻量只读请求）。"""

    @abc.abstractmethod
    def key_facts(self, address: str, timeout: int, cache: MemoryCache | None = None) -> dict:
        """返回可交叉比对的关键事实；不支持的源返回空 dict。"""


class EsploraSource(DataSource):
    """Esplora 兼容端点（公共或自建）。"""

    kind = "esplora"

    def probe(self, timeout: int, cache: MemoryCache | None = None) -> bool:
        try:
            value = self._fetch(
                self.url + "/blocks/tip/height", timeout=timeout, cache=cache,
                key=cache_key(self.url, "/probe/tip"), text=True,
            )
            return str(value).strip().isdigit()
        except RuntimeError:
            return False

    def key_facts(self, address: str, timeout: int, cache: MemoryCache | None = None) -> dict:
        data = self._fetch(
            self.url + f"/address/{address}", timeout=timeout, cache=cache,
            key=cache_key(self.url, f"/address/{address}"),
        )
        if not isinstance(data, dict):
            return {}
        chain, mempool = data.get("chain_stats", {}), data.get("mempool_stats", {})
        funded = chain.get("funded_txo_sum", 0) + mempool.get("funded_txo_sum", 0)
        spent = chain.get("spent_txo_sum", 0) + mempool.get("spent_txo_sum", 0)
        count = chain.get("spent_txo_count", 0) + mempool.get("spent_txo_count", 0)
        return {
            "has_balance": (funded - spent) > 0,
            "spent_count": count,
            # P2PKH/P2WPKH 花费必然披露公钥；用全量统计字段作为「公钥已暴露」的代理事实
            "pubkey_likely_exposed": count > 0,
        }


class EvmRpcSource(DataSource):
    """EVM JSON-RPC（公共或自建）。"""

    kind = "evm_rpc"

    def _rpc(self, method: str, params: list, timeout: int) -> Any:
        return self._fetch(
            self.url, method="POST",
            body={"jsonrpc": "2.0", "method": method, "params": params, "id": 1},
            timeout=timeout,
        )

    def probe(self, timeout: int, cache: MemoryCache | None = None) -> bool:
        try:
            return bool(self._rpc("eth_blockNumber", [], timeout))
        except RuntimeError:
            return False

    def key_facts(self, address: str, timeout: int, cache: MemoryCache | None = None) -> dict:
        balance = int(self._rpc("eth_getBalance", [address, "latest"], timeout), 16)
        code = self._rpc("eth_getCode", [address, "latest"], timeout)
        is_contract = bool(code and code not in ("0x", "0x0") and not code.startswith("0xef0100"))
        return {"has_balance": balance > 0, "is_contract": is_contract}


class BlockchairSource(DataSource):
    """Blockchair 索引（ETH 交易枚举；标准 JSON-RPC 无法按地址枚举历史交易）。"""

    kind = "blockchair"

    def probe(self, timeout: int, cache: MemoryCache | None = None) -> bool:
        try:
            data = self._fetch(self.url, params={"limit": 1}, timeout=timeout)
            return isinstance(data, dict) and ("data" in data or "context" in data)
        except RuntimeError:
            return False

    def key_facts(self, address: str, timeout: int, cache: MemoryCache | None = None) -> dict:
        # 交易列表属于「抽样证据」而非可直接比对的关键事实，避免把滞后索引
        # 当成矛盾证据；本源只参与健康探测与打分。
        return {}

    def rows(self, address: str, max_tx: int, timeout: int, cache: MemoryCache | None = None) -> list:
        params = {"q": f"sender({address.lower()})", "limit": max_tx, "sort": "desc(block_id)"}
        data = self._fetch(
            self.url, params=params, timeout=timeout, cache=cache,
            key=cache_key(self.url, "", params),
        )
        return data.get("data", []) if isinstance(data, dict) else []


class BitcoinRpcSource(DataSource):
    """自建 Bitcoin Core RPC（只读探测；不构造交易、不做地址扫描）。"""

    kind = "bitcoin_rpc"

    def _rpc(self, method: str, params: list, timeout: int) -> Any:
        return self._fetch(
            self.url, method="POST",
            body={"jsonrpc": "1.0", "method": method, "params": params, "id": "qrisk"},
            timeout=timeout,
        )

    def probe(self, timeout: int, cache: MemoryCache | None = None) -> bool:
        try:
            return isinstance(self._rpc("getblockchaininfo", [], timeout), dict)
        except RuntimeError:
            return False

    def key_facts(self, address: str, timeout: int, cache: MemoryCache | None = None) -> dict:
        return {}


_CLASS_BY_KIND: dict[str, type[DataSource]] = {
    "esplora": EsploraSource,
    "evm_rpc": EvmRpcSource,
    "blockchair": BlockchairSource,
    "bitcoin_rpc": BitcoinRpcSource,
}


class EndpointPool:
    """按打分组织候选端点，负责探测、熔断、切换与状态记录。"""

    def __init__(
        self,
        cfg: Config,
        cache: MemoryCache | None = None,
        *,
        enabled: bool | None = None,
        retries: int | None = None,
    ):
        self.enabled = cfg.multi_source_enabled if enabled is None else enabled
        self.cache = cache if cache is not None else CACHE
        self.retries = cfg.retries if retries is None else retries
        self.sources: list[DataSource] = []
        self._lock = threading.Lock()
        self._build(cfg)

    def _add(self, url: str, kind: str, tier: int, label: str) -> None:
        ep = Endpoint(url=url.rstrip("/"), kind=kind, tier=tier, label=label)
        self.sources.append(_CLASS_BY_KIND[kind](ep, retries=self.retries))

    def _build(self, cfg: Config) -> None:
        for u in cfg.self_hosted_esplora:
            self._add(u, "esplora", TIER_SELF_HOSTED, "self-hosted")
        for u in cfg.esplora:
            official = u.rstrip("/") == DEFAULT_ESPLORA
            self._add(u, "esplora", TIER_OFFICIAL if official else TIER_PUBLIC,
                      "official" if official else "public")
        for u in cfg.self_hosted_evm_rpc:
            self._add(u, "evm_rpc", TIER_SELF_HOSTED, "self-hosted")
        for u in cfg.evm_rpc:
            official = u.rstrip("/") == DEFAULT_EVM_RPC
            self._add(u, "evm_rpc", TIER_OFFICIAL if official else TIER_PUBLIC,
                      "official" if official else "public")
        official = cfg.blockchair.rstrip("/") == DEFAULT_BLOCKCHAIR
        self._add(cfg.blockchair, "blockchair", TIER_OFFICIAL if official else TIER_PUBLIC,
                  "official" if official else "public")
        if cfg.bitcoin_rpc:
            self._add(cfg.bitcoin_rpc, "bitcoin_rpc", TIER_SELF_HOSTED, "self-hosted")

    def probe_all(self, timeout: int) -> dict[str, bool]:
        """扫描前探测节点存活；探测失败的端点标记为未存活。"""
        status: dict[str, bool] = {}
        for src in self.sources:
            ok = src.probe(timeout, self.cache)
            with self._lock:
                src.endpoint.alive = ok
            status[src.name] = ok
            debug(f"健康探测 {src.name}: {'存活' if ok else '不可用'}")
            slog.debug("source_probe", source=src.url, kind=src.kind,
                       label=src.endpoint.label, alive=ok)
        return status

    def candidates(self, kind: str) -> list[DataSource]:
        """按打分降序返回当前可用端点（同分保持配置顺序）。"""
        now = time.monotonic()
        items = [s for s in self.sources if s.kind == kind and s.endpoint.available(now)]
        return sorted(items, key=lambda s: -s.endpoint.tier)

    def select(self, kind: str) -> DataSource | None:
        items = [s for s in self.candidates(kind) if s.endpoint.alive is not False]
        return items[0] if items else None

    def mark_failure(self, source: DataSource, reason: str) -> None:
        with self._lock:
            ep = source.endpoint
            ep.failures += 1
            if ep.failures >= _FAILURE_THRESHOLD:
                ep.cooldown_until = time.monotonic() + _COOLDOWN_SECONDS
            ep.alive = False
        warn(f"数据源降级 {source.name}（连续失败 {ep.failures} 次）：{reason}")
        slog.warning("source_degraded", source=source.url, kind=source.kind,
                     label=ep.label, failures=ep.failures, reason=reason)

    def mark_success(self, source: DataSource) -> None:
        with self._lock:
            ep = source.endpoint
            ep.failures = 0
            ep.cooldown_until = 0.0
            ep.alive = True
        slog.debug("source_recovered", source=source.url, kind=source.kind)

    def summary(self) -> list[dict]:
        return [s.endpoint.as_dict() for s in self.sources]


def cross_check(
    result,
    pool: EndpointPool,
    address: str,
    chain: str,
    *,
    timeout: int,
    cache: MemoryCache | None = None,
    exclude_url: str = "",
) -> list[str]:
    """多源交叉比对关键事实，返回**解释性**分歧描述；不修改 result、不覆盖风险等级。

    比对范围（刻意保守）：
    - 当前是否有余额；
    - BTC：spent_count / 公钥是否曾暴露（协议层统计代理）；
    - ETH：是否合约账户。
    只选一个备选源，避免放大公共节点请求量。
    """
    kind = "esplora" if chain.upper() == "BTC" else "evm_rpc"
    others = [s for s in pool.candidates(kind) if s.url != exclude_url]
    if not others:
        return []
    src = others[0]
    try:
        facts = src.key_facts(address, timeout, cache)
    except Exception as exc:  # 备选源失败只记录降级，不影响主结论
        pool.mark_failure(src, f"交叉比对失败：{exc}")
        return []
    pool.mark_success(src)
    if not facts:
        return []

    disagreements: list[str] = []

    def compare(label: str, primary: object, alt: object) -> None:
        if primary is None or alt is None:
            return
        if bool(primary) != bool(alt):
            disagreements.append(
                f"[数据源分歧] {label}：主源 {exclude_url or 'primary'} 为 {primary}，"
                f"备选 {src.url} 为 {alt}；已保留主源判定，不覆盖风险等级"
            )

    compare("当前余额 > 0", result.has_balance, facts.get("has_balance"))
    if kind == "esplora":
        compare("公钥是否已暴露（spent 统计）",
                bool(result.spent_count) or any(e.verified for e in result.exposures),
                facts.get("pubkey_likely_exposed"))
    else:
        compare("是否合约账户", "contract" in (result.address_type or "").lower(),
                facts.get("is_contract"))
    return disagreements
