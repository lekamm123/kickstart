"""What the OpenAI adapter sends, checked against a local stand-in for the API."""

import asyncio
import json

import httpx2  # the HTTP library that the OpenAI client uses
import pytest
from app.config import Settings
from app.llm.factory import create_llm
from app.llm.openai_provider import OpenAILLM
from pydantic import ValidationError


def _sent(monkeypatch, model, effort=""):
    """Ask one question and return the request that would have gone to OpenAI."""
    seen = []

    async def reply(_self, request, **_options):
        seen.append((request.url.path, json.loads(request.content)))
        message = {"role": "assistant", "content": "ok"}
        choice = {"index": 0, "message": message, "finish_reason": "stop"}
        body = {"id": "x", "object": "chat.completion", "created": 0, "model": model}
        return httpx2.Response(200, json={**body, "choices": [choice]}, request=request)

    monkeypatch.setattr(httpx2.AsyncClient, "send", reply)
    llm = OpenAILLM(
        api_key="test", model=model, base_url="http://openai.test/v1", reasoning_effort=effort
    )
    answer = asyncio.run(llm.complete(role="synthesis", system="s", user="u"))
    assert answer.text == "ok"
    [(path, payload)] = seen
    assert path == "/v1/chat/completions"
    return payload


@pytest.mark.parametrize("model", ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6-luna", "o3"])
def test_reasoning_models_get_an_effort_and_no_temperature(monkeypatch, model):
    payload = _sent(monkeypatch, model, "low")
    assert payload["model"] == model
    assert payload["reasoning_effort"] == "low"
    assert "temperature" not in payload


def test_no_effort_is_sent_when_none_is_set(monkeypatch):
    assert "reasoning_effort" not in _sent(monkeypatch, "gpt-6.3-astra", None)


@pytest.mark.parametrize("model", ["gpt-4.1-mini", "llama3.1"])
def test_other_models_keep_the_fixed_temperature(monkeypatch, model):
    payload = _sent(monkeypatch, model, "low")
    assert payload["temperature"] == 0.0
    assert "reasoning_effort" not in payload


def test_the_effort_comes_from_the_settings(monkeypatch):
    used = {}
    monkeypatch.setattr("app.llm.factory.OpenAILLM", lambda **kwargs: used.update(kwargs))
    monkeypatch.setattr("app.llm.factory.ObservedLLM", lambda llm: llm)
    live = {"app_mode": "live", "llm_provider": "openai", "openai_api_key": "test"}
    create_llm(Settings(_env_file=None, **live, openai_reasoning_effort="low"))
    assert used["reasoning_effort"] == "low"


def test_an_unknown_effort_is_refused():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, openai_reasoning_effort="lots")
