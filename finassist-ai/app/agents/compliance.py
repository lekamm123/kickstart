"""Compliance agent (spec 5, FR-08): deterministic gate + one repair.

The gate checks, in order:
1. forbidden framing (guarantees, personalized trade advice) -> block
2. citation ids against actually-retrieved chunks -> repair (drop unverified)
3. money figures in the answer against allowed tool/observation numbers
   -> repair (rebuild from evidence)

Exactly one deterministic repair attempt is allowed (spec 4.2); a still-
failing draft blocks the response (fail closed). LLM self-review is never
sufficient and is not used for the verdict.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

from app.agents.synthesis import build_draft
from app.guardrails.output import (
    apply_repair,
    build_answer_from_evidence,
    collect_allowed_numbers,
    to_compliance_result,
    validate_draft,
)
from app.models.agent import AgentResult, ComplianceResult, DraftResponse


def run_compliance(
    *,
    draft: DraftResponse,
    results: list[AgentResult],
    retrieved_chunk_ids: set[str],
    allowed_numbers: set[str],
) -> tuple[DraftResponse, ComplianceResult]:
    """Validate the draft; possibly repair once; return the final draft."""
    report = validate_draft(
        draft,
        retrieved_chunks=retrieved_chunk_ids,
        allowed_numbers=allowed_numbers,
        agent_results=results,
    )
    if report.status == "pass":
        return draft, to_compliance_result(report)

    # One repair attempt: rebuild the answer strictly from typed evidence.
    repaired_draft, second = apply_repair(
        draft,
        results,
        retrieved_chunks=retrieved_chunk_ids,
        allowed_numbers=allowed_numbers,
    )
    return repaired_draft, to_compliance_result(second)


def compute_allowed_numbers(
    *,
    results: list[AgentResult],
    profile: dict[str, object] | None,
) -> set[str]:
    """All numeric strings permitted in an answer for this turn."""
    allowed = collect_allowed_numbers(
        calculations=[c for r in results for c in r.calculations],
        observations=[o for r in results for o in r.data_observations],
        citations=[c for r in results for c in r.citations],
    )
    if profile:
        for value in profile.values():
            if isinstance(value, (int, float)):
                d = Decimal(str(value))
                allowed |= {
                    f"{d:.2f}",
                    f"{d:.0f}",
                    f"{d}",
                }
            elif isinstance(value, str):
                try:
                    d = Decimal(value)
                except InvalidOperation:
                    continue
                if d.is_finite():
                    allowed |= {f"{d:.2f}", f"{d:.0f}", f"{d}"}
    return allowed


__all__ = [
    "AgentResult",
    "ComplianceResult",
    "DraftResponse",
    "build_answer_from_evidence",
    "build_draft",
    "compute_allowed_numbers",
    "run_compliance",
]
