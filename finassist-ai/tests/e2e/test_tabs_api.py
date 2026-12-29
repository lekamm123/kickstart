"""Routes behind the Portfolio, Markets and Knowledge tabs."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import Settings
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(settings=Settings(_env_file=None))) as c:
        yield c


def test_portfolio_from_csv_can_be_sent_back_with_a_question(client):
    csv_text = Path("data/sample_portfolio.csv").read_text(encoding="utf-8")
    body = client.post("/api/v1/portfolio/analyze", json={"csv_text": csv_text}).json()
    assert body["calculation"]["outputs"]["holding_count"] == 6
    assert all(q["fixture"] for q in body["quotes"])
    chat = {"question": "Is my portfolio diversified?", "holdings": body["holdings"]}
    answer = client.post("/api/v1/chat", json=chat).json()
    assert answer["status"] == "success"
    assert answer["calculations"][0]["outputs"] == body["calculation"]["outputs"]


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"csv_text": "symbol,value\nAAPL,abc\n"},
        {"holdings": [{"symbol": "ZZZZ", "shares": "3"}]},
        {"holdings": [{"symbol": "AAPL", "value": "-1"}]},
    ],
)
def test_bad_portfolios_are_422(client, payload):
    assert client.post("/api/v1/portfolio/analyze", json=payload).status_code == 422


def test_quote(client):
    body = client.get("/api/v1/market/quotes/aapl").json()
    assert body["quote"]["series_or_symbol"] == "AAPL"
    assert body["change"]["outputs"]["change_percent"] == "1.20"
    assert client.get("/api/v1/market/quotes/ZZZZ").status_code == 503
    assert client.get("/api/v1/market/quotes/A%20B").status_code == 422


def test_indicators_and_news(client):
    body = client.get("/api/v1/market/indicators").json()
    assert len(body["indicators"]) == 5
    assert body["unavailable"] == []
    news = client.get("/api/v1/market/news", params={"topic": "inflation"}).json()
    assert 0 < len(news) <= 5


def test_knowledge(client):
    listed = client.get("/api/v1/knowledge/articles").json()
    assert len(listed) >= 50
    article = client.get("/api/v1/knowledge/articles/roth-ira-rules").json()
    assert "five years" in article["text"]
    assert article["official_links"][0].startswith("https://www.irs.gov/")
    assert client.get("/api/v1/knowledge/articles/..%2F..%2F.env").status_code == 404
    hits = client.get("/api/v1/knowledge/search", params={"q": "wash sale"}).json()
    assert hits[0]["document_id"] == "wash-sales"


def test_price_history(client):
    body = client.get("/api/v1/market/quotes/aapl/history").json()
    assert body["history"]["fixture"] is True
    assert len(body["trend"]["outputs"]["line"]) == 100
    assert "SAMPLE" in body["explanation"]
    assert client.get("/api/v1/market/quotes/ZZZZ/history").status_code == 503


def test_indicator_history_is_oldest_first(client):
    rows = client.get("/api/v1/market/indicators/UNRATE/history").json()
    dates = [r["observed_at"] for r in rows]
    assert len(dates) == 12
    assert dates == sorted(dates)
    assert all(r["fixture"] for r in rows)
    assert client.get("/api/v1/market/indicators/SECRET/history").status_code == 404


def test_glossary(client):
    terms = client.get("/api/v1/knowledge/glossary").json()
    names = [t["term"] for t in terms]
    assert len(names) >= 60
    assert names == sorted(set(names), key=str.casefold)
    articles = {a["document_id"] for a in client.get("/api/v1/knowledge/articles").json()}
    assert {t["article"] for t in terms if t["article"]} <= articles
