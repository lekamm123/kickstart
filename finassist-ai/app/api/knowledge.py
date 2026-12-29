"""Browse and search the knowledge base (Knowledge tab)."""

from __future__ import annotations

import asyncio
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.api.chat import _container
from app.dependencies import AppContainer
from app.errors import NotFoundError
from app.rag.ingest import load_manifest
from app.rag.loader import load_file

MANIFEST = Path("data/sources.yaml")
GLOSSARY = Path("data/glossary.yaml")

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class ArticleSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    title: str
    topic: str


class Article(ArticleSummary):
    text: str
    source_type: str
    effective_date: str | None
    official_links: list[str]  # pages for checking or reading further


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    title: str
    excerpt: str
    score: float


class GlossaryTerm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    term: str = Field(min_length=1)
    meaning: str = Field(min_length=1)
    article: str | None = None  # document_id of the article that explains more


@lru_cache
def glossary() -> list[GlossaryTerm]:
    entries = yaml.safe_load(GLOSSARY.read_text(encoding="utf-8"))
    terms = [GlossaryTerm.model_validate(entry) for entry in entries]
    return sorted(terms, key=lambda t: t.term.casefold())


@router.get("/glossary", response_model=list[GlossaryTerm])
async def list_glossary() -> list[GlossaryTerm]:
    """Short meanings of the financial words the articles use, in alphabetical order."""
    return await asyncio.to_thread(glossary)


@lru_cache
def _articles() -> dict[str, Article]:
    """The documents in the manifest. A visitor can only pick from these ids."""
    found = {}
    for entry in load_manifest(MANIFEST)["corpus"]:
        links = [r["url"] for r in entry.get("references", [])]
        found[entry["document_id"]] = Article(
            document_id=entry["document_id"],
            title=entry["title"],
            topic=entry.get("topic", ""),
            text=load_file(MANIFEST.parent / entry["path"]),
            source_type=entry["source_type"],
            effective_date=entry.get("effective_date"),
            official_links=links,
        )
    return found


@router.get("/articles", response_model=list[ArticleSummary])
async def list_articles() -> list[ArticleSummary]:
    articles = await asyncio.to_thread(_articles)
    return [
        ArticleSummary(document_id=a.document_id, title=a.title, topic=a.topic)
        for a in sorted(articles.values(), key=lambda a: (a.topic, a.title))
    ]


@router.get("/articles/{document_id}", response_model=Article)
async def get_article(document_id: str) -> Article:
    article = (await asyncio.to_thread(_articles)).get(document_id)
    if article is None:
        raise NotFoundError("article not found")
    return article


@router.get("/search", response_model=list[SearchHit])
async def search(
    q: Annotated[str, Query(min_length=2, max_length=300)],
    container: AppContainer = Depends(_container),
) -> list[SearchHit]:
    """The best passage from each matching article."""
    hits: dict[str, SearchHit] = {}
    for chunk in await container.retriever.asearch(q):
        hits.setdefault(
            chunk.document_id,
            SearchHit(
                document_id=chunk.document_id,
                title=chunk.title,
                excerpt=chunk.excerpt,
                score=chunk.score,
            ),
        )
    return list(hits.values())
