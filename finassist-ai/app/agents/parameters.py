"""Turns the model's task parameters into the exact form the specialists read.

A live model writes the same fact in many ways: ``0.06``, ``6``, ``"6%"``, or
under a neighbouring name. A value the specialist cannot read would be dropped,
and the user would get an answer to a different question. Nothing here invents a
figure: values come from the model's plan or from the question itself.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from app.models.agent import AgentTask, RoutePlan

_I = re.IGNORECASE

_RATE_NAMES = (
    "annual_returns",
    "annual_return",
    "return_rates",
    "return_rate",
    "annual_return_rate",
    "expected_return",
    "annual_rate",
    "interest_rate",
    "rates",
    "rate",
)
# Per specialist: the name it reads -> other names a model may use.
_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "budget": {
        "monthly_take_home_income": ("monthly_income", "take_home_income", "income"),
        "monthly_expenses": ("expenses", "monthly_spending"),
    },
    "retirement": {
        "starting_balance": ("current_savings", "current_balance", "balance"),
        "monthly_contribution": ("monthly_savings_contribution", "contribution"),
        "years": ("years_until_retirement", "horizon_years"),
        "annual_returns": _RATE_NAMES,
    },
    "debt_goals": {
        "apr": ("annual_percentage_rate", "interest_rate"),
        "monthly_payment": ("payment",),
        "target_balance": ("target_amount", "goal_amount", "target"),
        "current_balance": ("current_savings", "starting_balance"),
        "annual_return": _RATE_NAMES,
        "months": ("horizon_months", "time_horizon_months", "months_to_goal"),
        "years": ("horizon_years", "time_horizon_years", "years_to_goal"),
    },
}
_RATE_FIELDS = {"annual_returns", "annual_return", "apr", "inflation_rate"}
_TEXT_FIELDS = {"symbol", "symbols", "topic"}

_NUMBER = re.compile(r"^\$?\s*(-?[\d,]*\.?\d+)\s*(%|percent)?$", _I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)", _I)
_INFLATION_AFTER = re.compile(r"^\s*(?:annual\s+)?inflation\b", _I)
_INFLATION_BEFORE = re.compile(r"\binflation\b[^,.;%]{0,15}$", _I)
_RETURN_BEFORE = re.compile(
    r"\b(?:at|returns?(?: of)?|earn(?:s|ing)?|grow(?:s|ing|th)?(?: at| by| of)?|"
    r"yield(?:s|ing)?|averag(?:e|es|ing)|rates?(?: of)?|assum(?:e|es|ing)|apr(?: of)?)"
    r"\s*(?:about|around|roughly|an?|say)?\s*$",
    _I,
)
_RETURN_AFTER = re.compile(
    r"^\s*(?:(?:nominal|annual|average|yearly)\s+)*"
    r"(?:returns?|growth|interest|apr|annually|(?:a|per)\s+year)\b",
    _I,
)
_LIST_GAP = re.compile(r"^[\s,/]*(?:and|or|to|versus|vs\.?)?[\s,]*$", _I)
_PERSONAL = re.compile(r"\b(?:i|i'm|i've|i'll|my|me|we|our)\b", _I)
_COUNTS = {
    word: number
    for number, word in enumerate(
        "one two three four five six seven eight nine ten eleven twelve".split(), start=1
    )
} | {"a": 1}
_COUNT = rf"(\d+(?:\.\d+)?|{'|'.join(_COUNTS)})"
_DURATION = rf"{_COUNT}[\s-]+(month|year)s?\b(?:,?\s+(?:and\s+)?(\d+)\s+months?\b)?"
_DURATION_ONLY = re.compile(rf"^\s*{_DURATION}\s*$", _I)
# A time still to come: "in 18 months", "over the next 2 years", "3 years from now".
_TIME_AHEAD = re.compile(
    rf"\b(?:in|within|over|next)\s+(?:the\s+next\s+|about\s+|around\s+)?{_DURATION}"
    rf"|\b{_DURATION}\s+(?:from\s+now|from\s+today|away)\b",
    _I,
)
_CALCULATORS = {"budget", "retirement", "debt_goals"}


def stated_rates(question: str) -> list[str]:
    """Return or interest rates written in the question, as decimal strings.

    Other percentages, such as inflation or a share of income, are left out.
    """
    found: list[str] = []
    previous_end: int | None = None  # end of the last percentage accepted as a rate
    for m in _PERCENT.finditer(question):
        before, after = question[max(0, m.start() - 30) : m.start()], question[m.end() :]
        in_list = previous_end is not None and _LIST_GAP.match(question[previous_end : m.start()])
        is_inflation = _INFLATION_AFTER.search(after) or _INFLATION_BEFORE.search(before)
        if not is_inflation and (
            in_list or _RETURN_BEFORE.search(before) or _RETURN_AFTER.search(after)
        ):
            found.append(_text(Decimal(m.group(1)) / 100))
            previous_end = m.end()
        else:
            previous_end = None
    return list(dict.fromkeys(found))


def _months(count: str, unit: str, extra: str | None) -> int:
    number = Decimal(_COUNTS.get(count.lower(), count))
    if unit.lower() == "year":
        number *= 12
    return int(number) + int(extra or 0)


def stated_months(question: str) -> int | None:
    """The time ahead written in the question, or None unless there is exactly one."""
    found = {
        _months(*(m.groups()[:3] if m.group(1) else m.groups()[3:]))
        for m in _TIME_AHEAD.finditer(question)
    }
    return found.pop() if len(found) == 1 else None


def normalize_plan(plan: RoutePlan, question: str) -> RoutePlan:
    """Make every task's parameters readable, and honor rates the user stated."""
    if plan.reason_code != "routed":
        return plan
    rates = stated_rates(question)
    # With a retirement task too, a single stated time may belong to that instead.
    shared = any(task.agent_name == "retirement" for task in plan.tasks)
    months = None if shared else stated_months(question)
    tasks = [
        task.model_copy(
            update={"parameters": _normalize(task.agent_name, task.parameters, rates, months)}
        )
        for task in plan.tasks
    ]
    return _teach_instead_of_calculate(plan.model_copy(update={"tasks": tasks}), question)


