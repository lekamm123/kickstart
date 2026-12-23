"""Clean up free-text model output before it reaches the user.

Live models paraphrase the requested format, so the text is normalized here
rather than trusting the prompt alone.
"""

from __future__ import annotations

import re

from app.rag.retriever import RetrievedChunk

_BRACKETED = re.compile(r"\[([^\[\]]+)\]")
_EVIDENCE_ECHO = re.compile(r"^[ \t#*_]*EVIDENCE_JSON\b", re.IGNORECASE | re.MULTILINE)
_JSON_LINE = re.compile(r"^[ \t]*(?:```(?:json)?[ \t]*\n[ \t]*)?\{\s*\"", re.MULTILINE)


def strip_evidence_echo(text: str) -> str:
    """Drop internal evidence JSON that the model copied after its answer."""
    starts = [m.start() for p in (_EVIDENCE_ECHO, _JSON_LINE) if (m := p.search(text))]
    return text[: min(starts)].rstrip() if starts else text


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
