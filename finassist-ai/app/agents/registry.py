"""The nine specialists. To add one, write its class, list it here and add its name to
``AgentName`` in ``app/models/agent.py``."""

from __future__ import annotations

from app.agents.base import AgentServices, BaseAgent
from app.agents.budget import BudgetAgent
from app.agents.debt_goals import DebtGoalsAgent
from app.agents.investment import InvestmentAgent
from app.agents.market import MarketAgent
from app.agents.news import NewsAgent
from app.agents.portfolio import PortfolioAgent
from app.agents.research import ResearchAgent
from app.agents.retirement import RetirementAgent
from app.agents.tax import TaxAgent

SPECIALISTS: tuple[type[BaseAgent], ...] = (
    BudgetAgent,
    RetirementAgent,
    ResearchAgent,
    InvestmentAgent,
    DebtGoalsAgent,
    PortfolioAgent,
    MarketAgent,
    NewsAgent,
    TaxAgent,
)


def build_specialists(services: AgentServices) -> dict[str, BaseAgent]:
    return {agent.name: agent(services) for agent in SPECIALISTS}