def _normalize(
    agent: str, raw: dict[str, Any], rates: list[str], months: int | None
) -> dict[str, Any]:
    params = {k: v for k, v in raw.items() if v is not None and v != "" and v != []}
    for name, others in _ALIASES.get(agent, {}).items():
        for other in others:
            if name not in params and other in params:
                params[name] = params.pop(other)

    for name, value in list(params.items()):
        if name in _TEXT_FIELDS or isinstance(value, bool):
            continue
        is_rate = name in _RATE_FIELDS
        if isinstance(value, list):
            params[name] = [_clean(v, is_rate=is_rate) for v in value]
        else:
            params[name] = _clean(value, is_rate=is_rate)

    if agent == "retirement":
        planned = params.get("annual_returns", [])
        planned = planned if isinstance(planned, list) else [planned]
        # The model sometimes sends the default scenarios despite a stated rate.
        if rates and not set(planned) & set(rates):
            planned = rates
            params.pop("default_rates", None)
        if planned:
            params["annual_returns"] = planned
    elif agent == "debt_goals":
        if isinstance(params.get("annual_return"), list):
            params["annual_return"] = params["annual_return"][0]
        _set_goal_months(params, months)
        field = "annual_return" if "target_balance" in params else "apr"
        if rates and field not in params:
            params[field] = rates[0]
    return params


def _set_goal_months(params: dict[str, Any], stated: int | None) -> None:
    """Give a savings goal its time, so the default is used only when none was stated."""
    for name, per_year in (("months", 1), ("years", 12)):
        number = _number(params.get(name))
        if number is not None and number.is_finite():
            params["months"] = int(number * per_year)
            return
    for name in ("months", "years"):
        if text := _DURATION_ONLY.match(str(params.get(name, ""))):
            params["months"] = _months(*text.groups())
            return
    if stated is not None and "target_balance" in params:
        params["months"] = stated


def _teach_instead_of_calculate(plan: RoutePlan, question: str) -> RoutePlan:
    """Send general questions to research instead of asking for personal figures.

    "How does the snowball method work?" has nothing to calculate.
    """
    if re.search(r"\d", question) or _PERSONAL.search(question):
        return plan
    agents = {t.agent_name for t in plan.tasks}
    if not agents & _CALCULATORS:
        return plan
    tasks = [t for t in plan.tasks if t.agent_name not in _CALCULATORS]
    if "research" not in agents:
        tasks.append(
            AgentTask(
                task_id="general-question",
                agent_name="research",
                purpose="Answer a general question from the knowledge base",
            )
        )
    calculating = {"budget", "retirement", "debt", "goals"}
    intents = [i for i in plan.intents if i not in calculating and i != "research"]
    return plan.model_copy(update={"tasks": tasks, "intents": ["research", *intents]})


def _number(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _clean(value: Any, *, is_rate: bool) -> Any:
    """Canonical number text, or the value unchanged when it is not a number."""
    match = _NUMBER.match(str(value).strip())
    number = _number(match.group(1).replace(",", "")) if match else None
    if match is None or number is None:
        return value
    if not is_rate:
        return f"{number:f}" if isinstance(value, str) else value
    # No plausible annual rate is 100% or more, so 6 can only mean 6%.
    if match.group(2) or number >= 1:
        number /= 100
    return _text(number)


def _text(number: Decimal) -> str:
    """Plain notation without trailing zeros, so equal rates compare equal."""
    text = f"{number:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
