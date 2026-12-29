"""统一 LLM 入口：所有功能调用必须经 DeepSeek API Key。"""

from .deepseek import (
    DeepSeekClient,
    DeepSeekNotConfiguredError,
    get_deepseek_client,
    require_deepseek_configured,
)

__all__ = [
    "DeepSeekClient",
    "DeepSeekNotConfiguredError",
    "get_deepseek_client",
    "require_deepseek_configured",
]
