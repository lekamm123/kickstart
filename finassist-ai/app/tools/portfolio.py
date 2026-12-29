"""Portfolio diversification and risk, from holdings the user supplies.

The concentration and risk labels follow simple teaching thresholds, listed in the
result's assumptions. They describe a portfolio and never say what to buy or sell.
"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.errors import AppValidationError
from app.guardrails.pii import mask_pii
from app.tools.securities import (
    FEES_CHECKED,
    NOT_TICKERS,
    SECURITIES,
    AssetClass,
    Kind,
    expense_ratio,
    names_to_tickers,
)

HUNDRED = Decimal(100)
MAX_HOLDINGS = 100
_SYMBOL = r"[A-Z][A-Z0-9.\-]{0,9}"
_SINGLE_COMPANY_HIGH = Decimal(20)
_SINGLE_COMPANY_MODERATE = Decimal(10)
_STOCKS_HIGHER = Decimal(80)
_STOCKS_MODERATE = Decimal(40)
_UNKNOWN_LIMIT = Decimal(20)
# The diversification score: up to 60 points for not depending on one company, and up to 40
# for spreading over kinds of assets. Three equal kinds earn all 40.
_COMPANY_POINTS = Decimal(60)
_MIX_POINTS = Decimal(40)
_NO_COMPANY_POINTS_FROM = Decimal(50)
_FULL_MIX = Decimal(2) / 3

ASSET_CLASS_NAMES = {
    "us_stock": "US stocks",
    "international_stock": "international stocks",
    "bond": "bonds",
    "cash": "cash",
    "real_estate": "real estate",
    "other": "other assets",
    "unclassified": "unclassified holdings",
}


class Holding(BaseModel):
    """One position. It needs a value, a share of the portfolio, or a number of shares."""

    model_config = ConfigDict(extra="forbid")

    symbol: str = Field(pattern=rf"^{_SYMBOL}$")
    value: Decimal | None = Field(default=None, gt=0, le=Decimal("1e12"))
    weight_percent: Decimal | None = Field(default=None, gt=0, le=100)
    shares: Decimal | None = Field(default=None, gt=0, le=Decimal("1e12"))
    price: Decimal | None = Field(default=None, gt=0, le=Decimal("1e9"))
    asset_class: AssetClass | None = None
    sector: str | None = Field(default=None, max_length=60)

    @field_validator("symbol", mode="before")
    @classmethod
    def _upper(cls, v: object) -> object:
        return v.strip().upper() if isinstance(v, str) else v

    @field_validator("sector")
    @classmethod
    def _mask_sector(cls, v: str | None) -> str | None:
        return mask_pii(v) if v else v  # free text, shown in the results

    @property
    def needs_price(self) -> bool:
        return self.value is None and self.weight_percent is None and self.price is None


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")

    symbol: str
    name: str
    amount: Decimal  # dollars, or percent when only weights were given
    weight_percent: Decimal
    asset_class: AssetClass | Literal["unclassified"]
    kind: Kind | Literal["unclassified"]
    sector: str
    expense_ratio_percent: Decimal | None = None  # None when the fund fee is not known


class PortfolioAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_value: Decimal | None  # None when only weights were given
    holding_count: int
    positions: list[Position]
    asset_classes: dict[str, Decimal]
    sectors: dict[str, Decimal]
    largest_symbol: str
    largest_weight_percent: Decimal
    largest_company_symbol: str | None
    largest_company_percent: Decimal
    single_company_percent: Decimal
    stock_percent: Decimal
    unclassified_percent: Decimal
    diversification_score: int | None  # 0 to 100; None when a holding is not recognized
    diversification: Literal["low", "moderate", "high", "unknown"]
    expense_ratio_percent: Decimal | None  # yearly fund fees as a share of the whole portfolio
    yearly_fund_cost: Decimal | None  # in dollars
    effective_holdings: Decimal
    concentration: Literal["low", "moderate", "high", "unknown"]
    risk_level: Literal["lower", "moderate", "higher", "unknown"]
    effect_of_20_percent_stock_fall: Decimal  # percent of the whole portfolio
    warnings: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


def _round(value: Decimal, step: str = "0.01") -> Decimal:
    return value.quantize(Decimal(step), rounding=ROUND_HALF_UP)


def _amounts(holdings: list[Holding]) -> tuple[list[Decimal], bool]:
    """Each holding's size, and whether the sizes are percentages."""
    if not holdings:
        raise AppValidationError("The portfolio has no holdings.")
    if len(holdings) > MAX_HOLDINGS:
        raise AppValidationError(f"A portfolio can have at most {MAX_HOLDINGS} holdings.")
    by_weight = [h.weight_percent is not None for h in holdings]
    if any(by_weight) and not all(by_weight):
        raise AppValidationError("Give every holding as a percentage, or none of them.")
    sizes: list[Decimal] = []
    for h in holdings:
        if h.weight_percent is not None:
            sizes.append(h.weight_percent)
        elif h.value is not None:
            sizes.append(h.value)
        elif h.shares is not None and h.price is not None:
            sizes.append(h.shares * h.price)
        else:
            raise AppValidationError(f"{h.symbol} needs a value, or shares and a price.")
    return sizes, all(by_weight)


