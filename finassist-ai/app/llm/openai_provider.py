"""OpenAI chat models through LangChain (live mode only)."""

from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from app.llm.provider import BaseLLM, LLMError, LLMResponse


class OpenAILLM(BaseLLM):
    """Calls the configured model. Never falls back to the fixture."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        super().__init__(name="openai")
        if not api_key:
            raise LLMError("OpenAI provider selected but OPENAI_API_KEY is empty")
        if not model:
            raise LLMError("OpenAI provider selected but OPENAI_MODEL is empty")
        self._model = model
        self._chat: Any = ChatOpenAI(
            model=model,
            api_key=SecretStr(api_key),
            base_url=base_url,
            timeout=timeout_seconds,
            temperature=0.0,
        )

    async def complete(self, *, role: str, system: str, user: str) -> LLMResponse:
        try:
            message = await self._chat.ainvoke([("system", system), ("human", user)])
        except Exception as exc:
            raise LLMError(f"OpenAI request failed: {exc}") from exc

        if not isinstance(message.content, str) or not message.content:
            raise LLMError("OpenAI returned empty content")
        usage = message.usage_metadata or {}
        return LLMResponse(
            text=message.content,
            provider="openai",
            model=self._model,
            fixture=False,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )
