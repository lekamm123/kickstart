"""Tax education specialist: account types and tax concepts, never tax advice."""

from __future__ import annotations

from app.agents.base import AgentRequest, BaseAgent
from app.models.agent import AgentResult

NOT_ADVICE = (
    "This is general tax education, not tax advice. Rules and limits change and depend on your "
    "situation, so check irs.gov or ask a qualified tax professional."
)


class TaxAgent(BaseAgent):
    name = "tax"

    async def handle(self, request: AgentRequest) -> AgentResult:
        return await self.answer_from_sources(
            request.question,
            nothing_found="The knowledge base does not contain enough information to answer this "
            "tax question.",
            closing=[NOT_ADVICE],
        )
