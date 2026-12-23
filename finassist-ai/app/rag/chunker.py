"""Token-aware chunking (spec 7.2 item 3).

Approximates tokens at ~4 characters/token (the common OpenAI heuristic) and
chunks to a configurable budget with character overlap. Headings are prepended
to each chunk that follows them, preserving context. Chunk IDs are
deterministic: document_id + position + content hash, so re-ingesting the same
content produces identical IDs (idempotent upserts).
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

CHARS_PER_TOKEN = 4  # approximation, documented in README/decisions


class TextChunk(BaseModel):
    """One chunk with the full required payload (spec 7.2)."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    page: int | None = None
    section: str | None = None
    position: int
    content_hash: str = Field(min_length=8)
    char_count: int = Field(ge=1)
    approx_tokens: int = Field(ge=1)


def _from_sentence_start(text: str, length: int) -> str:
    """The last ``length`` characters, trimmed to begin at a sentence or word."""
    if len(text) <= length:
        return text
    tail = text[-length:]
    start = re.search(r"[.!?]\s+(?=\S)", tail) or re.search(r"\s+", tail)
    return tail[start.end() :] if start else tail


def chunk_text(
    document_id: str,
    text: str,
    *,
    target_tokens: int = 500,
    overlap_tokens: int = 80,
) -> list[TextChunk]:
    """Split text into overlapping chunks. Deterministic for identical input."""
    target_chars = max(200, target_tokens * CHARS_PER_TOKEN)
    overlap_chars = max(0, overlap_tokens * CHARS_PER_TOKEN)
    if overlap_chars >= target_chars:
        overlap_chars = target_chars // 5

    cleaned = text.replace("\r\n", "\n").strip()
    if not cleaned:
        return []

    # Preserve section context: if a heading line (markdown '#') precedes a
    # chunk start, carry it forward.
    lines = cleaned.split("\n")
    # Hard-split any single line longer than the budget (e.g. minified text)
    split_lines: list[str] = []
    for line in lines:
        if len(line) <= target_chars:
            split_lines.append(line)
        else:
            for i in range(0, len(line), target_chars):
                split_lines.append(line[i : i + target_chars])
    lines = split_lines

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    last_heading = ""

    for line in lines:
        stripped = line.strip()
        is_heading = stripped.startswith("#") and len(stripped) > 1
        line_len = len(line) + 1
        if current_len + line_len > target_chars and current:
            chunks.append("\n".join(current).strip())
            # overlap: repeat the last full sentences of the previous chunk
            tail_text = "\n".join(current)
            if overlap_chars > 0:
                tail = _from_sentence_start(tail_text, overlap_chars)
                current = [tail]
                current_len = len(tail)
            else:
                current = []
                current_len = 0
            if last_heading:
                # prepend heading context to the continuation
                if not current:
                    current = [last_heading]
                else:
                    current.insert(0, last_heading)
                current_len += len(last_heading) + 1
        if is_heading:
            last_heading = stripped
        current.append(line)
        current_len += line_len

    if current:
        candidate = "\n".join(current).strip()
        if candidate and (not chunks or candidate != chunks[-1]):
            chunks.append(candidate)

    results: list[TextChunk] = []
    for pos, chunk in enumerate(chunks):
        ctext = chunk.strip()
        if not ctext:
            continue
        content_hash = hashlib.sha256(ctext.encode("utf-8")).hexdigest()[:16]
        chunk_id = hashlib.sha256(f"{document_id}::{pos}::{content_hash}".encode()).hexdigest()[:24]
        results.append(
            TextChunk(
                chunk_id=chunk_id,
                document_id=document_id,
                text=ctext,
                position=pos,
                content_hash=content_hash,
                char_count=len(ctext),
                approx_tokens=max(1, len(ctext) // CHARS_PER_TOKEN),
            )
        )
    return results


def chunk_payload(chunk: TextChunk, metadata: dict[str, Any]) -> dict[str, Any]:
    """Full Qdrant payload required by spec 7.2."""
    payload = {
        "document_id": chunk.document_id,
        "chunk_id": chunk.chunk_id,
        "text": chunk.text,
        "page": chunk.page,
        "section": chunk.section,
        "position": chunk.position,
        "content_hash": chunk.content_hash,
        "embedding_model": metadata["embedding_model"],
        "source_type": metadata.get("source_type", "synthetic"),
        "title": metadata["title"],
        "source_url": metadata["source_url"],
        "topic": metadata.get("topic", ""),
        "jurisdiction": metadata.get("jurisdiction", "US"),
        "effective_date": metadata.get("effective_date"),
        "retrieved_at": metadata["retrieved_at"],
        "notes": metadata.get("notes", ""),
    }
    return payload
