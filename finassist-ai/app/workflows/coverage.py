"""Notices when a question covers topics that no specialist handled.

A plan holds at most four tasks, and a router can settle on one topic, so part of a
long question may go unanswered. The user should be told. This reads the question with
fixed patterns, whichever model did the routing. It prefers to miss a topic than to
raise a false alarm, so only clear wording counts.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from app.tools.securities import find_tickers

_I = re.IGNORECASE
# A new part starts after a sentence end, or where a comma or "and" leads into a new request.
_PART_BREAK = re.compile(
    r"[?!;\n]+|\.\s+|(?:,\s*(?:and\s+|also\s+)*|\band\s+(?:also\s+)?)"
    r"(?=(?:what|what's|how|why|when|should|is|are|can|could|does|do|give|show|tell|explain|"
    r"summari[sz]e|compare|the (?:latest|current|price|news|difference))\b)",
    _I,
)
_QUOTE = re.compile(r"\b(?:quotes?|prices?|trading)\b", _I)

# Topic as shown to the user, its wording, and the agents that handle it. The first match
# names the part, so "news about Apple's stock price" is news.
_TOPICS: tuple[tuple[str, re.Pattern[str], frozenset[str]], ...] = (
    ("recent news", re.compile(r"\b(?:news|headlines?)\b", _I), frozenset({"news"})),
    ("your portfolio", re.compile(r"\bmy (?:portfolio|holdings)\b", _I), frozenset({"portfolio"})),
    ("a stock or fund quote", _QUOTE, frozenset({"market"})),
    (
        "a savings goal",
        re.compile(r"\bhow much\b.{0,30}\bsave\b.*\$|\bsave\b.{0,40}\bto reach \$", _I),
        frozenset({"debt_goals", "retirement"}),
    ),
    (
        "taxes and retirement accounts",
        re.compile(
            r"\bcapital gains?\b|\bhow\b.{0,40}\btaxed\b|\b401\s?\(?k\)?|\biras?\b|\broth\b", _I
        ),
        frozenset({"tax", "research", "retirement"}),
    ),
    (
        "economic figures",
        re.compile(
            r"\b(?:latest|current|today's)\b.{0,40}\b(?:unemployment|inflation|gdp|treasury)\b", _I
        ),
        frozenset({"research"}),
    ),
    (
        "a finance concept",
        re.compile(
            r"\b(?:what(?:'s| is| are)|explain|how do(?:es)?|difference between)\b.*"
            r"\b(?:etfs?|(?:index|mutual|bond) funds?|bonds?|compound interest|inflation|"
            r"emergency funds?|credit scores?|expense ratios?|dollar[- ]cost averaging)\b",
            _I,
        ),
        frozenset({"research", "investment"}),
    ),
)


def _topic(part: str) -> tuple[str, frozenset[str]] | None:
    for name, pattern, agents in _TOPICS:
        # "Price" alone may be about bonds or houses; a quote names a security.
        if pattern.search(part) and (pattern is not _QUOTE or find_tickers(part)):
            return name, agents
    return None


def unanswered_topics(question: str, agents: Collection[str]) -> list[str]:
    """Topics in the question that none of these agents handles, in question order."""
    found = [t for part in _PART_BREAK.split(question) if part and (t := _topic(part))]
    if len({name for name, _ in found}) < 2:
        return []  # one topic: the router's choice of agent stands
    return list(dict.fromkeys(name for name, handlers in found if handlers.isdisjoint(agents)))


def coverage_note(question: str, agents: Collection[str]) -> str | None:
    """A sentence for the user, or None when no clear gap was found."""
    missed = unanswered_topics(question, agents)
    if not missed:
        return None
    listed = missed[0] if len(missed) == 1 else f"{', '.join(missed[:-1])}, and {missed[-1]}"
    ask = "Please ask about that" if len(missed) == 1 else "Please ask about each one"
    return f"Part of your question may be unanswered: {listed}. {ask} separately."
