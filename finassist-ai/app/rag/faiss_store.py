"""FAISS vector store: an exact cosine search held in memory.

The API fills it from ``data/sources.yaml`` at startup, so nothing is written to
disk. It has the same interface as the Qdrant store.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

import faiss
import numpy as np

from app.errors import ProviderUnavailable
from app.rag.vector_store import PointPayload, collection_name


@dataclass
class _Collection:
    vectors: dict[str, Any] = field(default_factory=dict)  # point id -> unit vector
    payloads: dict[str, PointPayload] = field(default_factory=dict)
    ids: list[str] = field(default_factory=list)  # index row -> point id
    index: Any = None  # rebuilt on the next search after a change


class FaissVectorStore:
    """Vectors are normalized, so an inner product is the cosine similarity."""

    def __init__(self, *, base_collection: str) -> None:
        self._base = base_collection
        self._collections: dict[str, _Collection] = {}
        self._lock = threading.Lock()  # searches run in worker threads

    @property
    def name(self) -> str:
        return "faiss"

    def _key(self, embedding_model: str, dim: int) -> str:
        return collection_name(self._base, embedding_model, dim)

    def count(self, *, embedding_model: str, dim: int) -> int:
        collection = self._collections.get(self._key(embedding_model, dim))
        return len(collection.vectors) if collection else 0

    def upsert(
        self,
        *,
        embedding_model: str,
        dim: int,
        points: list[tuple[str, list[float], PointPayload]],
    ) -> None:
        with self._lock:
            collection = self._collections.setdefault(
                self._key(embedding_model, dim), _Collection()
            )
            for point_id, vector, payload in points:
                row = np.asarray(vector, dtype="float32")
                if row.shape != (dim,):
                    raise ProviderUnavailable("FAISS upsert failed: wrong vector size")
                collection.vectors[point_id] = row / (np.linalg.norm(row) or 1.0)
                collection.payloads[point_id] = payload
            collection.index = None

    def search(
        self,
        *,
        embedding_model: str,
        dim: int,
        query_vector: list[float],
        top_k: int,
        filters: dict[str, str] | None = None,
    ) -> list[tuple[str, float, PointPayload]]:
        with self._lock:
            collection = self._collections.get(self._key(embedding_model, dim))
            if collection is None or not collection.vectors:
                return []
            if collection.index is None:
                collection.ids = list(collection.vectors)
                collection.index = faiss.IndexFlatIP(dim)
                collection.index.add(np.stack([collection.vectors[i] for i in collection.ids]))
            query = np.asarray([query_vector], dtype="float32")
            query /= np.linalg.norm(query) or 1.0
            # Filters are applied afterwards, so every row must then be a candidate.
            wanted = len(collection.ids) if filters else min(top_k, len(collection.ids))
            scores, rows = collection.index.search(query, wanted)
            ids = [collection.ids[row] for row in rows[0]]
            hits = [
                (point_id, float(score), dict(collection.payloads[point_id]))
                for point_id, score in zip(ids, scores[0], strict=True)
            ]
        if filters:
            hits = [h for h in hits if all(h[2].get(k) == v for k, v in filters.items())]
        return hits[:top_k]

    def delete_document_chunks(
        self,
        *,
        embedding_model: str,
        dim: int,
        document_id: str,
        keep_chunk_ids: set[str],
    ) -> int:
        with self._lock:
            collection = self._collections.get(self._key(embedding_model, dim))
            if collection is None:
                return 0
            obsolete = [
                point_id
                for point_id, payload in collection.payloads.items()
                if payload.get("document_id") == document_id and point_id not in keep_chunk_ids
            ]
            for point_id in obsolete:
                del collection.vectors[point_id], collection.payloads[point_id]
            if obsolete:
                collection.index = None
        return len(obsolete)
