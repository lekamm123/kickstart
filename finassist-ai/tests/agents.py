"""Runs one specialist on its own, with only the services that test needs."""

from __future__ import annotations

from types import SimpleNamespace

from app.agents.base import AgentRequest, BaseAgent


async def run_agent(agent: type[BaseAgent], question: str = "", parameters=None, **services):
    request = AgentRequest(question=question, parameters=parameters or {})
    return await agent(SimpleNamespace(**services)).run(request)