def analyze_portfolio(holdings: list[Holding]) -> PortfolioAnalysis:
    """Weights, mix, concentration and a simple risk label."""
    sizes, by_weight = _amounts(holdings)
    warnings: list[str] = []

    merged: dict[str, tuple[Holding, Decimal]] = {}
    for holding, size in zip(holdings, sizes, strict=True):
        first, total = merged.get(holding.symbol, (holding, Decimal(0)))
        merged[holding.symbol] = (first, total + size)
    total = sum(sizes, Decimal(0))
    if by_weight and abs(total - HUNDRED) > 1:
        warnings.append(
            f"The percentages add up to {total.normalize():f}%, not 100%. "
            "They were scaled so that they do."
        )

    exact: dict[str, Decimal] = {}
    positions: list[Position] = []
    for symbol, (holding, size) in merged.items():
        known = SECURITIES.get(symbol)
        exact[symbol] = size / total * HUNDRED
        positions.append(
            Position(
                symbol=symbol,
                name=known.name if known else symbol,
                amount=_round(size),
                weight_percent=_round(exact[symbol]),
                asset_class=holding.asset_class or (known.asset_class if known else "unclassified"),
                kind=known.kind if known else "unclassified",
                sector=holding.sector or (known.sector if known else "Unclassified"),
                expense_ratio_percent=expense_ratio(symbol),
            )
        )
    positions.sort(key=lambda p: exact[p.symbol], reverse=True)

    classes: defaultdict[str, Decimal] = defaultdict(Decimal)
    sectors: defaultdict[str, Decimal] = defaultdict(Decimal)
    for p in positions:
        classes[p.asset_class] += exact[p.symbol]
        sectors[p.sector] += exact[p.symbol]

    companies = [p for p in positions if p.kind == "single_company"]
    largest_company = exact[companies[0].symbol] if companies else Decimal(0)
    unknown = sum((exact[p.symbol] for p in positions if p.kind == "unclassified"), Decimal(0))
    stocks = classes["us_stock"] + classes["international_stock"]
    if unknown:
        names = ", ".join(p.symbol for p in positions if p.kind == "unclassified")
        warnings.append(
            f"This tool does not recognize {names}, so it cannot tell whether they are single "
            "companies or funds. The labels may be incomplete."
        )

    if largest_company >= _SINGLE_COMPANY_HIGH:
        concentration = "high"
    elif unknown > _UNKNOWN_LIMIT:
        concentration = "unknown"
    elif largest_company >= _SINGLE_COMPANY_MODERATE:
        concentration = "moderate"
    else:
        concentration = "low"

    unclassified = classes["unclassified"]
    if stocks >= _STOCKS_HIGHER:
        risk = "higher"
    elif unclassified > _UNKNOWN_LIMIT:
        risk = "unknown"
    elif stocks >= _STOCKS_MODERATE:
        risk = "moderate"
    else:
        risk = "lower"

    score = None if unknown or unclassified else _score(largest_company, list(classes.values()))
    fee = _average_fee(positions, exact)
    if fee is None:
        no_fee = ", ".join(p.symbol for p in positions if p.expense_ratio_percent is None)
        warnings.append(f"Fund fees were left out, because the fee of {no_fee} is not known.")

    squares = sum(((w / HUNDRED) ** 2 for w in exact.values()), Decimal(0))
    return PortfolioAnalysis(
        total_value=None if by_weight else _round(total),
        holding_count=len(positions),
        positions=positions,
        asset_classes={k: _round(v) for k, v in classes.items() if v},
        sectors={k: _round(v) for k, v in sectors.items()},
        largest_symbol=positions[0].symbol,
        largest_weight_percent=positions[0].weight_percent,
        largest_company_symbol=companies[0].symbol if companies else None,
        largest_company_percent=_round(largest_company),
        single_company_percent=_round(sum((exact[p.symbol] for p in companies), Decimal(0))),
        stock_percent=_round(stocks),
        unclassified_percent=_round(unclassified),
        diversification_score=score,
        diversification=_score_label(score),
        expense_ratio_percent=None if fee is None else _round(fee, "0.001"),
        yearly_fund_cost=None if fee is None or by_weight else _round(total * fee / HUNDRED),
        effective_holdings=_round(1 / squares, "0.1"),
        concentration=concentration,  # type: ignore[arg-type]
        risk_level=risk,  # type: ignore[arg-type]
        effect_of_20_percent_stock_fall=_round(stocks / 5),
        warnings=warnings,
        assumptions=[
            "Concentration is called high when one company is 20% or more of the portfolio, and "
            "moderate from 10%",
            "Risk is called higher when stocks are 80% or more, moderate from 40%, and lower "
            "below that",
            "The diversification score gives up to 60 points for not depending on one company "
            "(none from 50% in one company) and up to 40 for spreading over kinds of assets, such "
            "as US stocks, international stocks and bonds. It is high from 70 and low below 40",
            "These limits are teaching rules, not official standards",
            f"Fund fees are the published expense ratios as checked on {FEES_CHECKED}. They can "
            "change. Shares of one company and cash have no expense ratio",
            "A fund counts as one holding, although it owns many securities that may overlap",
        ],
    )


