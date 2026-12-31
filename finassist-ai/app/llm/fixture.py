"""Deterministic fixture LLM for offline demo and tests.

This is NOT a language model: it is a rule-based double that returns
deterministic outputs for each agent role. Every response is labeled
``fixture=True``. It exists so the full multi-agent graph, RAG pipeline,
calculators and API can be demonstrated with zero credentials, and so tests
are hermetic. Live mode swaps in the OpenAI adapter (see factory).

Behavior per role:

- ``supervisor``: rule-based routing and parameter extraction (see
  ``fixture_router``) -> returns RoutePlan JSON.
- specialists: templated findings prose built from the tool-result JSON in
  the prompt (numbers are echoed from typed tool output, never invented).
- ``synthesis``: deterministic assembly of the final answer from evidence.
- ``research``: grounded summary from the retrieved chunks in the prompt.
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.llm.fixture_router import parse_prompt, plan_question
from app.llm.provider import BaseLLM, LLMResponse
from app.rag.embeddings import content_terms
from app.tools.descriptions import (
    describe_budget,
    describe_calculation,
    describe_projection,
)


class FixtureLLM(BaseLLM):
    """Rule-based deterministic provider. Same input -> same output, always."""

    def __init__(self) -> None:
        super().__init__(name="fixture")

    async def complete(self, *, role: str, system: str, user: str) -> LLMResponse:
        if role == "supervisor":
            text = self._supervisor(user)
        elif role in ("budget", "retirement", "investment", "debt_goals"):
            text = self._specialist_findings(role, user)
        elif role in ("research", "tax"):
            text = self._research_answer(user)
        elif role in ("portfolio", "market", "news"):
            text = self._templated(role, user)
        elif role == "synthesis":
            text = self._synthesis(user)
        else:
            text = self._generic_ack(role)
        return LLMResponse(
            text=text,
            provider="fixture",
            model="fixture-deterministic-v1",
            fixture=True,
        )

    # ------------------------------------------------------------------ roles

    def _supervisor(self, prompt: str) -> str:
        """Deterministic intent routing; returns RoutePlan-shaped JSON."""
        context = parse_prompt(prompt)
        return json.dumps(
            plan_question(context.question, context.profile, context.earlier_questions)
        )

    def _specialist_findings(self, role: str, user: str) -> str:
        """Templated findings from tool-result JSON embedded in the prompt."""
        data = _extract_json_block(user)
        if data is None:
            return "[fixture] No tool results available to summarize."

        if role == "budget":
            return describe_budget(data.get("outputs", data))

        if role == "retirement":
            scenarios = data.get("scenarios") or [data]
            described = [describe_projection(s) for s in scenarios]
            text = described[0] if len(described) == 1 else _bullets(described)
            return f"{text}\n\nThese are examples, not forecasts. Taxes and fees are not included."

        if role == "investment":
            return self._research_answer(user)

        if role == "debt_goals":
            findings = [
                describe_calculation(
                    run.get("tool", ""), run.get("inputs", {}), run.get("outputs", {})
                )
                for run in data.get("tool_runs", [])
            ]
            return " ".join(f for f in findings if f) or "[fixture] No calculation was completed."
        return "[fixture] Findings generated deterministically."

    def _research_answer(self, user: str) -> str:
        """Grounded answer built from retrieved chunks JSON in the prompt."""
        data = _extract_json_block(user)
        if data is None:
            return (
                "[fixture] No relevant documents were retrieved from the knowledge "
                "base for this question."
            )
        chunks = data if isinstance(data, list) else data.get("chunks", [])
        if not chunks:
            return (
                "The knowledge base does not contain sufficiently relevant "
                "information to answer this question."
            )
        comparison = data.get("comparison") if isinstance(data, dict) else None
        question = user.partition("EVIDENCE_JSON:")[0].removeprefix("## Question")
        main, related = _split_by_relevance(question, chunks)
        parts = []
        if comparison:
            markers = " ".join(f"[{s}]" for s in comparison["source_ids"])
            parts.append(f"Here is how they compare {markers}:\n\n{comparison['table']}")
            main = main[:2]
        points = [f"{_opening(c.get('excerpt', ''))} [{c.get('source_id')}]" for c in main]
        heading = "**Good to know**\n\n" if comparison else "Here is what the articles say:\n\n"
        parts.append(heading + _bullets(points))
        named = {c.get("source_id") for c in main} | set((comparison or {}).get("source_ids", []))
        titles = {c.get("source_id"): c.get("title") for c in [*related, *chunks]}
        more = [f"{title} [{sid}]" for sid, title in titles.items() if sid not in named]
        if more:
            parts.append("**Related reading:** " + "; ".join(more) + ".")
        return "\n\n".join(parts)

    def _templated(self, role: str, user: str) -> str:
        """Fixed wording around the evidence, with a marker for every source."""
        data = _extract_json_block(user) or {}
        chunks = data.get("chunks", [])
        if role == "news":
            items = [f"**{c['title']}:** {c['excerpt']} [{c['source_id']}]" for c in chunks]
            return "Recent news on this topic:\n\n" + _bullets(items)
        titles = dict.fromkeys(f"{c['title']} [{c['source_id']}]" for c in chunks)
        reading = f"\n\n**Related reading:** {'; '.join(titles)}." if titles else ""
        if role == "portfolio":
            return f"{data.get('summary', '')}{reading}"
        return (
            _bullets(
                [
                    "**Previous close:** the last price of the trading day before. The change "
                    "compares today's price with it.",
                    "**Volume:** the number of shares traded. It shows how active trading was, "
                    "not whether the price is fair.",
                    "One day's move says little about a company's long-term value.",
                ]
            )
            + reading
        )

    def _synthesis(self, user: str) -> str:
        """Deterministic answer assembly from the evidence JSON in the prompt."""
        data = _extract_json_block(user)
        if data is None:
            return "[fixture] No evidence to synthesize."
        findings = data.get("findings", [])
        # The page lists the assumptions under each calculation, so they are not repeated here.
        return "\n\n".join(findings) if findings else data.get("answer", "")

    def _generic_ack(self, role: str) -> str:
        return f"[fixture:{role}] Deterministic fixture response."


_COMPARING_WORDS = {"better", "between", "compare", "difference", "different"}


def _bullets(points: list[str]) -> str:
    return "\n".join(f"- {point}" for point in points)


def _opening(excerpt: str, limit: int = 240) -> str:
    """The first whole sentences of a passage, at most two."""
    sentences = re.split(r"(?<=[.!?])(?<!\.\w\.)(?<!\b\d\.)\s+(?=[A-Z])", " ".join(excerpt.split()))
    if len(sentences) > 1 and sentences[-1].endswith("..."):
        sentences.pop()  # cut off in the middle
    first, *rest = sentences
    return f"{first} {rest[0]}" if rest and len(first) + len(rest[0]) < limit else first


def _split_by_relevance(
    question: str, chunks: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Passages that answer the question, and others worth only a mention."""
    wanted = set(content_terms(question)) - _COMPARING_WORDS
    shared = [
        len(wanted & set(content_terms(f"{c.get('title', '')} {c.get('excerpt', '')}")))
        for c in chunks
    ]
    enough = max(shared) / 2
    main = [c for c, n in zip(chunks, shared, strict=True) if n > enough] or chunks[:1]
    return main, [c for c in chunks if c not in main]


def _extract_json_block(text: str) -> Any:
    """Pull the last JSON object/array from a prompt (after a marker)."""
    marker = "EVIDENCE_JSON:"
    if marker in text:
        text = text[text.rindex(marker) + len(marker) :]
    text = text.strip()
    try:
        return json.loads(text)
    except ValueError:
        pass
    # Fallback: find first { or [ ... last } or ]
    start = -1
    for ch in ("{", "["):
        idx = text.find(ch)
        if idx != -1 and (start == -1 or idx < start):
            start = idx
    if start == -1:
        return None
    end_ch = "}" if text[start] == "{" else "]"
    end = text.rfind(end_ch)
    if end <= start:
        return None
    try:
        return json.loads(text[start : end + 1])
    except ValueError:
        return None
