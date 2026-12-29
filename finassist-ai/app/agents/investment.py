"""Investment education specialist: concepts and risks, from cited sources."""

from __future__ import annotations

from app.agents.base import AgentRequest, BaseAgent
from app.models.agent import AgentResult


class InvestmentAgent(BaseAgent):
    name = "investment"

    async def handle(self, request: AgentRequest) -> AgentResult:
        return await self.answer_from_sources(
            request.question,
            nothing_found="The knowledge base does not contain sufficiently relevant "
            "investment education material for this question.",
        )
