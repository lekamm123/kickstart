"""What the app knows about common ticker symbols.

A short hand-made list for teaching, not market data. A symbol that is missing is
reported as unclassified: nothing here is ever guessed.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Literal, NamedTuple

AssetClass = Literal["us_stock", "international_stock", "bond", "cash", "real_estate", "other"]
Kind = Literal["single_company", "fund", "cash"]


class Security(NamedTuple):
    name: str
    kind: Kind
    asset_class: AssetClass
    sector: str


# Yearly fund fees in percent, from each fund company's own pages or filings. They change.
FEES_CHECKED = "2026-12-28"
_FUND_FEES = {
    "VTI": "0.03",
    "VOO": "0.03",
    "SPY": "0.0945",
    "IVV": "0.03",
    "QQQ": "0.18",
    "IWM": "0.19",
    "VXUS": "0.05",
    "VEA": "0.03",
    "VWO": "0.06",
    "BND": "0.03",
    "AGG": "0.03",
    "VNQ": "0.13",
}


def expense_ratio(symbol: str) -> Decimal | None:
    """The yearly fund fee in percent, or None when it is not known.

    A share of one company, or cash, is not a fund and has no such fee.
    """
    known = SECURITIES.get(symbol)
    if known is None:
        return None
    if known.kind != "fund":
        return Decimal(0)
    fee = _FUND_FEES.get(symbol)
    return Decimal(fee) if fee else None


SECURITIES: dict[str, Security] = {
    # Funds hold many securities, so their sector is "Broad market" unless they focus on one.
    "VTI": Security("Vanguard Total Stock Market ETF", "fund", "us_stock", "Broad market"),
    "VOO": Security("Vanguard S&P 500 ETF", "fund", "us_stock", "Broad market"),
    "SPY": Security("SPDR S&P 500 ETF Trust", "fund", "us_stock", "Broad market"),
    "IVV": Security("iShares Core S&P 500 ETF", "fund", "us_stock", "Broad market"),
    "QQQ": Security("Invesco QQQ Trust", "fund", "us_stock", "Technology-heavy index"),
    "IWM": Security("iShares Russell 2000 ETF", "fund", "us_stock", "Small companies"),
    "VXUS": Security(
        "Vanguard Total International Stock ETF", "fund", "international_stock", "Broad market"
    ),
    "VEA": Security(
        "Vanguard FTSE Developed Markets ETF", "fund", "international_stock", "Broad market"
    ),
    "VWO": Security(
        "Vanguard FTSE Emerging Markets ETF", "fund", "international_stock", "Broad market"
    ),
    "BND": Security("Vanguard Total Bond Market ETF", "fund", "bond", "Broad market"),
    "AGG": Security("iShares Core U.S. Aggregate Bond ETF", "fund", "bond", "Broad market"),
    "VNQ": Security("Vanguard Real Estate ETF", "fund", "real_estate", "Real estate"),
    "CASH": Security("Cash", "cash", "cash", "Cash"),
    "AAPL": Security("Apple", "single_company", "us_stock", "Technology"),
    "MSFT": Security("Microsoft", "single_company", "us_stock", "Technology"),
    "NVDA": Security("Nvidia", "single_company", "us_stock", "Technology"),
    "GOOGL": Security("Alphabet (Google)", "single_company", "us_stock", "Communication"),
    "GOOG": Security("Alphabet (Google)", "single_company", "us_stock", "Communication"),
    "META": Security("Meta Platforms", "single_company", "us_stock", "Communication"),
    "DIS": Security("Walt Disney", "single_company", "us_stock", "Communication"),
    "AMZN": Security("Amazon", "single_company", "us_stock", "Consumer"),
    "TSLA": Security("Tesla", "single_company", "us_stock", "Consumer"),
    "WMT": Security("Walmart", "single_company", "us_stock", "Consumer"),
    "KO": Security("Coca-Cola", "single_company", "us_stock", "Consumer"),
    "JNJ": Security("Johnson & Johnson", "single_company", "us_stock", "Health care"),
    "PFE": Security("Pfizer", "single_company", "us_stock", "Health care"),
    "JPM": Security("JPMorgan Chase", "single_company", "us_stock", "Financial"),
    "BAC": Security("Bank of America", "single_company", "us_stock", "Financial"),
    "XOM": Security("Exxon Mobil", "single_company", "us_stock", "Energy"),
}

# Names a beginner is likely to type instead of the ticker.
_NAMES = {
    "apple": "AAPL",
    "microsoft": "MSFT",
    "nvidia": "NVDA",
    "google": "GOOGL",
    "alphabet": "GOOGL",
    "amazon": "AMZN",
    "tesla": "TSLA",
    "walmart": "WMT",
    "coca-cola": "KO",
    "johnson & johnson": "JNJ",
    "pfizer": "PFE",
    "exxon": "XOM",
}
_NAME = re.compile(r"\b(" + "|".join(map(re.escape, _NAMES)) + r")\b(?:'s)?", re.IGNORECASE)

# Capitals common in money questions that are not ticker symbols.
NOT_TICKERS = frozenset(
    "A I US USA USD UK EU IRA ETF ETFS CD CDS APR APY GDP CPI FDIC SIPC SEC IRS HSA FSA RMD EPS "
    "PE IPO NYSE NASDAQ DIY AI CEO OK MY IN OF AND OR THE ROTH FICO PMI ARM TIPS REIT".split()
)
_TICKER = re.compile(r"\b[A-Z]{1,5}\b")


def names_to_tickers(text: str) -> str:
    """Replace well-known company names: "Apple stock" becomes "AAPL stock"."""
    return _NAME.sub(lambda m: _NAMES[m.group(1).lower()], text)


def find_tickers(text: str) -> list[str]:
    """Ticker symbols in the text, in order. Single letters are too ambiguous."""
    found = _TICKER.findall(names_to_tickers(text))
    return list(dict.fromkeys(t for t in found if len(t) > 1 and t not in NOT_TICKERS))
