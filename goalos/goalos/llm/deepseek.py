"""DeepSeek API 客户端：Life Goal / Agent Loop / 解析与合成的唯一 LLM 通道。"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from goalos.config import settings
from goalos.observability.execution import ModelError, operation, record_usage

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


def _close_truncated_json(text: str) -> str:
    """只保留已经闭合的值，再补上未闭合的括号。半截字符串整段丢掉。"""
    in_str = False
    esc = False
    last = 0
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "}]":
            last = i + 1
        elif ch == ",":
            last = i
    body = re.sub(r"[,:\s]+$", "", text[:last])
    stack: list[str] = []
    in_str = False
    esc = False
    for ch in body:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            stack.append("}")
        elif ch == "[":
            stack.append("]")
        elif ch in "}]" and stack and stack[-1] == ch:
            stack.pop()
    return body + "".join(reversed(stack))


def _as_object(data: Any) -> dict[str, Any]:
    return data if isinstance(data, dict) else {"value": data}


def _loads_json_loose(content: str) -> dict[str, Any]:
    text = (content or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    try:
        return _as_object(json.loads(text))
    except json.JSONDecodeError as first:
        blob = text
        found = re.search(r"\{[\s\S]*", text)
        if found:
            blob = found.group(0)
            try:
                return _as_object(json.loads(blob))
            except json.JSONDecodeError as exc:
                first = exc
        cut = blob if "Unterminated string" in first.msg else blob[: first.pos or 0]
        try:
            return _as_object(json.loads(_close_truncated_json(cut)))
        except json.JSONDecodeError:
            raise first from None


class DeepSeekClient:
    """OpenAI 兼容协议调用 DeepSeek；功能层不得绕过此客户端。"""

    def __init__(self) -> None:
        require_deepseek_configured()
        from openai import AsyncOpenAI

        self.api_key = settings.resolved_deepseek_api_key
        self.base_url = settings.resolved_deepseek_base_url
        self.model = settings.resolved_deepseek_model
        self.client = AsyncOpenAI(api_key=self.api_key, base_url=self.base_url, timeout=65, max_retries=0)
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
        model: str | None = None,
    ) -> dict[str, Any]:
        with operation("model.structured", "正在整理并生成内容", kind="generation", model=model or self.model) as out:
            resp = await self.client.chat.completions.create(
                model=model or self.model,
                messages=[
                    {"role": "system", "content": system + " Respond with a single JSON object only."},
                    {"role": "user", "content": user},
                ],
                response_format={"type": "json_object"},
                extra_body={"thinking": {"type": "disabled"}},
                temperature=temperature,
                max_tokens=max_tokens,
            )
            record_usage(out, resp)
            if not resp.choices or not resp.choices[0].message.content or resp.choices[0].finish_reason == "length":
                raise ModelError("empty or truncated structured response")
            data = _loads_json_loose(resp.choices[0].message.content)
            if not data:
                raise ModelError("empty structured response")
            return data

    async def select_tool(self, system: str, user: str, tools: list) -> tuple[str, str, dict]:
        with operation("model.select_tool", "正在思考，分析目标与已有条件", kind="generation", model=self.model) as out:
            res = await self.client.chat.completions.create(
                model=self.model, temperature=0.1, max_tokens=2400,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                tools=tools, tool_choice="auto", extra_body={"thinking": {"type": "disabled"}},
            )
            record_usage(out, res)
            calls = res.choices[0].message.tool_calls if res.choices else []
            if not calls or len(calls) != 1 or res.choices[0].finish_reason == "length":
                raise ModelError("one complete tool call required")
            call = calls[0]
            if call.function.name not in {t["function"]["name"] for t in tools}:
                raise ModelError("unregistered tool")
            out["tool"] = call.function.name
            out["summary"] = {
                "answer_chat": "回答追问，保留文档",
                "request_user_input": "需要补充条件",
                "prepare_task": "可以直接生成",
            }.get(call.function.name, "")
            args = json.loads(call.function.arguments)
            if not isinstance(args, dict):
                raise ModelError("invalid tool arguments")
            return call.id, call.function.name, args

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
