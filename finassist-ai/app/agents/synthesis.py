"""Synthesis agent (spec 5): assemble DraftResponse from typed evidence.

The synthesizer never invents anything: the answer text comes from the LLM
role (fixture: deterministic template) but every number, citation and
observation it may contain is passed through from the typed agent results and
re-verified by the compliance gate.
"""

from __future__ import annotations

from app.agents.llm_text import strip_evidence_echo
from app.llm.provider import LLMProvider
from app.models.agent import AgentName, AgentResult, DraftResponse
from app.observability.logging import log_event


def missing_inputs_question(results: list[AgentResult]) -> str:
    """Ask for the facts the specialists reported as missing."""
    names = dict.fromkeys(m for r in results for m in r.missing_inputs)
    listed = ", ".join(name.replace("_", " ") for name in names)
    return f"I need a little more information to calculate this: {listed}. Could you share that?"


async def build_draft(
    *,
    results: list[AgentResult],
    clarification_question: str | None,
    blocked_explanation: str | None,
    llm: LLMProvider,
    agents_used: list[AgentName],
) -> DraftResponse:
    """Produce the pre-compliance draft for one of three outcomes."""
    if blocked_explanation is not None:
        # Blocked request: deliver the guardrail message verbatim (spec 13:
        # return educational info for declined actions).
        return DraftResponse(
            answer=blocked_explanation,
            agents_used=agents_used,
            warnings=[],
            assumptions=[],
        )

    if clarification_question is not None:
        return DraftResponse(
            answer=clarification_question,
            agents_used=agents_used,
            warnings=[],
            assumptions=[],
        )

    findings: list[str] = []
    calculations = []
    citations = []
    observations = []
    warnings: list[str] = []
    assumptions: list[str] = []

    for res in results:
        findings.extend(res.findings)
        calculations.extend(res.calculations)
        citations.extend(res.citations)
        observations.extend(res.data_observations)
        warnings.extend(res.warnings)
        for calc in res.calculations:
            assumptions.extend(calc.assumptions)
    # Two agents can retrieve the same passages; say and cite them once.
    findings = list(dict.fromkeys(findings))
    citations = list({c.chunk_id: c for c in citations}.values())
    # de-duplicate assumptions/warnings, preserve order
    seen_a: set[str] = set()
    uniq_assumptions = [a for a in assumptions if not (a in seen_a or seen_a.add(a))]  # type: ignore[func-returns-value]
    seen_w: set[str] = set()
    uniq_warnings = [w for w in warnings if not (w in seen_w or seen_w.add(w))]  # type: ignore[func-returns-value]

    evidence = {
        "findings": findings,
        "assumptions": uniq_assumptions,
        "warnings": uniq_warnings,
    }
    from app.agents.prompts_util import build_evidence_prompt
    from app.prompts import load_prompt

    prompt = build_evidence_prompt(role="synthesis", question="", evidence=evidence)
    response = await llm.complete(role="synthesis", system=load_prompt("synthesis"), user=prompt)

    log_event(
        "synthesis",
        result_count=len(results),
        citations=len(citations),
        calculations=len(calculations),
        fixture=response.fixture,
    )
    return DraftResponse(
        answer=strip_evidence_echo(response.text),
        calculations=calculations,
        citations=citations,
        data_observations=observations,
        agents_used=agents_used,
        warnings=uniq_warnings,
        assumptions=uniq_assumptions,
    )
