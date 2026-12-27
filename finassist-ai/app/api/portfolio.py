"""Portfolio analysis without a chat turn (Portfolio tab)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.agents.portfolio import portfolio_calculation, price_holdings
from app.api.chat import _container
from app.dependencies import AppContainer
from app.errors import AppValidationError
from app.models.chat import DISCLAIMER
from app.models.evidence import CalculationResult, MarketObservation
from app.tools.descriptions import describe_portfolio
from app.tools.portfolio import MAX_HOLDINGS, Holding, analyze_portfolio, parse_portfolio_csv

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


class PortfolioRequest(BaseModel):
    """Holdings as a list, or as the text of a CSV file."""

    model_config = ConfigDict(extra="forbid")

    holdings: list[Holding] | None = Field(default=None, min_length=1, max_length=MAX_HOLDINGS)
    csv_text: str | None = Field(default=None, min_length=5, max_length=200_000)

    @model_validator(mode="after")
    def _one_source(self) -> PortfolioRequest:
        if (self.holdings is None) == (self.csv_text is None):
            raise ValueError("send either holdings or csv_text")
        return self


class PortfolioResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    holdings: list[Holding]  # with prices filled in; send these back with a chat question
    summary: str
    calculation: CalculationResult
    quotes: list[MarketObservation]
    warnings: list[str]
    disclaimer: str = DISCLAIMER


@router.post("/analyze", response_model=PortfolioResponse, response_model_exclude_none=True)
async def analyze(
    request: PortfolioRequest, container: AppContainer = Depends(_container)
) -> PortfolioResponse:
    """Weights, asset mix, concentration and a risk label for the holdings."""
    given = (
        request.holdings
        if request.holdings is not None
        else parse_portfolio_csv(request.csv_text or "")
    )
    priced, quotes, unpriced = await price_holdings(given, container.stock_quotes)
    if unpriced:
        raise AppValidationError(
            f"No price is available for {', '.join(unpriced)}. Add a price or value column.",
            details={"missing_prices": unpriced},
        )
    analysis = analyze_portfolio(priced)
    calculation = portfolio_calculation(priced, analysis)
    quote_warnings = dict.fromkeys(q.warning for q in quotes if q.warning)
    return PortfolioResponse(
        holdings=priced,
        summary=describe_portfolio(calculation.outputs),
        calculation=calculation,
        quotes=quotes,
        warnings=[*quote_warnings, *analysis.warnings],
    )
