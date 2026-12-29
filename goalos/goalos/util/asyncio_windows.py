"""Windows: psycopg 异步不能跑在 ProactorEventLoop 上，必须用 SelectorEventLoop。"""

from __future__ import annotations

import asyncio
import selectors
import sys
from collections.abc import Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


def ensure_selector_event_loop() -> None:
    if sys.platform.startswith("win"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def selector_loop_factory() -> asyncio.AbstractEventLoop:
    return asyncio.SelectorEventLoop(selectors.SelectSelector())


def run_async(coro: Coroutine[Any, Any, T]) -> T:
    """替代 asyncio.run：Windows 上强制 SelectorEventLoop。"""
    ensure_selector_event_loop()
    if sys.platform.startswith("win"):
        return asyncio.run(coro, loop_factory=selector_loop_factory)
    return asyncio.run(coro)


def run_uvicorn(app: str, *, host: str, port: int) -> None:
    """用 SelectorEventLoop 启动 uvicorn（Windows 兼容 psycopg）。"""
    import uvicorn

    ensure_selector_event_loop()
    config = uvicorn.Config(app, host=host, port=port, reload=False, loop="asyncio")
    server = uvicorn.Server(config)
    if sys.platform.startswith("win"):
        loop = selector_loop_factory()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(server.serve())
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:  # noqa: BLE001
                pass
            loop.close()
    else:
        server.run()
