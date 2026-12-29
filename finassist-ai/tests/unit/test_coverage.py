"""The note that part of a question was not answered."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.llm.fixture_router import plan_question
from app.workflows.coverage import coverage_note, unanswered_topics

SIX_TOPICS = (
    "What is an ETF, is my portfolio diversified, what is the price of AAPL, how much should I "
    "save each month to reach $20,000 in 3 years, what is the latest news about Apple stock, and "
    "what is the difference between a 401(k) and a Roth IRA?"
)


def test_every_unhandled_topic_is_named_in_question_order():
    assert unanswered_topics(SIX_TOPICS, {"portfolio"}) == [
        "a finance concept",
        "a stock or fund quote",
        "a savings goal",
        "recent news",
        "taxes and retirement accounts",
    ]


def test_nothing_is_reported_when_all_topics_were_handled():
    agents = {"research", "portfolio", "market", "debt_goals", "news", "tax"}
    assert coverage_note(SIX_TOPICS, agents) is None


@pytest.mark.parametrize(
    ("question", "agents", "expected"),
    [
        ("Is my portfolio diversified? Any news about Tesla?", {"portfolio"}, ["recent news"]),
        (
            "Give me the latest news on Apple and the price of AAPL",
            {"news"},
            ["a stock or fund quote"],
        ),
        # One topic, or a follow-on about the same one
        ("What is the latest news about Apple's stock price?", {"news"}, []),
        ("What is the difference between a 401(k), a traditional IRA and a Roth IRA?", {"tax"}, []),
        ("What are capital gains, and how do they affect me?", {"tax"}, []),
        ("Why do bond prices fall, and what is an index fund?", {"investment"}, []),
        # Two topics, and both were handled
        ("What is a Roth IRA? What is an ETF?", {"research"}, []),
    ],
)
def test_only_clear_gaps_are_reported(question, agents, expected):
    assert unanswered_topics(question, agents) == expected


def test_the_note_reads_well_for_one_and_for_several():
    assert coverage_note("Is my portfolio diversified? Any news about Tesla?", {"portfolio"}) == (
        "Part of your question may be unanswered: recent news. Please ask about that separately."
    )
    assert coverage_note(
        "Is my portfolio diversified? Any news about Tesla? What is an ETF?", {"portfolio"}
    ) == (
        "Part of your question may be unanswered: recent news, and a finance concept. "
        "Please ask about each one separately."
    )


@pytest.mark.parametrize("name", ["dataset", "heldout", "agents"])
def test_no_false_alarm_on_the_benchmark_questions(name):
    lines = Path(f"evaluation/{name}.jsonl").read_text(encoding="utf-8").splitlines()
    flagged = {}
    for question in (json.loads(line)["question"] for line in lines if line.strip()):
        agents = {t["agent_name"] for t in plan_question(question)["tasks"]}
        if agents and (topics := unanswered_topics(question, agents)):
            flagged[question] = topics
    assert flagged == {}
