"""Qdrant vector store wrapper (spec 7.2 item 6).

- Empty ``QDRANT_URL`` => embedded in-process Qdrant (``:memory:``): perfect
  for tests and single-process demo; data is not durable and is re-ingested
  on startup (documented behavior).
- http(s) URL => server mode (docker-compose service).
- The effective collection name embeds the embedding model and dimension so
  fixture and real embeddings are never mixed in one collection.
"""

from __future__ import annotations

from typing import Any, Protocol

from qdrant_client import QdrantClient, models

from app.errors import ProviderUnavailable, RetrievalUnavailable

PointPayload = dict[str, Any]


def collection_name(base: str, embedding_model: str, dim: int) -> str:
    """Stable, readable collection name keyed by model+dim (spec 12)."""
    return f"{base}__{embedding_model.replace('/', '_')}__d{dim}"


class VectorIndex(Protocol):
    """What ingestion, retrieval and health checks need from a vector database."""

    @property
    def name(self) -> str: ...

    def count(self, *, embedding_model: str, dim: int) -> int: ...

    def upsert(
        self,
        *,
        embedding_model: str,
        dim: int,
        points: list[tuple[str, list[float], PointPayload]],
    ) -> None: ...

    def search(
        self,
        *,
        embedding_model: str,
        dim: int,
        query_vector: list[float],
        top_k: int,
        filters: dict[str, str] | None = None,
    ) -> list[tuple[str, float, PointPayload]]: ...

    def delete_document_chunks(
        self, *, embedding_model: str, dim: int, document_id: str, keep_chunk_ids: set[str]
    ) -> int: ...


class VectorStore:
    """Thin, typed wrapper over Qdrant client operations used by this app."""

    def __init__(self, *, base_collection: str, url: str = "", api_key: str = "") -> None:
        if url:
            self._client = QdrantClient(url=url, api_key=api_key or None, timeout=15)
        else:
            self._client = QdrantClient(":memory:")
        self._base = base_collection

    @property
    def name(self) -> str:
        return "qdrant"

    @property
    def client(self) -> QdrantClient:
        return self._client

    @property
    def base_collection(self) -> str:
        return self._base

    def _collection(self, embedding_model: str, dim: int) -> str:
        return collection_name(self._base, embedding_model, dim)

    def ensure_collection(self, *, embedding_model: str, dim: int) -> str:
        """Create the collection if missing; return its name."""
        name = self._collection(embedding_model, dim)
        try:
            if not self._client.collection_exists(name):
                self._client.create_collection(
                    collection_name=name,
                    vectors_config=models.VectorParams(
                        size=dim,
                        distance=models.Distance.COSINE,
                    ),
                )
        except Exception as exc:
            raise ProviderUnavailable(f"Qdrant collection setup failed: {exc}") from exc
        return name

    def count(self, *, embedding_model: str, dim: int) -> int:
        name = self._collection(embedding_model, dim)
        try:
            if not self._client.collection_exists(name):
                return 0
            return self._client.count(name, exact=True).count
        except Exception as exc:
            raise RetrievalUnavailable(f"Qdrant count failed: {exc}") from exc

    def upsert(
        self,
        *,
        embedding_model: str,
        dim: int,
        points: list[tuple[str, list[float], PointPayload]],
    ) -> None:
        """Idempotent upsert of (chunk_id, vector, payload) triples."""
        name = self._collection(embedding_model, dim)
        self.ensure_collection(embedding_model=embedding_model, dim=dim)
        batch = [
            models.PointStruct(
                id=point_id,
                vector=vector,
                payload=payload,
            )
            for point_id, vector, payload in points
        ]
        try:
            # Deterministic point IDs: qdrant accepts UUID or integer; we pass a
            # stable UUIDv5-like string derived from chunk_id by the caller.
            self._client.upsert(collection_name=name, points=batch, wait=True)
        except Exception as exc:
            raise ProviderUnavailable(f"Qdrant upsert failed: {exc}") from exc

    def search(
        self,
        *,
        embedding_model: str,
        dim: int,
        query_vector: list[float],
        top_k: int,
        filters: dict[str, str] | None = None,
    ) -> list[tuple[str, float, PointPayload]]:
        """Dense search; optional exact-match metadata filter."""
        name = self._collection(embedding_model, dim)
        # Annotated Any: qdrant's Filter.must takes a wide condition union and
        # list invariance otherwise rejects a list[FieldCondition].
        must: list[Any] = []
        if filters:
            for key, value in filters.items():
                must.append(models.FieldCondition(key=key, match=models.MatchValue(value=value)))
        try:
            if not self._client.collection_exists(name):
                return []
            hits = self._client.query_points(
                collection_name=name,
                query=query_vector,
                limit=top_k,
                query_filter=models.Filter(must=must) if must else None,
                with_payload=True,
            ).points
        except Exception as exc:
            raise RetrievalUnavailable(f"Qdrant search failed: {exc}") from exc
        return [(str(h.id), float(h.score or 0.0), dict(h.payload or {})) for h in hits]

    def delete_document_chunks(
        self,
        *,
        embedding_model: str,
        dim: int,
        document_id: str,
        keep_chunk_ids: set[str],
    ) -> int:
        """Remove chunks of a document that are not in keep_chunk_ids.
        Called only AFTER a successful replacement upsert (spec 7.2 item 6)."""
        name = self._collection(embedding_model, dim)
        try:
            if not self._client.collection_exists(name):
                return 0
            existing = self._client.scroll(
                collection_name=name,
                scroll_filter=models.Filter(
                    must=[
                        models.FieldCondition(
                            key="document_id", match=models.MatchValue(value=document_id)
                        )
                    ]
                ),
                limit=256,
                with_payload=True,
            )[0]
            to_delete = [p.id for p in existing if str(p.id) not in keep_chunk_ids]
            if to_delete:
                self._client.delete(
                    collection_name=name, points_selector=models.PointIdsList(points=to_delete)
                )
            return len(to_delete)
        except Exception as exc:
            raise ProviderUnavailable(f"Qdrant cleanup failed: {exc}") from exc

    def drop_collection(self, *, embedding_model: str, dim: int) -> bool:
        """Testing/maintenance helper."""
        name = self._collection(embedding_model, dim)
        try:
            if self._client.collection_exists(name):
                self._client.delete_collection(name)
                return True
        except Exception as exc:
            raise ProviderUnavailable(f"Qdrant drop failed: {exc}") from exc
        return False

    def healthy(self) -> bool:
        try:
            self._client.get_collections()
            return True
        except Exception:
            return False
