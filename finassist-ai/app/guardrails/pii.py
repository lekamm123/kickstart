"""Hides personal details in text (spec 13).

Used before a question reaches a model, a provider or storage, and again on whatever is
sent back for display. Patterns are fixed, so an unusual format can be missed. Money,
dates, ages and tickers must survive, because the calculators read them.
"""

from __future__ import annotations

import re
from typing import Any

_I = re.IGNORECASE
_LINK = r"\s*(?:(?:number|no\.?|num|#)\s*)?(?:is\s+|:\s*|=\s*|#\s*)?"
_CARD = re.compile(r"(?<![\w$.,-])\d(?:[ -]?\d){12,18}(?!\w)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

# Numbers that identify a person or an account. Safe to hide anywhere, answers included.
_NUMBERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "IBAN",
        re.compile(
            r"\b[A-Z]{2}\d{2}(?:[A-Z0-9]{10,30}|(?: [A-Z0-9]{4}){3,7}(?: [A-Z0-9]{1,3})?)\b"
        ),
    ),
    ("SSN", re.compile(r"(?<![\w$.,-])\d{3}([- .])\d{2}\1\d{4}(?![\w-])")),
)
# These hide only the group "x", so the words around the value stay readable.
_LABELLED: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "SSN",
        re.compile(rf"\b(?:ssn|social security|itin|tax id){_LINK}(?P<x>\d{{9}})\b", _I),
    ),
    (
        "ACCOUNT",
        re.compile(
            r"\b(?:(?:account|acct\.?|routing)\s*(?:number|no\.?|num|#)|aba)\s*(?:is|:|=)?\s*"
            r"(?P<x>\d(?:[ -]?\d){4,16})\b",
            _I,
        ),
    ),
    (
        "ID",
        re.compile(
            r"\b(?:passport|driver'?s?'? licen[sc]e|licen[sc]e number)"
            + _LINK
            + r"(?P<x>(?=[A-Z]*\d)[A-Z0-9]{6,12})\b",
            _I,
        ),
    ),
    (
        "BIRTH DATE",
        re.compile(
            r"\b(?:born(?: on)?|date of birth|birth ?(?:date|day)|dob)\s*(?:is|:|=)?\s*(?:on\s+)?"
            r"(?P<x>\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}"
            r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? \d{1,2},? \d{4}"
            r"|\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,? \d{4})\b",
            _I,
        ),
    ),
    (
        "NAME",
        re.compile(
            r"\b(?i:my (?:full )?name is|my name's) (?P<x>[A-Z][\w'-]+(?: [A-Z][\w'-]+){0,2})"
        ),
    ),
)
_CONTACT: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b")),
    (
        "PHONE",
        re.compile(
            r"(?<![\w$.,-])(?:(?:\+?1[ .-]?)?(?:\(\d{3}\) ?|\d{3}[ .-])\d{3}[ .-]\d{4}"
            r"|\+\d{1,3}[ .-]?(?:\(?\d{1,4}\)?[ .-]?){2,4}\d{2,4})(?![\w%-])"
        ),
    ),
    (
        "ADDRESS",
        re.compile(
            r"\b\d{1,5} (?!Wall )(?:[NSEW]\.? )?(?:[A-Z][a-z]+ ){1,3}"
            r"(?:Street|St|Avenue|Ave|Road|Rd|Drive|Dr|Lane|Ln|Boulevard|Blvd|Court|Ct)\b\.?"
            r"(?:,? (?:Apt|Unit|Suite)\.? ?\w+)?"
        ),
    ),
)
_BARE_PHONE = re.compile(
    r"\b(?:phone|cell|mobile|telephone|call me at|text me at)" + _LINK + r"(?P<x>\d{10,11})\b", _I
)


def _card(match: re.Match[str]) -> str:
    # Dates written one after another also look like a long number.
    return match.group(0) if _DATE.search(match.group(0)) else "[REDACTED-CARD]"


def mask_numbers(text: str) -> str:
    """Hide Social Security, card and IBAN numbers only.

    For answers, where a public phone number or address from a source may be useful.
    """
    for label, pattern in _NUMBERS:
        text = pattern.sub(f"[REDACTED-{label}]", text)
    return _CARD.sub(_card, text)


def mask_pii(text: str) -> str:
    """Hide every personal detail recognized, for text that came from the user."""
    for label, pattern in (*_LABELLED, ("PHONE", _BARE_PHONE)):
        text = pattern.sub(
            lambda m, label=label: m.group(0).replace(m.group("x"), f"[REDACTED-{label}]"),  # type: ignore[misc]
            text,
        )
    text = mask_numbers(text)
    for label, pattern in _CONTACT:
        text = pattern.sub(f"[REDACTED-{label}]", text)
    return text


def mask_all(value: Any) -> Any:
    """The same, for every string inside lists and dictionaries."""
    if isinstance(value, str):
        return mask_pii(value)
    if isinstance(value, dict):
        return {k: mask_all(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [mask_all(v) for v in value]
    return value
