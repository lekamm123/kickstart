"""Request rate and concurrency limits, through the real API."""

from __future__ import annotations

import asyncio
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from app.api import limits
from app.config import Settings
from app.main import create_app
from app.services.chat_service import ChatService
from fastapi.testclient import TestClient

BUDGET = {"monthly_take_home_income": "8000", "monthly_expenses": "5600"}
QUESTION = {"question": "I earn $8,000 after tax and spend $5,600 monthly. What remains?"}


@pytest.fixture()
def make_client():
    clients = []

    def _make(**settings) -> TestClient:
        client = TestClient(create_app(settings=Settings(**settings)))
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for client in clients:
        client.__exit__(None, None, None)


def _calculate(client):
    return client.post("/api/v1/calculations/budget", json=BUDGET)


def test_excess_requests_get_429_then_recover(make_client, monkeypatch):
    client = make_client(rate_limit_per_minute=2)
    assert [_calculate(client).status_code for _ in range(2)] == [200, 200]

    rejected = client.post(
        "/api/v1/calculations/budget", json=BUDGET, headers={"Origin": "http://localhost:8501"}
    )
    assert rejected.status_code == 429
    assert 1 <= int(rejected.headers["Retry-After"]) <= 60
    assert rejected.headers["access-control-allow-origin"] == "http://localhost:8501"
    assert rejected.json()["code"] == "rate_limited"
    assert rejected.json()["retryable"] is True
    # Health checks must keep working while a client is limited.
    assert client.get("/api/v1/health/ready").status_code == 200

    monkeypatch.setattr(limits, "WINDOW_SECONDS", 0.0)
    assert _calculate(client).status_code == 200


def test_clients_are_counted_separately():
    window = limits.SlidingWindow(1)
    assert window.retry_after("a") is None
    assert window.retry_after("b") is None
    assert window.retry_after("a") is not None


def test_zero_turns_the_limits_off(make_client):
    client = make_client(rate_limit_per_minute=0, max_concurrent_chats=0)
    assert {_calculate(client).status_code for _ in range(70)} == {200}
    assert client.post("/api/v1/chat", json=QUESTION).status_code == 200


def test_busy_assistant_rejects_then_accepts(make_client, monkeypatch):
    client = make_client(max_concurrent_chats=1)
    started, release = threading.Event(), threading.Event()
    real_handle = ChatService.handle

    async def slow_handle(self, request):
        started.set()
        assert await asyncio.to_thread(release.wait, 10)
        return await real_handle(self, request)

    monkeypatch.setattr(ChatService, "handle", slow_handle)
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(client.post, "/api/v1/chat", json=QUESTION)
        try:
            assert started.wait(10)
            busy = client.post("/api/v1/chat", json=QUESTION)
            assert _calculate(client).status_code == 200  # only chats are limited
        finally:
            release.set()
        assert busy.status_code == 429
        assert first.result(10).status_code == 200
    assert client.post("/api/v1/chat", json=QUESTION).status_code == 200
