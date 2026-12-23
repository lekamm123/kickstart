"""Live-model output clean-up; the samples are shapes gpt-4.1-mini returned."""

from __future__ import annotations

import pytest
from app.agents.llm_text import (
    resolve_citations,
    strip_evidence_echo,
    strip_unknown_markers,
)
from app.config import Settings
from app.rag.retriever import RetrievedChunk


def _chunk(source: str, chunk_id: str) -> RetrievedChunk:
    return RetrievedChunk.model_construct(document_id=source, chunk_id=chunk_id)


CHUNKS = [_chunk("etf", "aa-1"), _chunk("etf", "bb-2"), _chunk("bonds", "cc-3")]


@pytest.mark.parametrize(
    ("text", "expected_text", "expected_ids"),
    [
        ("Trades daily [etf].", "Trades daily [etf].", ["aa-1", "bb-2"]),
        ("Trades daily [etf:aa-1].", "Trades daily [etf].", ["aa-1"]),
        ("Both [etf:aa-1, etf:bb-2].", "Both [etf].", ["aa-1", "bb-2"]),
        ("Two [etf, aa-1; bonds, cc-3].", "Two [etf] [bonds].", ["aa-1", "cc-3"]),
        ("Made up [other-source].", "Made up [other-source].", []),
        ("An etf without a marker.", "An etf without a marker.", []),
    ],
)
def test_citation_variants(text, expected_text, expected_ids):
    normalized, cited = resolve_citations(text, CHUNKS)
    assert normalized == expected_text
    assert [c.chunk_id for c in cited] == expected_ids


@pytest.mark.parametrize(
    "echo",
    [
        'EVIDENCE_JSON:\n{"findings": []}',
        '{\n  "net_cash_flow": "2400.00"\n}',
        '```json\n{"findings": []}\n```',
    ],
)
def test_evidence_echo_removed(echo):
    assert strip_evidence_echo(f"You keep $2,400.00.\n\n{echo}") == "You keep $2,400.00."


def test_ordinary_answer_unchanged():
    text = "Evidence supports this:\n- A {rough} guide [etf]"
    assert strip_evidence_echo(text) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Set aside $500.00 [findings].", "Set aside $500.00."),
        ("Two fields [findings, assumptions].", "Two fields."),
        ("Real and invented [etf] [other-source].", "Real and invented [etf]."),
        ("Mixed [etf, findings].", "Mixed [etf, findings]."),
        ("[fixture] Offline text.", "[fixture] Offline text."),
        ("A [link](https://example.com).", "A [link](https://example.com)."),
        ("An aside [in plain words].", "An aside [in plain words]."),
    ],
)
def test_unknown_markers_removed(text, expected):
    assert strip_unknown_markers(text, {"etf"}) == expected


def test_suite_never_uses_live_settings():
    assert Settings().app_mode == "demo"
    assert Settings().openai_api_key == ""
