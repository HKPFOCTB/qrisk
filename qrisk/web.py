"""本地 Web Demo：FastAPI 后端代理 + 静态单页。

定位（写死在代码与页面里）：
- **仅本地演示**，默认只绑定 127.0.0.1，不提供任何公网部署方案；
- 扫描请求复用 qrisk 既有链路（校验 → scan_btc/scan_eth → risk →
  confidence → migration），本模块不复制任何判定逻辑；
- **不做持久化**：只使用进程内 MemoryCache，不写磁盘、不落库，
  不保存输入地址与扫描结果；
- 不做高并发设计：全局最小间隔 + 单飞互斥，仅防误刷。

安全边界：不接触私钥、不构造交易、不做任何资产操作。
"""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import slog
from .cache import MemoryCache
from .log import debug, error as log_error
from .report import result_payload
from .scan import InvalidAddressError, resolve_chain, scan_address
from .sources import DataSourceUnavailableError

# v0.4 S5：静态资源移入包内，wheel 安装也能带上；保留源码树旧路径作回退。
_PACK_STATIC = Path(__file__).resolve().parent / "static"
STATIC_DIR = _PACK_STATIC if _PACK_STATIC.is_dir() else Path(__file__).resolve().parent.parent / "static"

# 单次扫描的总超时上限（秒）。上游每个请求自带 timeout，这里再兜一层，
# 避免索引源偶发挂起导致页面一直转圈。
_MIN_TOTAL_TIMEOUT = 45


class ScanRequest(BaseModel):
    """POST /scan 的请求体。"""

    address: str = Field(..., min_length=1, max_length=128, description="BTC 或 ETH 地址")
    chain: str = Field("auto", pattern="^(auto|btc|eth)$", description="链类型，默认自动识别")


class _Gate:
    """最简限流 + 单飞互斥（仅防误刷，非生产级）。"""

    def __init__(self, min_interval: float) -> None:
        self.min_interval = max(0.0, float(min_interval))
        self._lock = threading.Lock()
        self._last_done = 0.0
        self._busy = False

    def try_acquire(self) -> tuple[bool, float]:
        """尝试占用一次扫描机会。

        间隔从「上一次扫描结束」开始计算，即语义为「两次扫描之间至少间隔
        min_interval 秒」。返回 (是否可以执行, 建议等待秒数)。
        """
        with self._lock:
            if self._busy:
                return False, max(self.min_interval, 1.0)
            now = time.monotonic()
            wait = self.min_interval - (now - self._last_done)
            if wait > 0:
                return False, wait
            self._busy = True
            return True, 0.0

    def release(self) -> None:
        with self._lock:
            self._busy = False
            self._last_done = time.monotonic()


def _error(status: int, code: str, message: str, hint: Optional[str] = None) -> JSONResponse:
    """统一的错误 JSON，绝不把异常栈返回给前端。"""
    body: dict = {"error": {"code": code, "message": message}}
    if hint:
        body["error"]["hint"] = hint
    return JSONResponse(status_code=status, content=body)


