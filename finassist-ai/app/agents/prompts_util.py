"""Small prompt-building helpers shared by agents.

Privacy rule (spec 13): only the fields needed for routing/answering are
included; identifiers and unrelated profile fields are never sent to the LLM.
"""

from __future__ import annotations

from typing import Any

# Profile fields the supervisor may see (no display_name; minimal PII surface)
_PROFILE_FIELDS = (
    "age",
    "monthly_take_home_income",
    "monthly_expenses",
    "current_savings",
    "monthly_savings_contribution",
    "total_debt",
    "retirement_age",
    "risk_tolerance",
    "financial_goals",
)


def _sanitize_profile(profile: dict[str, Any] | None) -> dict[str, Any]:
    if not profile:
        return {}
    return {k: profile[k] for k in _PROFILE_FIELDS if profile.get(k) is not None}


def build_supervisor_user_prompt(
    question: str,
    profile: dict[str, Any] | None,
    history: list[dict[str, str]],
    *,
    has_portfolio: bool = False,
) -> str:
    """Compose the supervisor user prompt with profile + history context."""
    parts = ["## Question", question.strip()]
    prof = _sanitize_profile(profile)
    if prof:
        parts.append("\n## User profile context (facts the user confirmed)")
        for key, value in prof.items():
            parts.append(f"- {key}: {value}")
    parts.append(
        "\n## Guidelines reminder\n"
        "Extract ONLY values present in the question or profile. "
        "Return ONLY the JSON object."
    )
    if has_portfolio:
        parts.append("\n## Attached portfolio\nThe user uploaded holdings for analysis.")
    if history:
        parts.append("\n## Recent conversation (for follow-up context)")
        for turn in history[-4:]:
            q = " ".join(str(turn.get("question", "")).split())[:300]
            a = " ".join(str(turn.get("answer", "")).split())[:300]
            status = turn.get("status", "")
            parts.append(f"- user: {q}\n  assistant ({status}): {a}")
    return "\n".join(parts)


def build_evidence_prompt(
    *,
    role: str,
    question: str,
    evidence: Any,
) -> str:
    """Specialist prompt: embed typed evidence JSON after a stable marker so
    the fixture provider can parse it deterministically."""
    import json

    return f"## Question\n{question.strip()}\n\nEVIDENCE_JSON:\n{json.dumps(evidence, default=str)}"
