"""Financial research specialist (spec 5): grounded answers + market data.

Answers educational questions from retrieved knowledge-base chunks and, when
the task requires it, attaches economic observations from the configured
provider. Citations are built from the chunks actually retrieved; the
output guardrail later verifies every citation id (FR-08).
"""

from __future__ import annotations

import re

from app.agents.base import AgentRequest, BaseAgent
from app.integrations.base import ProviderUnavailableError, RateLimitError
from app.integrations.freshness import stale_warnings
from app.models.agent import AgentResult, AgentStatus
from app.models.evidence import Citation, MarketObservation
from app.observability.logging import log_event

# FRED series resolution for natural-language economic questions (US focus).
_SERIES_HINTS: list[tuple[str, str]] = [
    (r"unemploy", "UNRATE"),
    (r"cpi|inflation|consumer price", "CPIAUCSL"),
    (r"fed funds|federal funds|interest rate", "FEDFUNDS"),
    (r"treasury|10[- ]year|bond yield", "DGS10"),
    (r"gdp|economic growth", "GDPC1"),
]
# GDPC1 is the size of the economy. How fast it grows is a series of its own.
GDP_GROWTH_SERIES = "A191RL1Q225SBEA"
GDP_GROWTH_NOTE = "This is the change from the previous quarter, stated as an annual rate."
_GDP_GROWTH = re.compile(
    r"\b(?:gdp|economy|economic)\b.*\b(?:grow|expand|shr[iu]nk|contract)"
    r"|\b(?:grow|expand|shr[iu]nk|contract)\w*\b.*\b(?:gdp|economy)\b"
)


def resolve_series_ids(question: str) -> list[str]:
    """The series that answer the question, most relevant first."""
    q = question.lower()
    series = next((s for pattern, s in _SERIES_HINTS if re.search(pattern, q)), None)
    if series in (None, "GDPC1") and _GDP_GROWTH.search(q):
        return [GDP_GROWTH_SERIES, "GDPC1"]
    return [series] if series else []


class ResearchAgent(BaseAgent):
    name = "research"

    async def handle(self, request: AgentRequest) -> AgentResult:
        """Retrieve, optionally fetch data, and answer grounded."""
        question, parameters = request.question, request.parameters
        warnings: list[str] = []
        observations: list[MarketObservation] = []
        citations: list[Citation] = []
        findings: list[str] = []
        source_figures: list[str] = []

        # --- optional market data leg
        use_data = bool(parameters.get("use_market_data"))
        series_ids = resolve_series_ids(question) if use_data else []
        if use_data and not series_ids:
            warnings.append(
                "The question requests economic data but no supported series could be "
                "identified; answered educationally instead."
            )
        for series_id in series_ids:
            try:
                obs = await self.services.economic_data.economic_series(series_id, limit=1)
                if obs:
                    if series_id == GDP_GROWTH_SERIES:
                        obs = [
                            o.model_copy(update={"notes": [*o.notes, GDP_GROWTH_NOTE]}) for o in obs
                        ]
                    observations.extend(obs)
                    warnings.extend(stale_warnings(obs))
                else:
                    warnings.append(f"No observations returned for series {series_id}.")
            except (ProviderUnavailableError, RateLimitError) as exc:
                log_event(
                    "provider_error", provider="economic_data", error_class=type(exc).__name__
                )
                warnings.append(
                    f"Economic data provider unavailable ({exc}); showing educational "
                    "information without a current observation."
                )

        # --- retrieval leg
        chunks, problems = await self.retrieve(question)
        warnings.extend(problems)
        if chunks:
            told = await self.explain(question, chunks, observations=observations)
            findings.append(told.text)
            citations.extend(told.citations)
            source_figures = told.figures
            warnings.extend(told.warnings)
        else:
            findings.append(
                "The knowledge base does not contain sufficiently relevant "
                "information to answer this question."
            )

        # --- market data in findings (with provenance + fixture labeling)
        if observations:
            # The figure answers the question, so it goes before the background reading.
            data_findings: list[str] = []
            for o in observations:
                label = (
                    "labeled FIXTURE data for offline demonstration"
                    if o.fixture
                    else "live provider data"
                )
                data_findings += [
                    f"Most recent observation for series {o.series_or_symbol} "
                    f"({o.provider}): {o.value} {o.unit}, as of {o.observed_at} "
                    f"({label}). Source: {o.source_url}.",
                    *o.notes,
                ]
            findings = data_findings + findings

        status: AgentStatus = "success" if findings else "partial"
        return self.result(
            status,
            findings=findings,
            citations=citations,
            data_observations=observations,
            source_figures=source_figures,
            warnings=warnings,
        )
