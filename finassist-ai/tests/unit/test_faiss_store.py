"""FAISS store: same behavior as the Qdrant store."""

from __future__ import annotations

import pytest
from app.errors import ProviderUnavailable
from app.rag.faiss_store import FaissVectorStore

MODEL = {"embedding_model": "m", "dim": 2}


@pytest.fixture()
def store():
    store = FaissVectorStore(base_collection="kb")
    points = [
        ("a", [2.0, 0.0], {"document_id": "one", "topic": "tax"}),
        ("b", [1.0, 1.0], {"document_id": "one", "topic": "tax"}),
        ("c", [0.0, 3.0], {"document_id": "two", "topic": "credit"}),
    ]
    store.upsert(**MODEL, points=points)
    return store


def test_scores_are_cosine_similarity(store):
    hits = store.search(**MODEL, query_vector=[5.0, 0.0], top_k=2)
    assert [h[0] for h in hits] == ["a", "b"]
    assert hits[0][1] == pytest.approx(1.0)
    assert hits[1][1] == pytest.approx(0.7071, abs=1e-4)


def test_filter_looks_beyond_the_closest_rows(store):
    hits = store.search(**MODEL, query_vector=[1.0, 0.0], top_k=1, filters={"topic": "credit"})
    assert [h[0] for h in hits] == ["c"]


def test_same_id_replaces_and_obsolete_chunks_are_deleted(store):
    store.upsert(**MODEL, points=[("a", [0.0, 1.0], {"document_id": "one"})])
    assert store.count(**MODEL) == 3
    assert store.delete_document_chunks(**MODEL, document_id="one", keep_chunk_ids={"a"}) == 1
    assert store.count(**MODEL) == 2
    hits = store.search(**MODEL, query_vector=[1.0, 1.0], top_k=9)
    assert {h[0] for h in hits} == {"a", "c"}


def test_models_do_not_share_vectors(store):
    assert store.count(embedding_model="other", dim=2) == 0
    assert store.search(embedding_model="other", dim=2, query_vector=[1.0, 0.0], top_k=3) == []


def test_wrong_vector_size_is_refused(store):
    with pytest.raises(ProviderUnavailable):
        store.upsert(**MODEL, points=[("d", [1.0], {})])
