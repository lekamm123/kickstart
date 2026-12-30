"""Embedding providers (spec 7.2 item 5).

- ``FixtureEmbeddings``: deterministic hashed bag-of-words vectors. Same text
  always produces the same unit-length vector; texts sharing vocabulary have
  non-zero cosine similarity, so retrieval genuinely works in tests and demo
  mode. Clearly labeled non-production quality.
- ``MiniLMEmbeddings``: all-MiniLM-L6-v2, free, running on this computer.
- ``OpenAIEmbeddings``: paid adapter for live mode.

Fixture and real embeddings must never be mixed in one collection  -  the
vector store keys collections by model name and dimension (see vector_store).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from functools import lru_cache
from itertools import pairwise
from typing import Any, Protocol

from pydantic import BaseModel, ConfigDict, Field


class EmbeddingVector(BaseModel):
    """One embedded text with provenance."""

    model_config = ConfigDict(extra="forbid")

    text_hash: str
    vector: list[float] = Field(min_length=1)
    model: str
    dim: int = Field(ge=1)
    fixture: bool


class EmbeddingProvider(Protocol):
    """Minimal contract for embedding batches of texts."""

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...

    @property
    def model_name(self) -> str: ...

    @property
    def dimension(self) -> int: ...

    @property
    def is_fixture(self) -> bool: ...

    @property
    def chunk_tokens(self) -> int:
        """The passage size this model handles well, in estimated tokens."""
        ...


_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
_STOPWORDS = frozenset(
    "a about actually all also an and any anyone are as at be because been being but by can could "
    "did do does each for from get had has have how i if in into is it its just like many may me "
    "mean means might more most much my no not of on one only or other our over should so some "
    "someone such tell than that the their them then there these they this those to under up us "
    "use used was we what when where whether which while who why will with work works would you "
    "your".split()
)


def _stem(token: str) -> str:
    """Fold simple plurals so "ETFs" matches "ETF"."""
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 3 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def content_terms(text: str) -> list[str]:
    """Lowercased content words with stopwords removed."""
    return [_stem(t) for t in _TOKEN.findall(text.lower()) if t not in _STOPWORDS]


class FixtureEmbeddings:
    """Deterministic hash-based embeddings for offline demo/tests.

    Content words and adjacent word pairs are hashed into a fixed-dimension
    vector with dampened counts, then L2-normalized. Properties:
    - deterministic: same text -> identical vector (no randomness, no network)
    - lexical: shared vocabulary -> higher cosine similarity; synonyms do not match
    - labeled: ``is_fixture`` is True so the UI/citations can mark it
    """

    chunk_tokens = 500

    def __init__(self, dim: int = 1024) -> None:
        self._dim = dim
        self._model_name = "fixture-hash-v2"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def is_fixture(self) -> bool:
        return True

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        terms = content_terms(text)
        if not terms:
            # keep deterministic non-zero for empty text
            vec[0] = 1.0
            return vec
        weights = Counter(terms)
        pairs = Counter(f"{a} {b}" for a, b in pairwise(terms))
        for features, scale in ((weights, 1.0), (pairs, 0.5)):
            for feature, count in features.items():
                digest = hashlib.sha256(feature.encode("utf-8")).digest()
                idx = int.from_bytes(digest[:8], "big") % self._dim
                vec[idx] += scale * (1.0 + math.log(count))
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class MiniLMEmbeddings:
    """The all-MiniLM-L6-v2 sentence-transformers model, used through LangChain.

    It downloads about 90 MB the first time, then works offline. It reads 256
    tokens and ignores the rest, so its passages are kept shorter.
    """

    chunk_tokens = 180
    dimension = 384
    is_fixture = False
    model_name = "all-MiniLM-L6-v2"

    def __init__(self) -> None:
        self._model = _load_sentence_transformer(self.model_name)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._model.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._model.embed_query(text)


@lru_cache
def _load_sentence_transformer(model: str) -> Any:
    from langchain_huggingface import HuggingFaceEmbeddings

    def load(*, offline: bool) -> Any:
        return HuggingFaceEmbeddings(
            model_name=f"sentence-transformers/{model}",
            model_kwargs={"device": "cpu", "local_files_only": offline},
            encode_kwargs={"normalize_embeddings": True},
        )

    try:
        return load(offline=True)  # no network once the model has been downloaded
    except Exception:
        return load(offline=False)


class OpenAIEmbeddings:
    """Real OpenAI embeddings (live mode only; requires a key)."""

    chunk_tokens = 500

    def __init__(self, *, api_key: str, model: str, base_url: str | None = None) -> None:
        if not api_key:
            raise ValueError("OpenAI embeddings require OPENAI_API_KEY")
        if not model:
            raise ValueError("OpenAI embeddings require EMBEDDING_MODEL")
        from openai import OpenAI

        kwargs: dict[str, object] = {"api_key": api_key, "timeout": 30.0}
        if base_url:
            kwargs["base_url"] = base_url
        self._client = OpenAI(**kwargs)  # type: ignore[arg-type]
        self._model = model
        self._dim = len(self.embed_query("dimension probe"))

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def is_fixture(self) -> bool:
        return False

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        resp = self._client.embeddings.create(model=self._model, input=texts)
        return [d.embedding for d in resp.data]

    def embed_query(self, text: str) -> list[float]:
        resp = self._client.embeddings.create(model=self._model, input=[text])
        return resp.data[0].embedding
