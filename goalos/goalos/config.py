from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="GOALOS_", extra="ignore")

    app_name: str = "GoalOS"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # §23: PostgreSQL is the system of record (tests may override to SQLite)
    database_url: str = "postgresql+psycopg://goalos:goalos@127.0.0.1:5432/goalos"

    # §23: Redis Streams for queues / leases / realtime
    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_enabled: bool = True

    workspace_root: Path = ROOT / "workspaces"
    max_loop_steps: int = 12
    default_token_budget: int = 50_000

    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str = "gpt-4o-mini"

    # §23: Docker Sandbox is the primary execution backend
    sandbox_backend: str = "docker"  # docker | subprocess
    docker_image: str = "python:3.12-slim"
    sandbox_network_mode: str = "none"  # none | allowlist | bridge
    sandbox_network_allowlist: list[str] = ["pypi.org", "files.pythonhosted.org"]
    sandbox_cpu: float = 1.0
    sandbox_memory_mb: int = 512

    # §23: Langfuse observability
    langfuse_enabled: bool = True
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "http://127.0.0.1:3100"

    # §23: JWT auth
    jwt_secret: str = "goalos-dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    auth_required: bool = False  # true in production; tests keep open

    # §23: Temporal durable execution
    temporal_enabled: bool = True
    temporal_host: str = "127.0.0.1:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "goalos-tasks"

    # §23: MCP tool gateway
    mcp_enabled: bool = True
    mcp_servers: list[str] = []  # e.g. ["stdio://npx -y @modelcontextprotocol/server-filesystem /tmp"]

    # §23: Casbin policy path
    casbin_model_path: Path = ROOT / "infra" / "casbin" / "model.conf"
    casbin_policy_path: Path = ROOT / "infra" / "casbin" / "policy.csv"

    # Vector memory
    embedding_dims: int = 64
    use_pgvector: bool = True

    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "*",
    ]


settings = Settings()
settings.workspace_root.mkdir(parents=True, exist_ok=True)
(ROOT / "data").mkdir(parents=True, exist_ok=True)
