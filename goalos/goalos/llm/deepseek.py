"""DeepSeek API 客户端：Life Goal / Agent Loop / 解析与合成的唯一 LLM 通道。"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from goalos.config import settings

log = logging.getLogger("goalos.llm.deepseek")


class DeepSeekNotConfiguredError(RuntimeError):
    """未配置 DeepSeek API Key，禁止启发式顶替功能调用。"""


def require_deepseek_configured() -> None:
    if not settings.resolved_deepseek_api_key:
        raise DeepSeekNotConfiguredError(
            "所有功能调用需配置 DeepSeek API Key。"
            "请在 .env 中设置 GOALOS_DEEPSEEK_API_KEY"
            "（可选兼容旧项 GOALOS_OPENAI_API_KEY）。"
            "并确认 GOALOS_DEEPSEEK_BASE_URL / GOALOS_DEEPSEEK_MODEL。"
        )


def _loads_json_loose(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else {"value": data}
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if m:
            return json.loads(m.group(0))
        raise


class DeepSeekClient:
    """OpenAI 兼容协议调用 DeepSeek；功能层不得绕过此客户端。"""

    def __init__(self) -> None:
        require_deepseek_configured()
        from openai import AsyncOpenAI

        self.api_key = settings.resolved_deepseek_api_key
        self.base_url = settings.resolved_deepseek_base_url
        self.model = settings.resolved_deepseek_model
        self.client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
        log.info("DeepSeek client ready model=%s base=%s", self.model, self.base_url)

    async def complete_text(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> str:
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return resp.choices[0].message.content or ""

    async def complete_json(
        self,
        system: str,
        user: str,
        *,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        resp = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system + " Respond with a single JSON object only."},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            temperature=temperature,
            max_tokens=max_tokens,
        )
        content = resp.choices[0].message.content or "{}"
        return _loads_json_loose(content)

    async def synthesize_with_tone(
        self,
        *,
        kind: str,
        tone_prompt: str,
        task_instruction: str,
        evidence: str,
        temperature: float | None = None,
    ) -> str:
        """五类 Life Goal 共用合成入口：强制注入任务语气，且必须走 DeepSeek。"""
        temp = 0.15 if "rigorous" in tone_prompt or "严谨" in tone_prompt else 0.45
        if temperature is not None:
            temp = temperature
        system = (
            f"你是 GoalOS 生活任务合成器。任务类型={kind}。\n"
            f"语气与表达约束（必须遵守）：{tone_prompt}\n"
            "只根据提供的证据撰写；禁止编造来源或价格；不确定处明确标注。"
        )
        return await self.complete_text(
            system,
            f"{task_instruction}\n\n--- 证据 ---\n{evidence}",
            temperature=temp,
            max_tokens=4096,
        )


_client: DeepSeekClient | None = None


def get_deepseek_client() -> DeepSeekClient:
    global _client
    if _client is None:
        _client = DeepSeekClient()
    return _client


def reset_deepseek_client() -> None:
    """测试用：清空单例。"""
    global _client
    _client = None