def _score(largest_company: Decimal, classes: list[Decimal]) -> int:
    company = _COMPANY_POINTS * max(Decimal(0), 1 - largest_company / _NO_COMPANY_POINTS_FROM)
    spread = 1 - sum(((c / HUNDRED) ** 2 for c in classes), Decimal(0))
    return int(_round(company + _MIX_POINTS * min(Decimal(1), spread / _FULL_MIX), "1"))


def _score_label(score: int | None) -> Literal["low", "moderate", "high", "unknown"]:
    if score is None:
        return "unknown"
    return "high" if score >= 70 else "moderate" if score >= 40 else "low"


def _average_fee(positions: list[Position], weights: dict[str, Decimal]) -> Decimal | None:
    """None when any fee is unknown: an average without it would look too low or too high."""
    total = Decimal(0)
    for p in positions:
        if p.expense_ratio_percent is None:
            return None
        total += p.expense_ratio_percent * weights[p.symbol] / HUNDRED
    return total


# ----------------------------------------------------------------- reading input

_COLUMNS = {
    "symbol": ("symbol", "ticker"),
    "shares": ("shares", "quantity", "qty"),
    "price": ("price", "last price", "current price"),
    "value": ("value", "market value", "current value", "amount"),
    "weight_percent": ("weight_percent", "weight", "percent", "allocation"),
    "asset_class": ("asset_class", "asset class"),
    "sector": ("sector",),
}


