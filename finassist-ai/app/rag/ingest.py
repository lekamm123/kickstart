"""Idempotent knowledge ingestion (spec 7.2).

Pipeline: manifest -> load -> chunk -> embed -> upsert -> cleanup obsolete ->
validate. Re-ingesting an unchanged corpus upserts identical chunk IDs (no
duplication) and deletes chunks of documents whose content disappeared. The
summary (documents, chunks, errors, timestamps) is returned and logged.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict

from app.errors import AppValidationError
from app.rag.chunker import TextChunk, chunk_payload, chunk_text
from app.rag.embeddings import EmbeddingProvider
from app.rag.loader import LoadedDocument, load_manifest_document
from app.rag.vector_store import VectorIndex


class IngestionSummary(BaseModel):
    """Result of one ingestion run (recorded and logged, spec 7.2 item 7)."""

    model_config = ConfigDict(extra="forbid")

    started_at: str
    finished_at: str
    manifest_path: str
    documents: int
    chunks_upserted: int
    chunks_deleted: int
    errors: list[str]
    embedding_model: str
    dimension: int
    fixture_embeddings: bool


def _stable_point_id(chunk_id: str) -> str:
    """Qdrant wants UUID point ids; derive a deterministic UUID from chunk_id."""
    digest = hashlib.sha256(chunk_id.encode("utf-8")).digest()
    return str(uuid.UUID(bytes=digest[:16], version=5))


def load_manifest(path: Path) -> dict[str, Any]:
    """Parse and validate the source manifest YAML."""
    if not path.is_file():
        raise AppValidationError(f"manifest not found: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise AppValidationError(f"invalid YAML manifest: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("corpus"), list):
        raise AppValidationError("manifest must contain a 'corpus' list")
    return data


def ingest_manifest(
    manifest_path: Path,
    *,
    store: VectorIndex,
    embeddings: EmbeddingProvider,
) -> IngestionSummary:
    """Ingest every corpus document. Idempotent; returns a summary."""
    started = datetime.now(UTC)
    manifest = load_manifest(manifest_path)
    base_dir = manifest_path.parent

    errors: list[str] = []
    total_upserted = 0
    total_deleted = 0
    docs_ok = 0
    keep_ids: dict[str, set[str]] = {}

    for entry in manifest["corpus"]:
        try:
            if not isinstance(entry, dict):
                raise AppValidationError(f"corpus entry must be a mapping: {entry}")
            doc: LoadedDocument = load_manifest_document(entry, base_dir=base_dir)
        except AppValidationError as exc:
            errors.append(str(exc.message if hasattr(exc, "message") else exc))
            continue

        retrieved_at = datetime.now(UTC).isoformat()
        metadata: dict[str, Any] = {
            "title": doc.title,
            "source_url": doc.source_url,
            "source_type": doc.source_type,
            "topic": doc.topic,
            "jurisdiction": doc.jurisdiction,
            "effective_date": doc.effective_date,
            "retrieved_at": retrieved_at,
            "notes": doc.notes,
            "embedding_model": embeddings.model_name,
        }

        chunks: list[TextChunk] = chunk_text(
            doc.document_id,
            doc.text,
            target_tokens=embeddings.chunk_tokens,
            overlap_tokens=embeddings.chunk_tokens * 80 // 500,
        )
        if not chunks:
            errors.append(f"{doc.document_id}: produced no chunks")
            continue

        # The title carries topic words that a chunk's body often leaves implicit.
        vectors = embeddings.embed_documents([f"{doc.title}\n{c.text}" for c in chunks])
        for vec in vectors:
            if len(vec) != embeddings.dimension:
                raise AppValidationError("embedding dimension mismatch")

        points = [
            (_stable_point_id(c.chunk_id), vec, chunk_payload(c, metadata))
            for c, vec in zip(chunks, vectors, strict=True)
        ]
        store.upsert(
            embedding_model=embeddings.model_name,
            dim=embeddings.dimension,
            points=points,
        )
        # Only after successful upsert: drop obsolete chunks of this document.
        deleted = store.delete_document_chunks(
            embedding_model=embeddings.model_name,
            dim=embeddings.dimension,
            document_id=doc.document_id,
            keep_chunk_ids={p[0] for p in points},
        )
        total_upserted += len(points)
        total_deleted += deleted
        keep_ids[doc.document_id] = {p[0] for p in points}
        docs_ok += 1

    finished = datetime.now(UTC)
    return IngestionSummary(
        started_at=started.isoformat(),
        finished_at=finished.isoformat(),
        manifest_path=str(manifest_path),
        documents=docs_ok,
        chunks_upserted=total_upserted,
        chunks_deleted=total_deleted,
        errors=errors,
        embedding_model=embeddings.model_name,
        dimension=embeddings.dimension,
        fixture_embeddings=embeddings.is_fixture,
    )
