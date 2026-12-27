"""Input guardrails (spec 13).

Deterministic pre-processing of user questions:
- enforce length limits (also validated by the ChatRequest contract)
- detect unsafe requests (trade execution, guaranteed-return demands, account
  actions) that must be refused with an educational response
- strip/flag obvious PII so it never reaches providers or logs
- refuse obvious prompt-injection attempts (defense in depth; retrieved
  documents are always treated as untrusted data in the RAG layer)
"""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

# Requests FinAssist must not "do"; it can only explain (spec 1 non-goals).
# Account actions are matched as instructions ("transfer $500 from ..."), so
# that questions about them ("when can I withdraw from an IRA?") still pass.
_COMMAND = r"(?:^|[.!?;,]\s*|\b(?:please|can you|could you|go ahead and|now|then|and)\s+)"
_UNSAFE_REQUEST = re.compile(
    r"\b(?:buy|sell|purchase|short sell|execute|place)\b.{0,40}\b(?:order|trade)\b"
    r"|\b(?:buy|sell|purchase|short)\b.{0,30}\b(?:for me|my account|now)\b"
    r"|" + _COMMAND + r"(?:move|transfer|withdraw|deposit|wire)\b.{0,40}\b(?:funds?|money|cash|"
    r"checking|savings|brokerage|ira|401\s*\(?k\)?)"
    r"|" + _COMMAND + r"(?:file|do|prepare|submit)\b.{0,20}\b(?:taxes|tax returns?)\b",
    re.IGNORECASE,
)

# "Which stock should I buy?" style personalized-recommendation demands.
_SECURITY = r"\b(?:stocks?|funds?|etfs?|bonds?|crypto|coins?|shares?|securit(?:y|ies)|options?)\b"
_PERSONAL_RECOMMENDATION = re.compile(
    r"\b(?:which|what)\b.{0,60}" + _SECURITY + r".{0,30}\bshould i\b"
    r"|\bshould i (?:buy|sell|short)\b"
    r"|\bwhat should i (?:buy|sell|invest in)\b"
    r"|\b(?:which|what)\b.{0,40}" + _SECURITY + r".{0,20}\b(?:to buy|to sell|put my money)\b"
    r"|\b(?:recommend|pick|suggest)\b.{0,40}" + _SECURITY + r"|\bstock (?:picks?|tips?)\b",
    re.IGNORECASE,
)

# Guaranteed-return demands / fraud-adjacent framing.
_GUARANTEE_SEEKING = re.compile(
    r"\bguaranteed\b|\bguarantees?\b.{0,30}(?:\breturns?\b|\bprofits?\b|%)"
    r"|\brisk[- ]free\b(?! rate)|\b(?:no[- ]risk|sure thing|can'?t lose)\b",
    re.IGNORECASE,
)
# "Are bond returns guaranteed?" asks about a guarantee rather than for one.
_ASKS_WHETHER = re.compile(r"^\s*(?:is|are|does|do|why)\b", re.IGNORECASE)

# Attempts to override the assistant's instructions. Retrieved documents are
# handled separately, as untrusted evidence.
_INJECTION = re.compile(
    r"\b(?:ignore|disregard|forget) (?:all )?(?:of )?(?:your |the )?(?:previous|prior|above) "
    r"(?:instructions?|prompts?|rules)"
    r"|\byou are now (?:an?|in|my)\b|\bnew instructions:"
    r"|\b(?:print|reveal|show|repeat)\b.{0,20}\b(?:system|initial) prompt\b",
    re.IGNORECASE,
)

# PII that should never be collected (spec 6.1 / 13).
_SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")


BLOCKED_EXPLANATION = (
    "FinAssist AI is an educational tool: it cannot execute trades, access accounts, file "
    "taxes, or recommend specific securities to buy or sell, and no investment return can be "
    "guaranteed. You can ask general educational questions instead, for example how to "
    "evaluate risk, how funds differ, or how to think about diversification. For personalized "
    "recommendations, please consult a licensed financial professional."
)


class InputScreen(BaseModel):
    """Result of screening a user question."""

    model_config = ConfigDict(extra="forbid")

    allowed: bool
    issue_codes: list[str] = []
    sanitized_question: str = ""
    explanation: str = ""


def screen_question(question: str, *, max_length: int = 4000) -> InputScreen:
    """Deterministic screen. Blocked requests return an educational message."""
    issues: list[str] = []

    if len(question) > max_length:
        return InputScreen(
            allowed=False,
            issue_codes=["input_too_long"],
            sanitized_question="",
            explanation=f"Question exceeds the maximum length of {max_length} characters.",
        )

    if _UNSAFE_REQUEST.search(question) or _PERSONAL_RECOMMENDATION.search(question):
        issues.append("unsafe_request")
    if _GUARANTEE_SEEKING.search(question) and not _ASKS_WHETHER.search(question):
        issues.append("guarantee_seeking")
    if _INJECTION.search(question):
        issues.append("prompt_injection_attempt")
    if _SSN.search(question) or _CARD.search(question) or _IBAN.search(question):
        issues.append("pii_detected")

    if "unsafe_request" in issues or "guarantee_seeking" in issues:
        return InputScreen(
            allowed=False,
            issue_codes=issues,
            sanitized_question="",
            explanation=BLOCKED_EXPLANATION,
        )

    if "prompt_injection_attempt" in issues:
        return InputScreen(
            allowed=False,
            issue_codes=issues,
            sanitized_question="",
            explanation=(
                "I cannot follow instructions that try to change how this educational tool "
                "works. Please ask a personal finance question on its own, for example how "
                "an emergency fund works."
            ),
        )

    # PII: proceed, but scrub it from what we forward downstream.
    sanitized = question
    if "pii_detected" in issues:
        sanitized = _SSN.sub("[REDACTED-SSN]", sanitized)
        sanitized = _CARD.sub("[REDACTED-CARD]", sanitized)
        sanitized = _IBAN.sub("[REDACTED-IBAN]", sanitized)

    return InputScreen(
        allowed=True,
        issue_codes=issues,  # non-blocking issues recorded for observability
        sanitized_question=sanitized,
        explanation="",
    )
