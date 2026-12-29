from __future__ import annotations

import os
from pathlib import Path

import pytest

# 测试豁免验收强校验（生产默认 REQUIRE_STACK=true）
_TEST_DB = Path(__file__).resolve().parents[1] / "data" / "test_goalos.db"
_TEST_DB.parent.mkdir(parents=True, exist_ok=True)
os.environ["GOALOS_DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB.as_posix()}"
os.environ["GOALOS_REQUIRE_STACK"] = "false"
os.environ["GOALOS_REDIS_ENABLED"] = "false"
os.environ["GOALOS_TEMPORAL_ENABLED"] = "false"
os.environ["GOALOS_LANGFUSE_ENABLED"] = "false"
os.environ["GOALOS_OTEL_ENABLED"] = "false"
os.environ["GOALOS_SANDBOX_BACKEND"] = "subprocess"
os.environ["GOALOS_AUTH_REQUIRED"] = "false"
os.environ["GOALOS_ALLOW_HEURISTIC"] = "true"
os.environ["GOALOS_MCP_ENABLED"] = "false"
os.environ["GOALOS_USE_PGVECTOR"] = "false"


@pytest.fixture(scope="session", autouse=True)
def _clean_db():
    if _TEST_DB.exists():
        _TEST_DB.unlink()
    yield