def parse_portfolio_csv(text: str) -> list[Holding]:
    """Read holdings. Every bad row is reported, and none is skipped silently."""
    reader = csv.DictReader(io.StringIO(text.strip()))
    headers = {(h or "").strip().lower(): h for h in reader.fieldnames or []}
    columns = {
        field: headers[name]
        for field, names in _COLUMNS.items()
        for name in reversed(names)
        if name in headers
    }
    if "symbol" not in columns or not {"shares", "value", "weight_percent"} & set(columns):
        raise AppValidationError(
            "The file needs a symbol column, and one of: shares, value or weight_percent."
        )
    holdings: list[Holding] = []
    errors: list[str] = []
    for line, row in enumerate(reader, start=2):
        cells = {f: str(row.get(h) or "").strip() for f, h in columns.items()}
        if not any(cells.values()):
            continue
        if len(holdings) >= MAX_HOLDINGS:
            raise AppValidationError(f"A portfolio can have at most {MAX_HOLDINGS} holdings.")
        try:
            for field in ("shares", "price", "value", "weight_percent"):
                if cells.get(field):
                    cells[field] = cells[field].replace("$", "").replace(",", "").rstrip("%")
                    Decimal(cells[field])
            holding = Holding.model_validate({k: v for k, v in cells.items() if v})
            if holding.needs_price and holding.shares is None:
                raise ValueError("no value, shares or percentage")
            holdings.append(holding)
        except (ValueError, InvalidOperation) as exc:
            errors.append(f"row {line}: {_reason(exc)}")
    if errors:
        raise AppValidationError(
            f"{len(errors)} row(s) could not be read.", details={"row_errors": errors}
        )
    if not holdings:
        raise AppValidationError("The file has no holdings.")
    return holdings


def _reason(exc: Exception) -> str:
    if isinstance(exc, InvalidOperation):
        return "a figure is not a number"
    errors = getattr(exc, "errors", None)
    if errors is None:
        return str(exc)
    return "; ".join(f"{e['loc'][0]}: {e['msg']}" for e in errors())


_PERCENT_FIRST = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+(?:(?:in|of|is|into)\s+)?([A-Z]{2,5})\b"
)
_PERCENT_LAST = re.compile(r"\b([A-Z]{2,5})\s*(?:\(|:|is|at|=)?\s*(\d+(?:\.\d+)?)\s*(?:%|percent)")
_DOLLARS = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)(k?)\s+(?:worth\s+)?(?:in|of)\s+([A-Z]{2,5})\b")
_SHARES = re.compile(
    r"(\d+(?:\.\d+)?)\s+(?:shares?\s+(?:of\s+)?([A-Z]{2,5})|([A-Z]{2,5})\s+shares?)\b"
)


def parse_portfolio_text(question: str) -> list[Holding]:
    """Holdings written in a question, such as "60% AAPL and 40% MSFT".

    Returns nothing when the amounts are given in more than one way.
    """
    text = names_to_tickers(question)
    percents = [(s, n) for n, s in _PERCENT_FIRST.findall(text)]
    if not percents:
        percents = _PERCENT_LAST.findall(text)
    dollars = [
        (s, str(Decimal(n.replace(",", "")) * (1000 if k else 1)))
        for n, k, s in _DOLLARS.findall(text)
    ]
    shares = [(a or b, n) for n, a, b in _SHARES.findall(text)]
    found = [
        (field, pairs)
        for field, pairs in (
            ("weight_percent", percents),
            ("value", dollars),
            ("shares", shares),
        )
        if pairs
    ]
    if len(found) != 1:
        return []
    field, pairs = found[0]
    try:
        return [
            Holding.model_validate({"symbol": s, field: n})
            for s, n in pairs
            if s not in NOT_TICKERS
        ]
    except ValueError:
        return []
