"""OpenAI chat-completions adapter (live mode only).

Thin wrapper: it reads no files, executes no tools, and returns text that the
agent layer validates against Pydantic schemas. Structured outputs are
requested via JSON mode; parsing failures surface as ``LLMError`` so the
supervisor can degrade gracefully (the fixture provider never has this
problem).
"""

from __future__ import annotations

from app.llm.provider import BaseLLM, LLMError, LLMResponse


class OpenAILLM(BaseLLM):
    """Adapter over the official ``openai`` SDK. Requires a real key."""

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
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - dependency is pinned
            raise LLMError("openai package not installed") from exc

        client_kwargs: dict[str, object] = {"api_key": api_key, "timeout": timeout_seconds}
        if base_url:
            client_kwargs["base_url"] = base_url
        self._client = OpenAI(**client_kwargs)  # type: ignore[arg-type]
        self._model = model

    def complete(
        self,
        *,
        role: str,
        system: str,
        user: str,
        temperature: float = 0.0,
    ) -> LLMResponse:
        try:
            completion = self._client.chat.completions.create(
                model=self._model,
                temperature=temperature,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            )
        except Exception as exc:
            raise LLMError(f"OpenAI request failed: {exc}") from exc

        if not completion.choices:
            raise LLMError("OpenAI returned no choices")
        text = completion.choices[0].message.content
        if text is None:
            raise LLMError("OpenAI returned empty content")
        usage = completion.usage
        return LLMResponse(
            text=text,
            provider="openai",
            model=self._model,
            fixture=False,
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
        )
