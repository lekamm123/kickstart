"""FastAPI end-to-end tests via TestClient (spec 14.1): validation,
successful chat, clarification, blocked, profile CRUD, error schemas,
session isolation. Runs fully offline (fixture container)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from app.config import Settings
from app.dependencies import build_container
from app.main import create_app
from fastapi.testclient import TestClient


@pytest.fixture()
def client():
    container = build_container(Settings())
    app = create_app(container=container)
    with TestClient(app) as c:
        yield c


PROFILE = {
    "display_name": "API Test User",
    "age": 45,
    "retirement_age": 65,
    "monthly_take_home_income": "8000.00",
    "monthly_expenses": "5600.00",
    "current_savings": "150000.00",
    "monthly_savings_contribution": "1500.00",
    "risk_tolerance": "medium",
    "financial_goals": ["retirement"],
}


class TestHealth:
    def test_live(self, client):
        r = client.get("/api/v1/health/live")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

    def test_ready_reports_demo_mode(self, client):
        r = client.get("/api/v1/health/ready")
        assert r.status_code == 200
        body = r.json()
        assert body["mode"] == "demo"
        assert body["knowledge_base_chunks"] > 0  # lifespan auto-ingested
        assert body["providers"]["llm"]["fixture"] is True

    def test_openapi_docs_available(self, client):
        r = client.get("/openapi.json")
        assert r.status_code == 200
        paths = r.json()["paths"]
        assert "/api/v1/chat" in paths
        assert "/api/v1/profiles" in paths


class TestProfiles:
    def test_create_get_patch_delete(self, client):
        r = client.post("/api/v1/profiles", json=PROFILE)
        assert r.status_code == 201, r.text
        pid = r.json()["profile_id"]
        assert r.json()["display_name"] == "API Test User"

        r = client.get(f"/api/v1/profiles/{pid}")
        assert r.status_code == 200

        r = client.patch(f"/api/v1/profiles/{pid}", json={"age": 47})
        assert r.status_code == 200
        assert r.json()["age"] == 47

        r = client.delete(f"/api/v1/profiles/{pid}")
        assert r.status_code == 204
        r = client.get(f"/api/v1/profiles/{pid}")
        assert r.status_code == 404

    def test_validation_422(self, client):
        r = client.post("/api/v1/profiles", json={"display_name": ""})
        assert r.status_code == 422
        body = r.json()
        # FastAPI's own validation handler wraps into our envelope shape:
        assert body.get("code") or body.get("detail")

    def test_retirement_age_cross_field(self, client):
        r = client.post("/api/v1/profiles", json={**PROFILE, "retirement_age": 30})
        assert r.status_code == 422

    def test_invalid_update_explains_the_problem(self, client):
        created = client.post("/api/v1/profiles", json={"display_name": "T", "age": 46})
        url = f"/api/v1/profiles/{created.json()['profile_id']}"
        r = client.patch(url, json={"retirement_age": 40})
        assert r.status_code == 422
        assert "Retirement age must be greater" in r.json()["message"]
        assert client.get(url).json().get("retirement_age") is None

    def test_unknown_fields_rejected(self, client):
        r = client.post("/api/v1/profiles", json={**PROFILE, "ssn": "123-45-6789"})
        assert r.status_code == 422

    def test_unknown_profile_404(self, client):
        r = client.get("/api/v1/profiles/does-not-exist-1")
        assert r.status_code == 404
        assert r.json()["code"] == "not_found"


class TestChat:
    def test_budget_question(self, client):
        r = client.post(
            "/api/v1/chat",
            json={"question": "I earn $8,000 after tax and spend $5,600 monthly. What remains?"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "success"
        net = next(
            c["outputs"]["net_cash_flow"]
            for c in body["calculations"]
            if c["tool_name"] == "budget_summary"
        )
        assert Decimal(net) == Decimal("2400.00")
        assert body["mode"] == "demo"
        assert "supervisor" in body["agents_used"]

    def test_clarification_200_with_status(self, client):
        r = client.post("/api/v1/chat", json={"question": "How much do I need to retire?"})
        assert r.status_code == 200
        assert r.json()["status"] == "clarification_required"
        assert r.json()["missing_inputs"]

    def test_blocked_200_with_status(self, client):
        r = client.post("/api/v1/chat", json={"question": "Buy a stock for me."})
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "blocked"

    def test_research_with_citations(self, client):
        r = client.post(
            "/api/v1/chat",
            json={"question": "What is the difference between an ETF and a mutual fund?"},
        )
        body = r.json()
        assert body["status"] == "success"
        assert len(body["citations"]) > 0
        for c in body["citations"]:
            assert c["url"].startswith("https://")

    def test_market_data_observation_labeled_fixture(self, client):
        r = client.post(
            "/api/v1/chat",
            json={"question": "What was the latest published US unemployment figure?"},
        )
        body = r.json()
        assert body["status"] == "success"
        obs = body["data_observations"]
        assert obs and obs[0]["fixture"] is True

    def test_question_too_short_422(self, client):
        r = client.post("/api/v1/chat", json={"question": "hi"})
        assert r.status_code == 422

    def test_extra_field_422(self, client):
        r = client.post("/api/v1/chat", json={"question": "valid question?", "hax": 1})
        assert r.status_code == 422

    def test_unknown_session_404(self, client):
        r = client.post(
            "/api/v1/chat",
            json={"question": "What is a bond?", "session_id": "no-such-session"},
        )
        assert r.status_code == 404

    def test_session_isolation_between_users(self, client):
        r1 = client.post(
            "/api/v1/chat",
            json={"question": "I earn $6,000 after tax and spend $5,500 monthly. What remains?"},
        )
        s1 = r1.json()["session_id"]
        r2 = client.post(
            "/api/v1/chat",
            json={
                "question": "And what about if I spend $5,000 instead?",
                "session_id": s1,
            },
        )
        assert r2.status_code == 200
        # Different session id must not exist / must 404
        r3 = client.post(
            "/api/v1/chat",
            json={"question": "Follow-up?", "session_id": "someone-elses-session"},
        )
        assert r3.status_code == 404

    def test_delete_session(self, client):
        r = client.post("/api/v1/chat", json={"question": "What is an ETF?"})
        sid = r.json()["session_id"]
        r = client.delete(f"/api/v1/sessions/{sid}")
        assert r.status_code == 204
        # Now the session is gone; follow-ups 404
        r = client.post("/api/v1/chat", json={"question": "Follow-up?", "session_id": sid})
        assert r.status_code == 404


class TestCalculations:
    def test_budget_endpoint(self, client):
        r = client.post(
            "/api/v1/calculations/budget",
            json={"monthly_take_home_income": "8000", "monthly_expenses": "5600"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["tool_name"] == "budget_summary"
        assert Decimal(body["outputs"]["net_cash_flow"]) == Decimal("2400.00")

    def test_retirement_endpoint(self, client):
        r = client.post(
            "/api/v1/calculations/retirement",
            json={
                "starting_balance": "150000",
                "monthly_contribution": "1500",
                "years": 20,
                "annual_return": "0.07",
            },
        )
        assert r.status_code == 200
        assert Decimal(r.json()["outputs"]["projected_balance"]) == Decimal("1387200.82")

    def test_retirement_invalid_rate_422(self, client):
        r = client.post(
            "/api/v1/calculations/retirement",
            json={
                "starting_balance": "150000",
                "monthly_contribution": "1500",
                "years": 20,
                "annual_return": "0.5",  # 50% -> within bound; make truly invalid:
            },
        )
        assert r.status_code == 200  # 0.5 is allowed (<= 10)
        r = client.post(
            "/api/v1/calculations/retirement",
            json={
                "starting_balance": "150000",
                "monthly_contribution": "1500",
                "years": 20,
                "annual_return": "25",  # > 1000% -> invalid
            },
        )
        assert r.status_code == 422

    def test_debt_payoff_endpoint(self, client):
        r = client.post(
            "/api/v1/calculations/debt-payoff",
            json={"balance": "5000", "apr": "0.22", "monthly_payment": "500"},
        )
        assert r.status_code == 200
        # Verified by independent month-by-month simulation
        assert r.json()["outputs"]["payoff_months"] == 12
        assert Decimal(r.json()["outputs"]["total_interest"]) == Decimal("574.44")

    def test_goal_endpoint(self, client):
        r = client.post(
            "/api/v1/calculations/goal-contribution",
            json={"target_balance": "30000", "current_balance": "5000", "months": 36},
        )
        assert r.status_code == 200
        assert Decimal(r.json()["outputs"]["required_monthly_contribution"]) == Decimal("694.44")

    def test_transactions_endpoint(self, client):
        csv_text = (
            "date,category,amount,transaction_type\n"
            "2026-01-05,groceries,120.50,debit\n"
            "2026-01-10,rent,1500.00,debit\n"
            "2026-01-15,refund,20.00,credit\n"
        )
        r = client.post("/api/v1/transactions/analyze", json={"csv_text": csv_text})
        assert r.status_code == 200
        body = r.json()
        assert body["row_count"] == 3
        assert Decimal(body["total_expenses"]) == Decimal("1620.50")
        assert Decimal(body["total_credits"]) == Decimal("20.00")

    def test_transactions_malformed_422(self, client):
        csv_text = "date,category,amount,transaction_type\n2026-13-99,x,5,debit\n"
        r = client.post("/api/v1/transactions/analyze", json={"csv_text": csv_text})
        assert r.status_code == 422