def create_app(
    *,
    min_interval: float = 1.0,
    timeout: int = 25,
    max_tx: int = 300,
    cache: Optional[MemoryCache] = None,
    pool=None,
) -> FastAPI:
    """构建 FastAPI 应用（便于测试直接注入参数）。

    `pool` 为可选的多源端点池；不传时完全沿用 v0.2 单源路径。
    Web 仍只使用进程内内存缓存，不落盘。
    """
    app = FastAPI(
        title="qrisk local demo",
        description="本地演示用途，不对外提供公开 API",
        # 关闭自动文档，避免被误当成可集成的公开服务
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    # 只用进程内缓存：不落盘，进程退出即失效
    app.state.cache = cache or MemoryCache(ttl=300, maxsize=256)
    app.state.gate = _Gate(min_interval)
    app.state.timeout = timeout
    app.state.max_tx = max_tx
    app.state.pool = pool
    app.state.total_timeout = max(_MIN_TOTAL_TIMEOUT, timeout * 3)

    if not STATIC_DIR.is_dir():
        raise RuntimeError(f"静态资源目录缺失：{STATIC_DIR}")

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict:
        return {"ok": True, "mode": "local-demo", "persistent_storage": False}

    @app.post("/scan", include_in_schema=False)
    async def scan(req: ScanRequest) -> JSONResponse:
        address = req.address.strip()
        if not address:
            return _error(400, "invalid_address", "地址为空", "请输入 BTC 或 ETH 地址")

        # 先做纯本地格式校验：非法地址不消耗限流配额，也不触达任何上游数据源
        try:
            resolve_chain(address, req.chain)
        except (InvalidAddressError, ValueError) as exc:
            slog.warning("address_validation_failed", address=address, error=str(exc))
            return _error(
                400,
                "invalid_address",
                str(exc),
                "仅支持 BTC（1/3/bc1 开头，需通过校验和）与 ETH（0x + 40 位十六进制）地址",
            )

        ok, wait = app.state.gate.try_acquire()
        if not ok:
            return _error(
                429,
                "rate_limited",
                "请求过于频繁或已有扫描在进行中",
                f"请约 {max(1, int(wait + 0.999))} 秒后重试（本地演示仅做基础限流）",
            )

        try:
            result = await asyncio.wait_for(
                asyncio.to_thread(
                    scan_address,
                    address,
                    req.chain,
                    timeout=app.state.timeout,
                    max_tx=app.state.max_tx,
                    cache=app.state.cache,
                    pool=app.state.pool,
                ),
                timeout=app.state.total_timeout,
            )
        except DataSourceUnavailableError as exc:
            log_error(f"web 数据源不可用：{exc}")
            slog.error("web_data_source_unavailable", address=address, reason=str(exc))
            return _error(
                502,
                "scan_failed",
                "扫描失败：上游数据源全部不可用",
                "请检查配置中的端点，或稍后重试（前端不返回异常细节）",
            )
        except (InvalidAddressError, ValueError) as exc:
            return _error(
                400,
                "invalid_address",
                str(exc),
                "仅支持 BTC（1/3/bc1 开头，需通过校验和）与 ETH（0x + 40 位十六进制）地址",
            )
        except asyncio.TimeoutError:
            return _error(
                504,
                "scan_timeout",
                "扫描超时，索引源或 RPC 响应过慢",
                "可稍后重试；本地演示未做长任务排队",
            )
        except Exception as exc:  # 上游数据源异常、网络错误等
            log_error(f"web 扫描失败：{type(exc).__name__}: {exc}")
            slog.error("web_scan_failed", address=address,
                       error=f"{type(exc).__name__}: {exc}")
            return _error(
                502,
                "scan_failed",
                "扫描失败：上游数据源暂时不可用",
                "可检查网络连通性，或改用 CLI 加 --verbose 查看详细原因",
            )
        finally:
            app.state.gate.release()

        debug(f"web 扫描完成：{result.chain} {result.risk.value}")
        slog.info("web_scan_ok", address=address, chain=result.chain, risk=result.risk.value)
        # 与 CLI 的 `--json` 共用同一个序列化函数，保证结果完全一致
        return JSONResponse(content=result_payload(result))

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        log_error(f"web 未处理异常：{type(exc).__name__}: {exc}")
        slog.error("web_unhandled", path=str(request.url.path),
                   error=f"{type(exc).__name__}: {exc}")
        return _error(500, "internal_error", "服务内部错误", "请查看启动终端输出")

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    return app


def serve(
    *,
    port: int = 8000,
    min_interval: float = 1.0,
    timeout: int = 25,
    max_tx: int = 300,
    pool=None,
) -> int:
    """启动本地服务。host 固定 127.0.0.1，不提供修改入口。"""
    import uvicorn

    if not (STATIC_DIR / "index.html").is_file():
        print(f"[web] 找不到页面文件：{STATIC_DIR / 'index.html'}", flush=True)
        return 2

    app = create_app(min_interval=min_interval, timeout=timeout, max_tx=max_tx, pool=pool)

    print("", flush=True)
    print("  qrisk web — 本地演示（Local Demo）", flush=True)
    print(f"  访问地址 : http://127.0.0.1:{port}", flush=True)
    print("  监听地址 : 127.0.0.1（仅本机，未监听 0.0.0.0）", flush=True)
    print("  数据存储 : 仅进程内缓存；不保存地址与扫描结果", flush=True)
    print("  限流     : 两次扫描最小间隔 "
          f"{max(0.0, min_interval):.1f}s（仅防误刷，非生产级）", flush=True)
    print("", flush=True)
    print("  ⚠ 仅供本地演示：请勿通过反向代理、端口映射或隧道暴露到公网。", flush=True)
    print("  ⚠ 本工具不提供交易建议，不保证量子安全。", flush=True)
    print("  按 Ctrl+C 停止。", flush=True)
    print("", flush=True)

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info", access_log=True)
    return 0
