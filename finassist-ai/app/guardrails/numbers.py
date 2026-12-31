"""Checks that the figures in model-written text appear in its evidence.

This compares numbers only. It cannot tell whether a claim without a number is
supported, or whether a number is used for the right thing.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Sequence
from decimal import Decimal
from typing import NamedTuple

from app.models.evidence import MarketObservation

_SCALES = {
    "thousand": Decimal(10**3),
    "million": Decimal(10**6),
    "billion": Decimal(10**9),
    "trillion": Decimal(10**12),
}
_NUMBER = re.compile(
    r"(?<![\w.])(?P<money>\$ ?)?(?P<digits>\d[\d,]*(?:\.\d+)?)"
    r"(?:[ -]?(?P<scale>thousand|million|billion|trillion)\b)?",
    re.IGNORECASE,
)
_UNIT_SCALE = re.compile(r"\s*(thousand|million|billion|trillion)s?\b", re.IGNORECASE)
# Source markers, links and list numbering hold digits that are not claims.
_NOT_CLAIMS = re.compile(r"\[[^\[\]]*\]|https?://\S+|^[ \t]*\d+[.)](?=\s|$)", re.MULTILINE)
_FRACTIONS = {"½": ".5", "¼": ".25", "¾": ".75"}
_WORDS = {
    word: Decimal(n)
    for n, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
    )
} | {"thirty": Decimal(30), "forty": Decimal(40), "fifty": Decimal(50), "sixty": Decimal(60)}

# A sentence can end in a source marker. "U.S." and "1." do not end one.
_SENTENCE_BREAK = re.compile(
    r"((?<=[.!?])(?<!\.\w\.)(?<!\n\d\.)[ \t]+(?!\[)|(?<=\])[ \t]+(?=[A-Z])|\n+)"
)


class Figure(NamedTuple):
    value: Decimal  # as written: 24.66 in "$24.66 trillion"
    scale: Decimal
    decimals: int
    is_money: bool


def figures(text: str) -> Iterator[Figure]:
    text = _NOT_CLAIMS.sub(" ", text)
    text = re.sub(r"(?<=\d)[ -]1/2\b", ".5", text)
    for sign, decimal in _FRACTIONS.items():
        text = text.replace(sign, decimal)
    for m in _NUMBER.finditer(text):
        digits = m["digits"].replace(",", "")
        yield Figure(
            value=Decimal(digits),
            scale=_SCALES[m["scale"].lower()] if m["scale"] else Decimal(1),
            decimals=len(digits.partition(".")[2]),
            is_money=m["money"] is not None,
        )


def matches_observation(figure: Figure, observations: Iterable[MarketObservation]) -> bool:
    """True for a market figure as given, or correctly rounded.

    24663.36 in "Billions of Dollars" matches 24,663.36 and $24.66 trillion, but
    not $24.66 billion.
    """
    if figure.value == 0:
        return any(o.value == 0 for o in observations)
    written = figure.value * figure.scale
    half_step = Decimal(10) ** -figure.decimals * figure.scale / 2
    for o in observations:
        unit = _UNIT_SCALE.match(o.unit)
        full = abs(o.value) * (_SCALES[unit[1].lower()] if unit else 1)
        # Without a scale word the text may rely on the unit: "24,663.36 (billions)".
        candidates = [full, abs(o.value)] if figure.scale == 1 else [full]
        if any(abs(written - c) <= half_step for c in candidates):
            return True
    return False


def unsupported_figures(
    text: str,
    sources: Iterable[str],
    observations: Sequence[MarketObservation] = (),
    *,
    question: str = "",
) -> list[Figure]:
    """Figures in the text found in no source, observation or, except money, question."""
    known: set[Decimal] = set()
    for source in [*sources, *(o.observed_at or "" for o in observations)]:
        known |= {f.value * f.scale for f in figures(source)}
        known |= {_WORDS[w] for w in re.findall(r"[a-z]+", source.lower()) if w in _WORDS}
    # A unit such as "Chained 2017 Dollars" names a year that is not a value.
    for o in observations:
        known |= {f.value for f in figures(o.unit)}
    asked = {f.value * f.scale for f in figures(question)}
    return [
        f
        for f in figures(text)
        if f.value * f.scale not in (known if f.is_money else known | asked)
        and not matches_observation(f, observations)
    ]


def _sentences(text: str) -> list[tuple[str, str]]:
    """Each sentence with the gap after it. A row of a table counts as one sentence."""
    found, start = [], 0
    for gap in _SENTENCE_BREAK.finditer(text):
        line_start = text.rfind("\n", 0, gap.start()) + 1
        if text.startswith("|", line_start) and "\n" not in gap[0]:
            continue
        found.append((text[start : gap.start()], gap[0]))
        start = gap.end()
    return [*found, (text[start:], "")]


def drop_unsupported_sentences(
    text: str,
    sources: Sequence[str],
    observations: Sequence[MarketObservation] = (),
    *,
    question: str = "",
) -> tuple[str, bool]:
    """Remove each sentence with an unsupported figure; say whether any went."""
    kept: list[str] = []
    dropped = False
    for sentence, gap in _sentences("\n" + text):
        if unsupported_figures(sentence, sources, observations, question=question):
            dropped = True
        else:
            kept.append(sentence + gap)
    return ("".join(kept).strip(), True) if dropped else (text, False)
