from __future__ import annotations

import logging
import shutil
from typing import Any

from goalos.config import settings

log = logging.getLogger("goalos.boot")


class StackCheckError(RuntimeError):
    """验收栈未就绪，禁止降级启动。"""


def _check_postgres() -> None:
    if settings.is_sqlite:
        if settings.require_stack:
            raise StackCheckError("验收模式禁止 SQLite；请配置 GOALOS_DATABASE_URL=postgresql+psycopg://...")
        return
    # 连接在 init_db 中验证；此处仅校验 URL 形态
    if "postgresql" not in settings.database_url and "postgres" not in settings.database_url:
        raise StackCheckError(f"数据库必须是 PostgreSQL，当前: {settings.database_url}")


def _check_redis() -> None:
    if not settings.redis_enabled:
        if settings.require_stack:
            raise StackCheckError("验收模式要求 Redis（GOALOS_REDIS_ENABLED=true）")
        return
    from goalos.queue import redis_queue

    client = redis_queue.connect()
    if client is None:
        raise StackCheckError(f"Redis 不可用: {settings.redis_url}")
    try:
        if not client.ping():
            raise StackCheckError("Redis PING 失败")
    except Exception as exc:  # noqa: BLE001
        raise StackCheckError(f"Redis 检查失败: {exc}") from exc


def _check_docker() -> None:
    if settings.sandbox_backend != "docker":
        raise StackCheckError(
            f"验收 Sandbox 必须为 docker，当前 GOALOS_SANDBOX_BACKEND={settings.sandbox_backend}"
        )
    if not shutil.which("docker"):
        raise StackCheckError("未找到 docker 可执行文件；验收禁止 subprocess 降级")


def _check_temporal() -> None:
    if not settings.temporal_enabled:
        raise StackCheckError("验收模式要求 Temporal（GOALOS_TEMPORAL_ENABLED=true）")
    # 连通性在异步检查中完成


async def _check_temporal_async() -> None:
    if not settings.require_stack or not settings.temporal_enabled:
        return
    try:
        from temporalio.client import Client

        client = await Client.connect(settings.temporal_host, namespace=settings.temporal_namespace)
        # 轻量探活：列出命名空间或直接持有连接
        _ = client.identity
        log.info("Temporal OK host=%s", settings.temporal_host)
    except Exception as exc:  # noqa: BLE001
        raise StackCheckError(f"Temporal 不可用 ({settings.temporal_host}): {exc}") from exc


def _check_langfuse() -> None:
    if not settings.langfuse_enabled:
        if settings.require_stack:
            raise StackCheckError("验收模式要求 Langfuse（GOALOS_LANGFUSE_ENABLED=true）")
        return
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        raise StackCheckError("验收模式要求配置 GOALOS_LANGFUSE_PUBLIC_KEY / SECRET_KEY")


def _check_llm() -> None:
    if settings.allow_heuristic:
        log.warning("GOALOS_ALLOW_HEURISTIC=true — 仅用于非验收演示；功能调用仍应配置 DeepSeek")
        return
    if not settings.deepseek_configured:
        raise StackCheckError(
            "验收模式要求 DeepSeek API Key（GOALOS_DEEPSEEK_API_KEY，"
            "可兼容旧项 GOALOS_OPENAI_API_KEY）；"
            "所有功能调用必须经 DeepSeek，禁止默认启发式。"
            "临时演示可设 GOALOS_ALLOW_HEURISTIC=true"
        )


def _check_casbin() -> None:
    from goalos.governance.casbin_engine import casbin_gate

    if casbin_gate._enforcer is None:
        raise StackCheckError("Casbin 策略引擎加载失败；验收要求 Casbin 为主策略")


def _check_mcp() -> None:
    if not settings.mcp_enabled:
        raise StackCheckError("验收要求 MCP（GOALOS_MCP_ENABLED=true）")
    if not settings.mcp_servers:
        raise StackCheckError("验收要求至少一个 GOALOS_MCP_SERVERS")


def check_stack_sync() -> dict[str, Any]:
    """同步项检查；失败抛 StackCheckError。"""
    if not settings.require_stack:
        log.warning("GOALOS_REQUIRE_STACK=false — 跳过验收栈强校验（仅测试/本地豁免）")
        return {"require_stack": False, "skipped": True}

    _check_postgres()
    _check_redis()
    _check_docker()
    _check_temporal()
    _check_langfuse()
    _check_llm()
    _check_casbin()
    _check_mcp()
    return {
        "require_stack": True,
        "postgres": True,
        "redis": True,
        "docker": True,
        "temporal_configured": True,
        "langfuse": True,
        "llm": True,
        "casbin": True,
        "mcp": True,
    }


async def check_stack() -> dict[str, Any]:
    result = check_stack_sync()
    if settings.require_stack:
        await _check_temporal_async()
        result["temporal"] = True
    return result
