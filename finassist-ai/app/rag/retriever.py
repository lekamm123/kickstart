"""Retrieval pipeline (spec 7.3).

``search_knowledge`` is the single entry point agents use. It returns typed
``RetrievedChunk`` objects carrying full provenance; the research agent later
converts them to ``Citation`` models and the output guardrail verifies every
cited chunk_id actually came from retrieval (no fabricated citations).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.rag.embeddings import EmbeddingProvider, content_terms
from app.rag.vector_store import VectorStore


class RetrievedChunk(BaseModel):
    """A search hit with provenance (spec 7.3 item 5: untrusted evidence)."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1)
    document_id: str
    score: float = Field(ge=0.0, le=1.0)
    title: str
    source_url: str
    source_type: str = "synthetic"
    topic: str = ""
    jurisdiction: str = "US"
    effective_date: str | None = None
    retrieved_at: str
    page: int | None = None
    section: str | None = None
    content_hash: str = ""
    embedding_model: str = ""
    text: str
    excerpt: str

    def to_citation(self) -> dict[str, object]:
        """Citation-ready dict (source_id = document_id)."""
        return {
            "source_id": self.document_id,
            "title": self.title,
            "url": self.source_url,
            "retrieved_at": self.retrieved_at,
            "effective_date": self.effective_date,
            "chunk_id": self.chunk_id,
            "excerpt": self.excerpt,
        }


def best_excerpt(text: str, query: str, limit: int = 300) -> str:
    """The passage of a chunk that shares the most terms with the query."""
    wanted = set(content_terms(query))
    passages = [
        " ".join(line for line in block.splitlines() if not line.startswith("#")).strip()
        for block in text.split("\n\n")
    ]
    if len(passages) > 1 and not text.startswith("#"):
        # Overlapping chunks can start mid-sentence; skip to the next full one.
        passages[0] = passages[0].partition(". ")[2]
    passages = [p for p in passages if p] or [text]
    best = max(passages, key=lambda p: len(wanted & set(content_terms(p))))
    return best if len(best) <= limit else best[:limit].rsplit(" ", 1)[0] + "..."


class KnowledgeRetriever:
    """search_knowledge(query, filters, top_k) over the configured store.

    ``min_score`` is calibrated for the fixture hash embedding (relevant
    chunks score >= ~0.15, off-topic <= ~0.12 at dim 1024). Scores are not
    universal across embedding models (spec 7.3)  -  recalibrate when swapping
    providers.
    """

    def __init__(
        self,
        *,
        store: VectorStore,
        embeddings: EmbeddingProvider,
        default_top_k: int = 8,
        final_k: int = 4,
        min_score: float = 0.13,
        relative_cutoff: float = 0.5,
    ) -> None:
        self._store = store
        self._embeddings = embeddings
        self._default_top_k = default_top_k
        self._final_k = final_k
        self._min_score = min_score
        self._relative_cutoff = relative_cutoff

    def search_knowledge(
        self,
        query: str,
        *,
        filters: dict[str, str] | None = None,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        """Dense retrieval; deduplicate by document, keep top final_k."""
        # 1. embed the query
        query_vector = self._embeddings.embed_query(query)

        # 2. retrieve a wider candidate set (spec: ~8 dense candidates)
        k = top_k or self._default_top_k
        hits = self._store.search(
            embedding_model=self._embeddings.model_name,
            dim=self._embeddings.dimension,
            query_vector=query_vector,
            top_k=k,
            filters=filters,
        )

        # 3. deduplicate by document_id and retain top final_k within threshold
        chunks: list[RetrievedChunk] = []
        seen_docs: set[str] = set()
        floor = max(self._min_score, hits[0][1] * self._relative_cutoff) if hits else 0.0
        for point_id, score, payload in hits:
            if score < floor:
                continue
            doc_id = str(payload.get("document_id", ""))
            # keep at most 2 chunks per document, then cap total
            if chunks and doc_id in seen_docs:
                doc_chunk_count = sum(1 for c in chunks if c.document_id == doc_id)
                if doc_chunk_count >= 2:
                    continue
            seen_docs.add(doc_id)
            text = str(payload.get("text", ""))
            chunks.append(
                RetrievedChunk(
                    chunk_id=point_id,
                    document_id=doc_id,
                    score=round(score, 4),
                    title=str(payload.get("title", "")),
                    source_url=str(payload.get("source_url", "")),
                    source_type=str(payload.get("source_type", "synthetic")),
                    topic=str(payload.get("topic", "")),
                    jurisdiction=str(payload.get("jurisdiction", "US")),
                    effective_date=payload.get("effective_date"),
                    retrieved_at=str(payload.get("retrieved_at", "")),
                    page=payload.get("page"),
                    section=payload.get("section"),
                    content_hash=str(payload.get("content_hash", "")),
                    embedding_model=str(payload.get("embedding_model", "")),
                    text=text,
                    excerpt=best_excerpt(text, query),
                )
            )
            if len(chunks) >= self._final_k:
                break
        return chunks
