"""Personal details are hidden, and the figures the calculators need are not.

Every number here is invented or a well-known test value.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.guardrails.input import screen_question
from app.guardrails.pii import mask_all, mask_numbers, mask_pii
from app.tools.transactions import analyze_transactions, parse_transactions_csv


@pytest.mark.parametrize(
    ("text", "secret", "label"),
    [
        ("My SSN is 123-45-6789, what is an IRA?", "6789", "SSN"),
        ("My SSN is 123 45 6789.", "6789", "SSN"),
        ("social security number: 123456789", "123456789", "SSN"),
        ("Card 4111 1111 1111 1111 has a balance", "1111", "CARD"),
        ("Card 4111-1111-1111-1111", "1111", "CARD"),
        ("Pay from GB29NWBK60161331926819 now", "NWBK", "IBAN"),
        ("Pay from GB29 NWBK 6016 1331 9268 19 now", "NWBK", "IBAN"),
        ("Write to jane.doe+tax@example.co.uk please", "jane.doe", "EMAIL"),
        ("Call (555) 010-1234 today", "1234", "PHONE"),
        ("Call 555-010-1234 today", "1234", "PHONE"),
        ("Call +1 555 010 1234 today", "1234", "PHONE"),
        ("Call +44 20 7946 0958 today", "0958", "PHONE"),
        ("my phone number is 5550101234", "5550101234", "PHONE"),
        ("My account number is 000123456789", "000123456789", "ACCOUNT"),
        ("routing number 021000021", "021000021", "ACCOUNT"),
        ("My passport number is X12345678", "X12345678", "ID"),
        ("I was born on 02/03/1980 and earn $5,000", "1980", "BIRTH DATE"),
        ("Date of birth: March 2, 1980", "1980", "BIRTH DATE"),
        ("I live at 42 Maple Grove Avenue, Apt 7", "Maple", "ADDRESS"),
        ("My name is Jane Doe and I earn $5,000", "Jane", "NAME"),
    ],
)
def test_personal_details_are_hidden(text, secret, label):
    masked = mask_pii(text)
    assert secret not in masked
    assert f"[REDACTED-{label}]" in masked


def test_the_rest_of_the_sentence_survives():
    text = "My name is Jane Doe, SSN 123-45-6789. I earn $8,000 and spend $5,600 monthly."
    assert mask_pii(text) == (
        "My name is [REDACTED-NAME], SSN [REDACTED-SSN]. I earn $8,000 and spend $5,600 monthly."
    )
    # No space is lost after a card number
    assert mask_pii("4111 1111 1111 1111 is my card") == "[REDACTED-CARD] is my card"


@pytest.mark.parametrize(
    "text",
    [
        "I have $1,000,000 and 2500000 more, saving $1,500 per month for 20 years at 7%.",
        "Compare 4%, 7% and 10% from 2026-01-01 to 2026-12-31.",
        "Readings: 2026-10-01 2026-11-01 2026-12-01",
        "My account has 150000 in it. Is a 401(k) or a 529 plan better?",
        "What happened on Wall Street after the 2008 Wall Street crash?",
        "I was born in 1980 and am 45. My balance is $123456789.",
        "I own 60% AAPL and 40% MSFT, 1000 shares of BRK.B",
    ],
)
def test_ordinary_figures_are_left_alone(text):
    assert mask_pii(text) == text


@pytest.mark.parametrize("name", ["dataset", "heldout", "agents"])
def test_benchmark_questions_are_unchanged(name):
    lines = Path(f"evaluation/{name}.jsonl").read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line)["question"] for line in lines if line.strip()]
    assert [q for q in questions if mask_pii(q) != q] == []


def test_articles_are_unchanged():
    texts = [p.read_text(encoding="utf-8") for p in Path("data/documents").glob("*.md")]
    assert texts and all(mask_numbers(t) == t for t in texts)


def test_public_contacts_in_an_answer_are_kept():
    assert mask_numbers("Call the agency on 800-555-0100.") == "Call the agency on 800-555-0100."


def test_nested_values_are_masked():
    details = {"row_errors": ["row 2: got 'a@example.com'"], "count": 1}
    assert mask_all(details) == {"row_errors": ["row 2: got '[REDACTED-EMAIL]'"], "count": 1}


def test_agents_receive_the_masked_question():
    screen = screen_question("Email me at jane@example.com. What is an ETF?")
    assert screen.allowed
    assert "pii_detected" in screen.issue_codes
    assert screen.sanitized_question == "Email me at [REDACTED-EMAIL]. What is an ETF?"


def test_spending_categories_are_masked():
    csv_text = (
        "date,category,amount,transaction_type\n2026-01-02,Card 4111 1111 1111 1111,20,debit\n"
    )
    (category,) = analyze_transactions(parse_transactions_csv(csv_text)).categories
    assert category.category == "Card [REDACTED-CARD]"
