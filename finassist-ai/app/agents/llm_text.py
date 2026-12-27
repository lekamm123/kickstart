"""Clean up free-text model output before it reaches the user.

Live models paraphrase the requested format, so the text is normalized here
rather than trusting the prompt alone.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.guardrails.numbers import drop_unsupported_sentences
from app.models.evidence import MarketObservation
from app.rag.retriever import RetrievedChunk

FIGURE_REMOVED = (
    "Part of the answer was left out because its figures were not in the cited sources."
)
NOT_IN_SOURCES = "The knowledge base does not contain enough information to answer this question."

_BRACKETED = re.compile(r"\[([^\[\]]+)\]")
_SOURCE_LIKE = re.compile(r"[ \t]*\[([a-z][\w:-]*(?:[,;]\s*[a-z][\w:-]*)*)\](?!\()", re.IGNORECASE)
_EVIDENCE_ECHO = re.compile(r"^[ \t#*_]*EVIDENCE_JSON\b", re.IGNORECASE | re.MULTILINE)
_JSON_LINE = re.compile(r"^[ \t]*(?:```(?:json)?[ \t]*\n[ \t]*)?\{\s*\"", re.MULTILINE)


def strip_evidence_echo(text: str) -> str:
    """Drop internal evidence JSON that the model copied after its answer."""
    starts = [m.start() for p in (_EVIDENCE_ECHO, _JSON_LINE) if (m := p.search(text))]
    return text[: min(starts)].rstrip() if starts else text


def strip_unknown_markers(text: str, source_ids: set[str]) -> str:
    """Drop markers such as ``[findings]`` that look like a source but are not one.

    ``[fixture]`` stays: it labels offline output.
    """
    known = source_ids | {"fixture"}

    def keep_or_drop(match: re.Match[str]) -> str:
        return match.group(0) if known & set(re.split(r"[\s,;:]+", match.group(1))) else ""

    return _SOURCE_LIKE.sub(keep_or_drop, text)


def resolve_citations(text: str, chunks: list[RetrievedChunk]) -> tuple[str, list[RetrievedChunk]]:
    """Return the text with uniform ``[source_id]`` markers, and the chunks it cites.

    Accepts the variants models write, such as ``[source:chunk]`` and
    ``[source, chunk; source, chunk]``. Only retrieved chunks can match, so an
    invented source never becomes a citation.
    """
    cited: set[str] = set()

    def normalize(match: re.Match[str]) -> str:
        tokens = set(re.split(r"[\s,;:|]+", match.group(1)))
        exact = [c for c in chunks if c.chunk_id in tokens]
        # A bare source id cites every retrieved passage from that source.
        bare_sources = tokens - {c.document_id for c in exact}
        found = exact + [c for c in chunks if c.document_id in bare_sources]
        if not found:
            return match.group(0)
        cited.update(c.chunk_id for c in found)
        return " ".join(f"[{s}]" for s in dict.fromkeys(c.document_id for c in found))

    normalized = _BRACKETED.sub(normalize, text)
    return normalized, [c for c in chunks if c.chunk_id in cited]


def ground_answer(
    text: str,
    chunks: list[RetrievedChunk],
    observations: Sequence[MarketObservation],
    question: str,
    facts: Sequence[str] = (),
) -> tuple[str, list[RetrievedChunk], list[str]]:
    """Keep only sentences whose figures are in the cited passages or market data.

    Returns the text, the chunks it still cites, and any warnings. If the text
    cites nothing, all retrieved passages count. ``facts`` always count.
    """
    _, cited = resolve_citations(text, chunks)
    sources = [f"{c.title}\n{c.text}" for c in cited or chunks]
    sources += [*facts, *(note for o in observations for note in o.notes)]
    kept, dropped = drop_unsupported_sentences(text, sources, observations, question=question)
    if not re.search(r"\w", _BRACKETED.sub("", kept)):
        kept = NOT_IN_SOURCES
    normalized, cited = resolve_citations(kept, chunks)
    return normalized, cited, [FIGURE_REMOVED] if dropped else []
