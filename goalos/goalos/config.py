from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT = Path(__file__).resolve().parents[1]

# 官方可调用名只有 deepseek-flash / deepseek-v4-pro。
# 产品版本号和已停用别名都落到当前 Flash。
_DEEPSEEK_MODEL_ALIASES = {
    "deepseek-chat": "deepseek-flash",
    "deepseek-reasoner": "deepseek-flash",
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
    "deepseek-v4.1-flash": "deepseek-flash",
    "deepseek-v4.1-flash-1214": "deepseek-flash",
}


def canonical_deepseek_model(name: str | None) -> str:
    raw = (name or "").strip()
    if not raw:
        return "deepseek-flash"
    return _DEEPSEEK_MODEL_ALIASES.get(raw.lower(), raw)


class Settings(BaseSettings):
    """GoalOS 运行时配置。验收默认：REQUIRE_STACK=true，禁止静默降级。"""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="GOALOS_", extra="ignore")

    app_name: str = "GoalOS"
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # 验收栈：PostgreSQL（测试可覆盖为 SQLite）
    database_url: str = "postgresql+psycopg://goalos:goalos@127.0.0.1:5432/goalos"

    # 验收栈：Redis Streams（REQUIRE_STACK 时必须可用）
    redis_url: str = "redis://127.0.0.1:6379/0"
    redis_enabled: bool = True

    workspace_root: Path = ROOT / "workspaces"
    max_loop_steps: int = 12
    default_token_budget: int = 50_000

    # ---------- DeepSeek（所有功能 LLM 调用的主配置，须单独配置）----------
    deepseek_api_key: str | None = None
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"

    # 兼容旧名 GOALOS_OPENAI_*（仅当 DEEPSEEK_* 未设时回退；新部署请只用 DEEPSEEK）
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    openai_model: str = "deepseek-flash"
    # 高德 Web 服务 Key，用于逆地理。空则定位结果退回公开逆地理或经纬度。
    amap_web_key: str | None = None
    # 邮件 HTTP API：POST JSON {to, subject, text}。SMTP 已配置时优先走 SMTP。
    mail_api_url: str | None = None
    mail_api_key: str | None = None
    # QQ 邮箱 SMTP。密码填授权码，不是 QQ 登录密码。发件显示名默认用项目名。
    smtp_host: str = "smtp.qq.com"
    smtp_port: int = 465
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from_name: str = "GoalOS"
    smtp_ssl: bool = True
    # 仅显式开启才允许启发式；验收/五类功能默认关闭，禁止无 Key 顶替
    allow_heuristic: bool = False

    # 验收栈：仅允许 docker（禁止日常 subprocess）
    sandbox_backend: str = "docker"
    docker_image: str = "python:3.12-slim"
    sandbox_network_mode: str = "none"
    sandbox_network_allowlist: list[str] = ["pypi.org", "files.pythonhosted.org"]
    sandbox_cpu: float = 1.0
    sandbox_memory_mb: int = 512

    # 验收栈：Langfuse（REQUIRE_STACK 时必须有 Key）
    langfuse_enabled: bool = True
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str = "https://us.cloud.langfuse.com"

    # 验收：默认强制 JWT。关闭鉴权时才会创建演示用户，密码至少 8 位。
    jwt_secret: str = "goalos-dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60 * 24
    auth_required: bool = True
    demo_password: str = "goalos-demo"

    # 验收栈：Temporal（禁止失败后同步 Run）
    temporal_enabled: bool = True
    temporal_host: str = "127.0.0.1:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "goalos-tasks"

    # 验收栈：MCP（echo + 生活目标工具）
    mcp_enabled: bool = True
    mcp_servers: list[str] = [
        f"stdio://{Path(ROOT / 'goalos' / 'mcp_servers' / 'echo_server.py').as_posix()}",
        f"stdio://{Path(ROOT / 'goalos' / 'mcp_servers' / 'life_tools.py').as_posix()}",
    ]

    casbin_model_path: Path = ROOT / "infra" / "casbin" / "model.conf"
    casbin_policy_path: Path = ROOT / "infra" / "casbin" / "policy.csv"

    embedding_dims: int = 64
    use_pgvector: bool = True

    # 验收：启动时强制检查基础设施；测试设 GOALOS_REQUIRE_STACK=false
    require_stack: bool = True

    # OpenTelemetry
    otel_enabled: bool = True
    otel_service_name: str = "goalos-api"
    otel_exporter_otlp_endpoint: str | None = None

    cors_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "*",
    ]

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return "postgresql" in self.database_url or "postgres" in self.database_url

    @property
    def resolved_deepseek_api_key(self) -> str | None:
        """功能调用统一 Key：优先 GOALOS_DEEPSEEK_API_KEY。"""
        return (self.deepseek_api_key or self.openai_api_key or None) or None

    @property
    def resolved_deepseek_base_url(self) -> str:
        if self.deepseek_api_key or not self.openai_base_url:
            return self.deepseek_base_url or "https://api.deepseek.com"
        return self.openai_base_url or self.deepseek_base_url or "https://api.deepseek.com"

    @property
    def resolved_deepseek_model(self) -> str:
        if self.deepseek_api_key or not self.openai_model:
            raw = self.deepseek_model or "deepseek-flash"
        else:
            raw = self.openai_model or self.deepseek_model or "deepseek-flash"
        return canonical_deepseek_model(raw)

    @property
    def deepseek_configured(self) -> bool:
        return bool(self.resolved_deepseek_api_key)


settings = Settings()
settings.workspace_root.mkdir(parents=True, exist_ok=True)
(ROOT / "data").mkdir(parents=True, exist_ok=True)

# stdio 脚本用当前解释器启动，避免 PATH 上没有 python
import sys

def _stdio_command(spec: str) -> str:
    if not spec.startswith("stdio://"):
        return spec
    command = spec[len("stdio://"):].strip()
    if command.endswith(".py") and " " not in command:
        return f"stdio://{sys.executable} {command}"
    return spec


settings.mcp_servers = [_stdio_command(spec) for spec in settings.mcp_servers]
