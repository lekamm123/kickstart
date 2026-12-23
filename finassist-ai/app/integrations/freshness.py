"""Decides whether an external figure is older than its release schedule allows.

FRED dates an observation by the start of its period and publishes it weeks
later, so a current figure can look old. Each limit is the greatest normal age:
a monthly figure stays current until its successor is released, about 75 days
after its own date. The limits add a margin for delayed releases.
"""

from __future__ import annotations

from datetime import UTC, date, datetime

from app.models.evidence import MarketObservation

_MONTHLY = 100
MAX_AGE_DAYS = {
    "UNRATE": _MONTHLY,
    "CPIAUCSL": _MONTHLY,
    "FEDFUNDS": _MONTHLY,
    "DGS10": 10,  # daily, with weekends and holidays
    "GDPC1": 250,  # quarterly
    "A191RL1Q225SBEA": 250,
}
DEFAULT_SERIES_MAX_AGE_DAYS = 400  # unknown schedule: could be annual
QUOTE_MAX_AGE_DAYS = 7


def is_stale(observed_at: str | None, max_age_days: int, *, today: date | None = None) -> bool:
    """True when the figure is too old, or its date is missing or unreadable."""
    try:
        observed = date.fromisoformat(observed_at or "")
    except ValueError:
        return True
    return ((today or datetime.now(UTC).date()) - observed).days > max_age_days


def series_max_age(series_id: str) -> int:
    return MAX_AGE_DAYS.get(series_id, DEFAULT_SERIES_MAX_AGE_DAYS)


def stale_warnings(observations: list[MarketObservation]) -> list[str]:
    """One user-facing warning for each outdated figure."""
    return [
        f"The {o.series_or_symbol} figure is dated {o.observed_at or 'unknown'} and may be out "
        "of date. Check the source for a newer one."
        for o in observations
        if o.stale
    ]
