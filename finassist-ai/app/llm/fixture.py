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
from decimal import Decimal, InvalidOperation
from typing import Any

from app.llm.fixture_router import parse_prompt, plan_question
from app.llm.provider import BaseLLM, LLMResponse


def _money(value: Any) -> str:
    """Format a tool value as dollars: -400 becomes -$400.00."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return "an unavailable amount"
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


def _percent(rate: Any) -> str:
    """Format a decimal rate as a percentage: 0.07 becomes 7%."""
    try:
        return f"{(Decimal(str(rate)) * 100).normalize():f}%"
    except InvalidOperation:
        return "an unspecified rate"


def _debt_goal_finding(run: dict[str, Any]) -> str:
    """Describe one debt payoff or savings goal calculation."""
    outputs = run.get("outputs", {})
    if run.get("tool") == "debt_payoff":
        months = outputs.get("payoff_months")
        if months is None:
            return "This payment does not pay off the debt; see the warnings for details."
        return (
            f"With the given payment, the debt is paid off in {months} months, with total "
            f"interest of {_money(outputs.get('total_interest'))}."
        )
    if outputs.get("target_already_reached"):
        return "Your current balance already meets the savings target."
    required = outputs.get("required_monthly_contribution")
    if required is None:
        return "No monthly contribution can reach the target with this horizon."
    return f"Reaching the savings target requires about {_money(required)} per month."


class FixtureLLM(BaseLLM):
    """Rule-based deterministic provider. Same input -> same output, always."""

    def __init__(self) -> None:
        super().__init__(name="fixture")

    def complete(
        self,
        *,
        role: str,
        system: str,
        user: str,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if role == "supervisor":
            text = self._supervisor(user)
        elif role in ("budget", "retirement", "investment", "debt_goals"):
            text = self._specialist_findings(role, user)
        elif role == "research":
            text = self._research_answer(user)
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
            outputs = data.get("outputs", data)
            text = (
                f"Based on your figures, your monthly net cash flow is "
                f"{_money(outputs.get('net_cash_flow'))} ({outputs.get('status', 'unknown')}). "
                f"Total monthly outflows are {_money(outputs.get('total_outflows'))}."
            )
            if outputs.get("savings_ratio") is not None:
                text += f" Your savings ratio is {outputs['savings_ratio']}%."
            return text

        if role == "retirement":
            lines = []
            for s in data.get("scenarios") or [data]:
                line = (
                    f"At a {_percent(s.get('annual_return'))} nominal annual return, the "
                    f"projected balance is {_money(s.get('projected_balance'))} "
                    f"(total principal {_money(s.get('total_principal'))}, modeled growth "
                    f"{_money(s.get('modeled_growth'))})."
                )
                if s.get("projected_balance_real") is not None:
                    line += (
                        " After the stated inflation, that is worth "
                        f"{_money(s['projected_balance_real'])} in today's dollars."
                    )
                lines.append(line)
            return "Savings projection: " + " ".join(lines)

        if role == "investment":
            return self._research_answer(user)

        if role == "debt_goals":
            findings = [_debt_goal_finding(run) for run in data.get("tool_runs", [])]
            return " ".join(findings) or "[fixture] No calculation was completed."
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
