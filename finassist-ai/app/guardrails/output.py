"""Output guardrails: deterministic compliance validation (spec 13, FR-08).

The compliance layer never trusts the LLM to review itself. Every draft
response is checked against the typed evidence the pipeline actually
produced:

- ``citations`` are valid only if every cited chunk_id was among the chunks
  retrieved for this request (no fabricated sources)
- money figures in the answer must come from tool outputs, observations or
  the cited excerpts (no invented numbers); market figures may be rounded
- without calculations, every other number must be in the specialists' findings,
  which were themselves checked against the cited passages
- forbidden framings (guarantees, personalized buy/sell calls) block the
  response

Verdicts: pass | repair (one deterministic repair attempt rewrites the answer
from evidence) | block.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict

from app.guardrails.numbers import figures, matches_observation, unsupported_figures
from app.models.agent import AgentResult, ComplianceResult, DraftResponse
from app.models.evidence import CalculationResult, Citation, MarketObservation
from app.tools.descriptions import describe_calculation

_MONEY_IN_TEXT = re.compile(r"\$ ?([\d,]+(?:\.\d+)?)")

_FORBIDDEN = [
    (re.compile(r"\bguaranteed (?:return|profit|growth)\b", re.I), "guaranteed_return"),
    (re.compile(r"\b(?:you should|you must)\s+(?:buy|sell)\b", re.I), "personalized_trade_advice"),
    (
        re.compile(r"\b(?:i (?:will|can) )?(?:execute|place) (?:a |the |your )?trade", re.I),
        "trade_execution",
    ),
]


def _format_money(v: Decimal) -> set[str]:
    """Renderings of a Decimal that may appear in prose (2dp, commas)."""
    if v < 0:
        # A deficit is written "-$400.00" or "a $400.00 deficit".
        return _format_money(-v) | {f"{v:.2f}", f"{v}"}
    s = f"{v:.2f}"
    out = {s, f"{v}", s.replace(",", "")}
    if "." in s:
        ip, fp = s.split(".")
        try:
            out.add(f"{int(ip.replace(',', ''))}.{fp}")
        except ValueError:
            pass
    return out


def _as_decimal(value: object) -> Decimal | None:
    """Coerce tool values (Decimal or numeric strings) to Decimal."""
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, str):
        try:
            d = Decimal(value)
        except Exception:
            return None
        return d if d.is_finite() else None
    return None


def collect_allowed_numbers(
    *,
    calculations: list[CalculationResult],
    observations: list[MarketObservation],
    citations: list[Citation] | None = None,
    profile_numbers: set[str] | None = None,
) -> set[str]:
    """Every numeric string the answer is allowed to contain."""
    allowed: set[str] = set()
    for calc in calculations:
        for value in list(calc.validated_inputs.values()) + list(calc.outputs.values()):
            d = _as_decimal(value)
            if d is not None:
                allowed |= _format_money(d)
            # nested outputs (yearly series etc.)
            elif isinstance(value, list):
                for item in value:
                    items = item.values() if isinstance(item, dict) else [item]
                    for iv in items:
                        d2 = _as_decimal(iv)
                        if d2 is not None:
                            allowed |= _format_money(d2)
            elif isinstance(value, dict):
                for iv in value.values():
                    d2 = _as_decimal(iv)
                    if d2 is not None:
                        allowed |= _format_money(d2)
    for obs in observations:
        allowed |= _format_money(obs.value)
        allowed.add(str(obs.value))
    # Figures quoted from a retrieved excerpt are supported by that citation.
    for citation in citations or []:
        for m in _MONEY_IN_TEXT.finditer(citation.excerpt):
            allowed.add(m.group(1).replace(",", ""))
    if profile_numbers:
        allowed |= profile_numbers
    # echo-friendly: integers also acceptable without decimals
    plain: set[str] = set()
    for s in allowed:
        try:
            d = Decimal(s)
        except InvalidOperation:
            continue
        plain.add(s)
        plain.add(f"{d:.0f}")
    return plain


def verify_citations(
    citations: list[Citation],
    retrieved_chunks: set[str],
) -> list[str]:
    """Return issue codes for citations whose chunk_id was never retrieved."""
    issues: list[str] = []
    for citation in citations:
        if citation.chunk_id not in retrieved_chunks:
            issues.append(f"unverified_citation:{citation.chunk_id}")
    return issues


def verify_numbers(
    answer: str,
    allowed_numbers: set[str],
    observations: Sequence[MarketObservation] = (),
) -> list[str]:
    """Money figures must be in the allowed set, or be a correctly rounded observation."""
    issues: list[str] = []
    for f in figures(answer):
        if not f.is_money or matches_observation(f, observations):
            continue
        # A market figure followed by the wrong scale word is not the same figure.
        misscaled = f.scale != 1 and any(abs(o.value) == f.value for o in observations)
        if str(f.value) not in allowed_numbers or misscaled:
            issues.append(f"unsupported_money_figure:{f.value}")
    return issues


def verify_findings_numbers(draft: DraftResponse, results: list[AgentResult]) -> list[str]:
    """Without calculations, the answer may not add numbers to the findings."""
    sources = [text for r in results for text in [*r.findings, *r.warnings]]
    if not sources or any(r.calculations for r in results):
        return []
    sources += [c.excerpt for c in draft.citations]
    observations = [o for r in results for o in r.data_observations]
    return [
        f"unsupported_number:{f.value}"
        for f in unsupported_figures(draft.answer, sources, observations)
        if not f.is_money
    ]


def verify_forbidden_phrasing(answer: str) -> list[str]:
    issues: list[str] = []
    for pattern, code in _FORBIDDEN:
        if pattern.search(answer):
            issues.append(code)
    return issues


def build_answer_from_evidence(
    results: list[AgentResult],
) -> str:
    """Deterministic repair: assemble an answer strictly from the evidence.

    Findings are model-written too, so they can hold the figure that failed. A
    specialist with calculations is described from those instead; other findings
    stay, and validation then blocks any that fail.
    """
    lines: list[str] = []
    for res in results:
        described = [
            describe_calculation(c.tool_name, c.validated_inputs, c.outputs)
            for c in res.calculations
        ]
        if described and all(described):
            lines.extend(d for d in described if d)
        else:
            lines.extend(res.findings)
    if not lines:
        lines.append(
            "I could not produce a verified answer for this request. "
            "Try rephrasing the question or providing more detail."
        )
    return "\n\n".join(lines)


class OutputGuardReport(BaseModel):
    """Structured verdict for the compliance node."""

    model_config = ConfigDict(extra="forbid")

    status: str  # pass | repair | block
    issue_codes: list[str] = []
    explanation: str = ""


def validate_draft(
    draft: DraftResponse,
    *,
    retrieved_chunks: set[str],
    allowed_numbers: set[str],
    agent_results: list[AgentResult],
) -> OutputGuardReport:
    """Run every deterministic check. Fail closed on unsafe content."""
    issues: list[str] = []

    issues += verify_forbidden_phrasing(draft.answer)
    issues += verify_citations(draft.citations, retrieved_chunks)
    observations = [o for r in agent_results for o in r.data_observations]
    issues += verify_numbers(draft.answer, allowed_numbers, observations)
    issues += verify_findings_numbers(draft, agent_results)

    if any(
        c in ("guaranteed_return", "personalized_trade_advice", "trade_execution") for c in issues
    ):
        return OutputGuardReport(
            status="block",
            issue_codes=issues,
            explanation=(
                "The draft contained prohibited advice framing (guarantees or "
                "personalized trade instructions) and cannot be delivered."
            ),
        )

    if issues:
        # Repairable: rewrite strictly from evidence once (upstream limits
        # repair attempts to one).
        return OutputGuardReport(
            status="repair",
            issue_codes=issues,
            explanation="Citation/numeric verification failed; rewriting from evidence.",
        )

    return OutputGuardReport(status="pass", issue_codes=[], explanation="")


def apply_repair(
    draft: DraftResponse,
    results: list[AgentResult],
    *,
    retrieved_chunks: set[str],
    allowed_numbers: set[str],
) -> tuple[DraftResponse, OutputGuardReport]:
    """One deterministic repair attempt: rebuild answer from evidence, then
    re-validate. Citations that failed verification are dropped entirely."""
    repaired_answer = build_answer_from_evidence(results)
    # keep only verified citations
    verified_citations = [c for c in draft.citations if c.chunk_id in retrieved_chunks]
    repaired = draft.model_copy(update={"answer": repaired_answer, "citations": verified_citations})
    report = validate_draft(
        repaired,
        retrieved_chunks=retrieved_chunks,
        allowed_numbers=allowed_numbers,
        agent_results=results,
    )
    if report.status == "repair":
        # second failure -> block (one repair attempt only, spec 4.2)
        return repaired, OutputGuardReport(
            status="block",
            issue_codes=report.issue_codes,
            explanation="Repair attempt still failed deterministic validation.",
        )
    return repaired, report


def to_compliance_result(report: OutputGuardReport) -> ComplianceResult:
    return ComplianceResult(
        status=report.status,  # type: ignore[arg-type]
        issue_codes=report.issue_codes,
        explanation=report.explanation,
    )
