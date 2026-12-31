"""How answers are shown: numbered sources and short meanings of financial words.

Plain functions without Streamlit, so they can be tested on their own.
"""

from __future__ import annotations

import re

MAX_TERMS = 6
_MARKER = re.compile(r"\[([^\[\]]+)\](?!\()")


def number_sources(answer: str, citations: list[dict]) -> tuple[str, list[list[dict]]]:
    """Replace each ``[source-id]`` with a number such as ``[1]``.

    Returns the answer and, for each number in turn, the passages from that source.
    Sources the answer does not mark come last. Other text in brackets is left alone.
    """
    passages: dict[str, list[dict]] = {}
    for citation in citations:
        passages.setdefault(citation["source_id"], []).append(citation)
    numbers: dict[str, int] = {}

    def replace(match: re.Match[str]) -> str:
        ids = [part for part in re.split(r"[\s,;]+", match[1]) if part]
        if not ids or any(i not in passages for i in ids):
            return match[0]
        return "".join(f"[{numbers.setdefault(i, len(numbers) + 1)}]" for i in dict.fromkeys(ids))

    numbered = _MARKER.sub(replace, answer)
    for source_id in passages:
        numbers.setdefault(source_id, len(numbers) + 1)
    return numbered, [passages[i] for i in sorted(numbers, key=lambda i: numbers[i])]


def _names(term: str) -> list[str]:
    """The ways a glossary term is written: its full name and any short form in brackets."""
    named = re.fullmatch(r"(.+) \(([^()]+)\)", term)
    return [named[1], named[2]] if named else [term]


def words_to_know(answer: str, glossary: list[dict]) -> list[dict]:
    """Glossary entries for the financial words in an answer, in the order they appear."""
    text = _MARKER.sub(" ", answer)
    names = [(name, entry) for entry in glossary for name in _names(entry["term"])]
    found: dict[str, dict] = {}
    places: dict[str, int] = {}
    # Longest first, so "index fund" is not also explained as "index".
    for name, entry in sorted(names, key=lambda pair: -len(pair[0])):
        # A short form such as APR must be in capitals; other words can be in any case.
        flags = 0 if name.isupper() else re.IGNORECASE
        pattern = re.compile(rf"(?<!\w){re.escape(name)}s?(?!\w)", flags)
        if match := pattern.search(text):
            term = entry["term"]
            found[term] = entry
            places[term] = min(match.start(), places.get(term, match.start()))
            text = pattern.sub(lambda m: " " * len(m[0]), text)
    return [found[term] for term in sorted(found, key=lambda t: places[t])][:MAX_TERMS]
