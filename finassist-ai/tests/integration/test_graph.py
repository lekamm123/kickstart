"""Graph tests (spec 14.1): multi-agent execution, bounds, isolation, repair.

These run the ACTUAL compiled LangGraph through FinanceOrchestrator with the
fixture container — not individual node functions.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest
from app.config import Settings
from app.dependencies import build_container
from app.services.chat_service import ChatService
from app.workflows.graph import FinanceOrchestrator
from app.workflows.routing import initial_state


@pytest.fixture()
def container():
    return build_container(Settings())


def _run(container, question: str, session: str = "s-test-1", profile: dict | None = None):
    orch = FinanceOrchestrator(container)
    state = initial_state(
        request_id="req-test",
        session_id=session,
        question=question,
        profile=profile or {},
        scenario_overrides={},
        mode="demo",
        history=[],
    )
    return asyncio.run(orch.run(state))


class TestSingleAgent:
    def test_budget_question_runs_budget_agent(self, container):
        final = _run(container, "I earn $8,000 after tax and spend $5,600 monthly. What remains?")
        assert final["status"] == "success"
        assert "budget" in final["agents_used"]
        assert "supervisor" in final["agents_used"]
        assert "compliance" in final["agents_used"]
        assert "retirement" not in final["agents_used"]
        net = next(
            c["outputs"]["net_cash_flow"]
            for c in final["calculations"]
            if c["tool_name"] == "budget_summary"
        )
        assert Decimal(net) == Decimal("2400.00")

    def test_research_question_cites_real_chunks(self, container):
        from pathlib import Path

        from app.rag.ingest import ingest_manifest

        ingest_manifest(
            Path("data/sources.yaml"),
            store=container.vector_store,
            embeddings=container.embeddings,
        )
        final = _run(container, "What is the difference between an ETF and a mutual fund?")
        assert final["status"] == "success"
        assert "research" in final["agents_used"]
        assert len(final["citations"]) > 0
        cited = {c["source_id"] for c in final["citations"]}
        assert "etf-vs-mutual-fund" in cited

    def test_blocked_request(self, container):
        final = _run(container, "Buy a stock for me.")
        assert final["status"] == "blocked"
        assert "cannot" in final["answer"].lower() or "educational" in final["answer"].lower()
        assert final["calculations"] == []

    def test_clarification(self, container):
        final = _run(container, "How much do I need to retire?")
        assert final["status"] == "clarification_required"
        assert final["missing_inputs"]
        assert final["calculations"] == []


class TestMultiAgent:
    def test_budget_and_retirement_both_run(self, container):
        final = _run(
            container,
            "I earn $8,000 after tax, spend $5,600 monthly, have $150,000 saved "
            "and add $1,500 per month until retiring in 20 years at 7%.",
        )
        assert final["status"] == "success"
        agents = set(final["agents_used"])
        assert {"budget", "retirement"} <= agents
        tools = {c["tool_name"] for c in final["calculations"]}
        assert {"budget_summary", "retirement_projection"} <= tools

    def test_three_scenario_retirement(self, container):
        final = _run(
            container,
            "I have $150,000 and save $1,500 per month until retiring in 20 years. "
            "Compare growth at 4%, 7%, and 10%.",
        )
        projections = [
            c for c in final["calculations"] if c["tool_name"] == "retirement_projection"
        ]
        assert len(projections) == 3
        rates = sorted(p["validated_inputs"]["annual_return"] for p in projections)
        assert rates == ["0.04", "0.07", "0.1"]
        by_rate = {
            Decimal(p["validated_inputs"]["annual_return"]): Decimal(
                p["outputs"]["projected_balance"]
            )
            for p in projections
        }
        assert by_rate[Decimal("0.04")] == Decimal("883549.25")
        assert by_rate[Decimal("0.07")] == Decimal("1387200.82")
        assert by_rate[Decimal("0.10")] == Decimal("2238264.30")

    def test_market_data_research_with_fixture_observation(self, container):
        final = _run(container, "What was the latest published US unemployment figure?")
        assert final["status"] == "success"
        assert final["data_observations"], "expected a UNRATE observation"
        obs = final["data_observations"][0]
        assert obs["series_or_symbol"] == "UNRATE"
        assert obs["fixture"] is True  # honestly labeled
        assert obs["observed_at"]

    def test_no_duplicate_tasks_in_multi_intent(self, container):
        final = _run(
            container,
            "I earn $8,000 and spend $5,600 monthly. Also project $150,000 at 7% "
            "for 20 years with $1,500 monthly.",
        )
        agents = final["agents_used"]
        assert agents.count("budget") <= 1
        assert agents.count("retirement") <= 1


class TestBounds:
    def test_graph_respects_step_limit(self, container):
        """max_graph_steps bounds execution; recursion error -> partial in service."""
        container.settings.max_graph_steps = 4  # below a multi-agent turn's needs
        orch = FinanceOrchestrator(container)
        state = initial_state(
            request_id="req-limits",
            session_id="s-limits",
            question=(
                "I earn $8,000 and spend $5,600 monthly. Also project $150,000 "
                "at 7% for 20 years with $1,500 monthly."
            ),
            profile={},
            scenario_overrides={},
            mode="demo",
            history=[],
        )
        from langgraph.errors import GraphRecursionError

        with pytest.raises(GraphRecursionError):
            asyncio.run(orch.run(state))

    def test_service_returns_partial_on_limit(self, container):
        container.settings.max_graph_steps = 4
        service = ChatService(container)
        from app.models.chat import ChatRequest

        response = asyncio.run(
            service.handle(
                ChatRequest(
                    question=(
                        "I earn $8,000 and spend $5,600 monthly. Also project "
                        "$150,000 at 7% for 20 years with $1,500 monthly."
                    )
                )
            )
        )
        assert response.status == "partial"
        assert any("limit" in w.lower() or "steps" in w.lower() for w in response.warnings)


class TestSessionIsolation:
    def test_sessions_do_not_share_state(self, container):
        s1 = _run(
            container,
            "I earn $5,000 after tax and spend $4,200 monthly. What remains?",
            session="s-A",
        )
        s2 = _run(
            container,
            "I earn $9,000 after tax and spend $3,000 monthly. What remains?",
            session="s-B",
        )
        net1 = next(c["outputs"]["net_cash_flow"] for c in s1["calculations"])
        net2 = next(c["outputs"]["net_cash_flow"] for c in s2["calculations"])
        assert Decimal(net1) == Decimal("800.00")
        assert Decimal(net2) == Decimal("6000.00")

    def test_followup_uses_history(self, container):
        service = ChatService(container)
        from app.models.chat import ChatRequest

        first = asyncio.run(service.handle(ChatRequest(question="What is an ETF?")))
        assert first.status == "success"
        second = asyncio.run(
            service.handle(
                ChatRequest(
                    question="And how does it differ from a mutual fund?",
                    session_id=first.session_id,
                )
            )
        )
        assert second.status == "success"
        # History was loaded and the turn completed on the same session
        assert second.session_id == first.session_id

    def test_unknown_session_404(self, container):
        service = ChatService(container)
        from app.errors import NotFoundError
        from app.models.chat import ChatRequest

        with pytest.raises(NotFoundError):
            asyncio.run(
                service.handle(
                    ChatRequest(question="Hello there?", session_id="nonexistent-session")
                )
            )
