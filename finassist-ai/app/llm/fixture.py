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
from typing import Any

from app.llm.fixture_router import parse_prompt, plan_question
from app.llm.provider import BaseLLM, LLMResponse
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
            return "Savings projection: " + " ".join(map(describe_projection, scenarios))

        if role == "investment":
            return self._research_answer(user)

        if role == "debt_goals":
            findings = [
                describe_calculation(run.get("tool", ""), {}, run.get("outputs", {}))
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
        parts = []
        for c in chunks:
            sid = c.get("source_id", "unknown")
            excerpt = str(c.get("excerpt", ""))[:280]
            parts.append(f"According to '{c.get('title', 'source')}' [{sid}]: {excerpt}")
        return (
            "Based on the retrieved educational sources: "
            + " ".join(parts)
            + " This is general educational information, not personalized advice."
        )

    def _templated(self, role: str, user: str) -> str:
        """Fixed wording around the evidence, with a marker for every source."""
        data = _extract_json_block(user) or {}
        chunks = data.get("chunks", [])
        if role == "news":
            items = " ".join(f"{c['title']}: {c['excerpt']} [{c['source_id']}]" for c in chunks)
            return f"Recent news on this topic. {items}"
        sources = " ".join(dict.fromkeys(f"[{c['source_id']}]" for c in chunks))
        reading = f" Background reading: {sources}." if sources else ""
        if role == "portfolio":
            return f"{data.get('summary', '')}{reading}"
        return (
            "The previous close is the last price of the trading day before, and the change "
            "compares today's price with it. Volume counts the shares traded, so it shows how "
            "active trading was, not whether the price is fair. One day's move says little about "
            f"a company's long-term value.{reading}"
        )

    def _synthesis(self, user: str) -> str:
        """Deterministic answer assembly from the evidence JSON in the prompt."""
        data = _extract_json_block(user)
        if data is None:
            return "[fixture] No evidence to synthesize."
        findings = data.get("findings", [])
        answer = " ".join(findings) if findings else data.get("answer", "")
        assumptions = data.get("assumptions", [])
        if assumptions:
            answer += " Assumptions: " + "; ".join(assumptions) + "."
        return answer

    def _generic_ack(self, role: str) -> str:
        return f"[fixture:{role}] Deterministic fixture response."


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
