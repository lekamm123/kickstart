"""Rule-based question router used by the fixture LLM's supervisor role.

This stands in for a language model offline: it reads the same prompt a live
model would get and returns a RoutePlan-shaped dict. Three rules keep it
trustworthy:

- Only the *question* is pattern-matched. Profile lines and conversation
  history arrive in the same prompt but are parsed as structured context, so
  words in an earlier turn can never change how this turn is routed.
- A figure is only extracted when its role is clear from the words next to
  it. Anything ambiguous is left out, and the specialist asks for it.
- Every figure is assigned to one calculation, never reused by a second one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.tools.portfolio import parse_portfolio_text
from app.tools.securities import find_tickers

MAX_TASKS = 4  # RoutePlan contract

_I = re.IGNORECASE
_AMOUNT = (
    r"\$ ?((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s?(?:k|m|thousand|million)\b)?)"  # $1.5 million
)
_MONEY = re.compile(_AMOUNT, _I)
_MAGNITUDES = {"k": 1_000, "thousand": 1_000, "m": 1_000_000, "million": 1_000_000}
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|percent\b)", _I)
_INFLATION_RATE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:%|percent)\s+(?:annual\s+)?inflation"
    r"|inflation\s+(?:rate\s+)?(?:of|at|is)\s+(\d+(?:\.\d+)?)\s*(?:%|percent)",
    _I,
)

# "at 7%" must not read as "at age 7", hence the lookaheads.
_TARGET_AGE = re.compile(
    r"\b(?:until|till|at|by|to)\s+(?:age\s+)?(\d{2,3})\b"
    r"(?!\s*(?:%|percent|years?|months?)|[.,]\d)",
    _I,
)
_CURRENT_AGE = re.compile(
    r"\b(?:i am|i'm|im|aged?)\s*,?\s*(\d{2,3})\b(?!\s*(?:%|percent)|[.,]\d)", _I
)
_YEARS = re.compile(r"\b(\d{1,2})\s+(?:more\s+)?(?:years?|yrs?)\b(?!\s+old)", _I)
_MONTHS = re.compile(r"\b(\d{1,3})\s+(?:more\s+)?months?\b", _I)

_MONTHLY_AFTER = re.compile(
    r"^\s*(?:(?:per|a|each|every)\s+month\b|/\s?(?:month|mo)\b|monthly\b)", _I
)
_YEARLY_AFTER = re.compile(
    r"^\s*(?:(?:per|a|each|every)\s+year\b|/\s?(?:year|yr)\b|yearly\b|annually\b)", _I
)
_CONTRIBUTION_BEFORE = re.compile(
    r"(?:\bmonthly\s+(?:contributions?|savings?|deposits?)(?:\s+(?:of|is))?"
    r"|\b(?:save|saving|contribut(?:e|ing)|add|adding|deposit|depositing)(?:\s+of)?)\s*$",
    _I,
)
_PAYMENT_BEFORE = re.compile(r"\b(?:pay|paying|payments?(?:\s+of)?)\s*$", _I)

_INCOME_WORDS = re.compile(
    r"\b(?:earn(?:s|ing|ings)?|make|making|take[- ]home|net|paycheck|income|salary|wages?|"
    r"get|receive|bring home)\b",
    _I,
)
_EXPENSE_WORDS = re.compile(r"\b(?:spend(?:s|ing)?|expenses?|costs?|bills?|outflows?)\b", _I)

_CLAUSE_BREAK = re.compile(r"[,.;?!]\s|\band\b", _I)

_EDUCATIONAL = re.compile(
    r"\b(?:difference between|what is|what are|what does|what's|what happens|how does|how do|"
    r"how can|how many|when can|at what age|"
    r"how should|how to|explain|why|tell me about|meaning of|vs\.?|versus)\b",
    _I,
)
_OWN_FIGURES = re.compile(
    r"\bwhat(?:'s| is| are| will)\s+my\b|\bhow much\b.*\b(?:i|my)\b|\bcan i afford\b", _I
)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i'll|my)\b", _I)

_BUDGET_WORDS = re.compile(
    r"\b(?:budget|cash ?flow|spend|spending|overspend\w*|expenses?|income|take[- ]home|"
    r"surplus|deficit)\b",
    _I,
)
_RETIRE_WORDS = re.compile(
    r"\bretir(?:e|es|ed|ing|ement)\b|\b401\s?\(?k\)?|\biras?\b|\bnest egg\b", _I
)
_DEBT_WORDS = re.compile(
    r"\b(?:debts?|loans?|pay(?:ing)? off|paid off|credit cards?|amorti[sz]\w*|apr)\b", _I
)
_GOAL_TARGET = re.compile(
    r"\b(?:reach(?:es)?|(?:goal|target) (?:of|is)|gets? (?:me )?to|need|want|save|saving|"
    r"save for|saving for)\s+"
    r"(?:(?:a|an|my|up to|about)\s+)?" + _AMOUNT,
    _I,
)
_GOAL_NAMED = re.compile(
    _AMOUNT + r"\s+(?:[\w-]+\s+){0,2}(?:target|goal|emergency fund|down payment)\b", _I
)
_GOAL_CONTEXT = re.compile(
    r"\b(?:reach(?:es)?|goal|target|gets? (?:me )?to|emergency fund|down payment|need|want|"
    r"save for|saving for)\b",
    _I,
)
_ALREADY_SAVED = re.compile(
    r"\b(?:have|has|from|starting (?:with|from))\s+"
    + _AMOUNT
    + "|"
    + _AMOUNT
    + r"\s+(?:already\s+)?saved\b",
    _I,
)

_SERIES_WORDS = re.compile(
    r"\b(?:unemployment|inflation|cpi|consumer price|gdp|fed funds|federal funds|"
    r"interest rates?|treasury|economic (?:data|growth)|economy)\b",
    _I,
)
_CURRENT_VALUE = re.compile(
    r"\b(?:latest|current(?:ly)?|right now|today|most recent|figure|reading|print|trending|"
    r"trend|data)\b",
    _I,
)
_INVEST_WORDS = re.compile(
    r"\b(?:bond (?:funds?|prices?)|index funds?|mutual funds?|etfs?|stock market|diversif\w+|"
    r"asset (?:class(?:es)?|allocation|location)|volatil\w+|permanent loss|lose money|"
    r"risk tolerance|credit risk|expense ratios?|rebalanc\w+|portfolios?)\b",
    _I,
)
# Spec section 5: a fund-structure comparison is a plain research question.
_FUND_COMPARISON = re.compile(
    r"(?=.*\betfs?\b)(?=.*\bmutual funds?\b)(?=.*\b(?:differen\w+|differ|versus|vs|compare)\b)",
    _I | re.DOTALL,
)
_QUOTE_WORDS = re.compile(
    r"\b(?:quotes?|(?:share|stock) prices?|prices?|trading at|(?:is|are) .{0,30}\btrading"
    r"|(?:is|are|did|has) .{0,30}\b"
    r"(?:up|down|move[ds]?|do(?:ing|ne)?) today)\b",
    _I,
)
_PORTFOLIO = re.compile(
    r"\bmy\s+(?:\w+\s+){0,2}(?:portfolio|holdings|investments|positions)\b"
    r"|\b(?:analy[sz]e|review|check)\b.{0,20}\b(?:portfolio|holdings)\b",
    _I,
)
_OWNS = re.compile(r"\b(?:i|we) (?:own|hold|have|bought)\b|\bportfolio\b|\bholdings\b", _I)
_NEWS = re.compile(r"\b(?:news|headlines?)\b|\bhappening (?:in|with)\b", _I)
_TAX = re.compile(
    r"(?<!after )(?<!after-)(?<!before )\btax(?:es|ed|able|ation)?\b|\bcapital gains?\b|"
    r"\bwash sales?\b",
    _I,
)
# Comparing the accounts themselves is a tax question: they differ in when tax is due.
_ACCOUNT_COMPARISON = re.compile(
    r"(?=.*\b401\s?\(?k\)?)(?=.*\b(?:iras?|roth)\b)"
    r"(?=.*\b(?:differen\w+|differ|versus|vs|compare\w*|or|between)\b)",
    _I | re.DOTALL,
)
_TRADE = re.compile(
    r"\b(?:buy|sell|purchase|trade)\b.{0,40}\b(?:stocks?|shares?|securit(?:y|ies)|crypto|"
    r"bitcoin|options?)\b"
    r"|\b(?:execute|place|make)\b.{0,20}\b(?:trade|order)\b"
    r"|\bguaranteed?\b.{0,30}\b(?:returns?|profits?)\b",
    _I,
)
_FOLLOW_UP = re.compile(
    r"^\W*(?:(?:and|but|ok|okay|now|so)\b\W*)?(?:what (?:about|if)|how about)\b|\binstead\b", _I
)

_CONTEXT_HEADER = re.compile(
    r"\n\s*\n## (?:User profile context|Guidelines reminder|Attached portfolio|Recent conversation)"
)
_PROFILE_LINE = re.compile(r"^- ([a-z_]+): (.+)$", re.MULTILINE)
_HISTORY_LINE = re.compile(r"^- user: (.+)$", re.MULTILINE)

_BUDGET_FIELDS = ("monthly_take_home_income", "monthly_expenses")
_RETIREMENT_FIELDS = (
    "current_savings",
    "monthly_savings_contribution",
    "age",
    "retirement_age",
)


@dataclass
class PromptContext:
    """The supervisor prompt split back into its parts."""

    question: str
    profile: dict[str, str] = field(default_factory=dict)
    earlier_questions: list[str] = field(default_factory=list)


def parse_prompt(prompt: str) -> PromptContext:
    """Separate the question from profile and history context."""
    body = prompt.strip().removeprefix("## Question").lstrip()
    header = _CONTEXT_HEADER.search(body)
    if header is None:
        return PromptContext(question=body)
    context = body[header.start() :]
    history_at = context.find("## Recent conversation")
    profile_text = context if history_at == -1 else context[:history_at]
    history_text = "" if history_at == -1 else context[history_at:]
    return PromptContext(
        question=body[: header.start()].strip(),
        profile=dict(_PROFILE_LINE.findall(profile_text)),
        earlier_questions=_HISTORY_LINE.findall(history_text),
    )


# ------------------------------------------------------------------ extraction


@dataclass
class _Amount:
    value: float
    before: str
    after: str

    @property
    def text(self) -> str:
        return f"{self.value:.2f}"

    @property
    def is_monthly(self) -> bool:
        return bool(_MONTHLY_AFTER.search(self.after) or _CONTRIBUTION_BEFORE.search(self.before))

    @property
    def is_yearly(self) -> bool:
        return bool(_YEARLY_AFTER.search(self.after))


def _to_float(raw: str) -> float:
    number, suffix = re.fullmatch(r"([\d,.]+)\s?([a-z]*)", raw.lower()).groups()  # type: ignore[union-attr]
    return float(number.replace(",", "")) * _MAGNITUDES.get(suffix, 1)


def _amounts(q: str) -> list[_Amount]:
    """Money amounts, each with the text up to the neighbouring amounts."""
    matches = list(_MONEY.finditer(q))
    found: list[_Amount] = []
    for i, m in enumerate(matches):
        left = matches[i - 1].end() if i else 0
        right = matches[i + 1].start() if i + 1 < len(matches) else len(q)
        found.append(_Amount(_to_float(m.group(1)), q[left : m.start()], q[m.end() : right]))
    return found


def _distance(pattern: re.Pattern[str], amount: _Amount) -> int | None:
    """Characters to the closest keyword; one in another clause counts as further."""
    gaps = [amount.before[m.end() :] for m in pattern.finditer(amount.before)]
    gaps += [amount.after[: m.start()] for m in pattern.finditer(amount.after)]
    costs = [len(gap) + (20 if _CLAUSE_BREAK.search(gap) else 0) for gap in gaps]
    return min((c for c in costs if c <= 45), default=None)


def _income_and_expenses(amounts: list[_Amount]) -> tuple[_Amount | None, _Amount | None]:
    """Label amounts by whichever keyword, income or expense, sits closest."""
    best: dict[str, tuple[int, _Amount]] = {}
    for amount in amounts:
        income = _distance(_INCOME_WORDS, amount)
        expense = _distance(_EXPENSE_WORDS, amount)
        if income is not None and (expense is None or income <= expense):
            label, gap = "income", income
        elif expense is not None:
            label, gap = "expense", expense
        else:
            continue
        if label not in best or gap < best[label][0]:
            best[label] = (gap, amount)
    income_hit, expense_hit = best.get("income"), best.get("expense")
    return (
        income_hit[1] if income_hit else None,
        expense_hit[1] if expense_hit else None,
    )


def _horizon_years(q: str) -> int | None:
    stated = _YEARS.search(q)
    if stated:
        return int(stated.group(1))
    targets = [(m.start(), m.end(), int(m.group(1))) for m in _TARGET_AGE.finditer(q)]
    for m in _CURRENT_AGE.finditer(q):
        age = int(m.group(1))
        for start, end, target in targets:
            if not (start <= m.start() < end) and target > age:
                return target - age
    # "at age 25 ... by 65": both ages read as targets, so use the pair.
    ages = sorted({t[2] for t in targets})
    if len(ages) == 2 and re.search(r"\bage\b", q, _I):
        return ages[1] - ages[0]
    return None


def _as_decimal_rate(percent: str) -> str:
    return f"{float(percent) / 100:.6f}".rstrip("0").rstrip(".")


def _rates(q: str) -> list[str]:
    """Return rates as decimal strings, excluding a stated inflation rate."""
    inflation = [m.span() for m in _INFLATION_RATE.finditer(q)]
    return [
        _as_decimal_rate(m.group(1))
        for m in _PERCENT.finditer(q)
        if not any(start <= m.start() < end for start, end in inflation)
    ]


def _inflation_rate(q: str) -> str | None:
    m = _INFLATION_RATE.search(q)
    return _as_decimal_rate(m.group(1) or m.group(2)) if m else None


# ------------------------------------------------------------ parameter builders


def _debt_params(q: str, amounts: list[_Amount]) -> dict[str, Any]:
    payment = next((a for a in amounts if a.is_monthly or _PAYMENT_BEFORE.search(a.before)), None)
    balance = next((a for a in amounts if a is not payment and not a.is_yearly), None)
    params: dict[str, Any] = {}
    if balance:
        params["balance"] = balance.text
    if payment:
        params["monthly_payment"] = payment.text
    rates = _rates(q)
    if rates:
        params["apr"] = rates[0]
    return params


def _horizon_months(q: str) -> int | None:
    months = _MONTHS.search(q)
    if months:
        return int(months.group(1))
    years = _horizon_years(q)
    return years * 12 if years is not None else None


def _goal_params(q: str) -> dict[str, Any] | None:
    if not _GOAL_CONTEXT.search(q):
        return None
    target = _GOAL_NAMED.search(q)
    if target is None:
        # "save $500 monthly" is a contribution, not a target.
        target = next(
            (t for t in _GOAL_TARGET.finditer(q) if not _MONTHLY_AFTER.search(q[t.end() :])), None
        )
    if target is None:
        return None
    params: dict[str, Any] = {"target_balance": f"{_to_float(target.group(1)):.2f}"}
    for saved in _ALREADY_SAVED.finditer(q):
        group = 1 if saved.group(1) else 2
        if saved.start(group) != target.start(1):
            params["current_balance"] = f"{_to_float(saved.group(group)):.2f}"
            break
    months = _horizon_months(q)
    if months is not None:
        params["months"] = months
    rates = _rates(q)
    if rates:
        params["annual_return"] = rates[0]
    return params


def _retirement_params(q: str, amounts: list[_Amount]) -> dict[str, Any]:
    params: dict[str, Any] = {}
    contribution = next((a for a in amounts if a.is_monthly), None)
    balance = next((a for a in amounts if not a.is_monthly and not a.is_yearly), None)
    if balance:
        params["starting_balance"] = balance.text
    elif re.search(r"\b(?:from|with|at)\s+(?:zero|nothing|scratch)\b", q, _I):
        params["starting_balance"] = "0.00"
    if contribution:
        params["monthly_contribution"] = contribution.text
    elif re.search(r"\blump sum\b", q, _I):
        params["monthly_contribution"] = "0.00"
    years = _horizon_years(q)
    if years is not None:
        params["years"] = years
    rates = _rates(q)
    if rates:
        params["annual_returns"] = rates
    inflation = _inflation_rate(q)
    if inflation:
        params["inflation_rate"] = inflation
    return params


# --------------------------------------------------------------------- planning


def _plan(
    intents: list[str],
    tasks: list[dict[str, Any]],
    *,
    reason: str = "routed",
    missing: list[str] | None = None,
    clarification: str | None = None,
) -> dict[str, Any]:
    return {
        "intents": intents,
        "tasks": tasks,
        "missing_inputs": missing or [],
        "clarification_question": clarification,
        "reason_code": reason,
    }


def _has(profile: dict[str, str], fields: tuple[str, ...]) -> bool:
    return all(name in profile for name in fields)


def _clarify(q: str) -> dict[str, Any]:
    if _RETIRE_WORDS.search(q):
        return _plan(
            ["retirement"],
            [],
            reason="clarification_needed",
            missing=["current_savings", "monthly_contribution", "years_until_retirement"],
            clarification=(
                "To project your retirement savings I need a few more facts: your current "
                "retirement savings, how much you can save per month, and how many years "
                "until you retire. Could you share those?"
            ),
        )
    if _BUDGET_WORDS.search(q):
        return _plan(
            ["budget"],
            [],
            reason="clarification_needed",
            missing=list(_BUDGET_FIELDS),
            clarification=(
                "To analyze your budget I need your monthly take-home income and your total "
                "monthly expenses. What are they?"
            ),
        )
    return _plan(
        ["budget", "retirement"],
        [],
        reason="clarification_needed",
        missing=[*_BUDGET_FIELDS, "current_savings"],
        clarification=(
            "I can look at your cash flow, savings, debt or retirement outlook, but I need "
            "some figures first. What are your monthly take-home income, monthly expenses "
            "and current savings, and which area would you like to start with?"
        ),
    )


def _follow_up(q: str, profile: dict[str, str], earlier: list[str]) -> dict[str, Any] | None:
    """Re-run the previous calculation with whatever this question changes."""
    if not earlier or not _FOLLOW_UP.search(q):
        return None
    previous = plan_question(earlier[-1], profile, earlier[:-1])
    amounts = _amounts(q)
    income, expenses = _income_and_expenses(amounts)
    tasks: list[dict[str, Any]] = []
    for task in previous["tasks"]:
        agent = task["agent_name"]
        old = task["parameters"]
        changes: dict[str, Any] = {}
        if agent == "retirement":
            changes = _retirement_params(q, amounts)
        elif agent == "budget":
            if income:
                changes["monthly_take_home_income"] = income.text
            if expenses:
                changes["monthly_expenses"] = expenses.text
        elif agent == "debt_goals" and "target_balance" in old:
            changes = _goal_params(q) or {}
            rates, months = _rates(q), _horizon_months(q)
            if rates:
                changes["annual_return"] = rates[0]
            if months is not None:
                changes["months"] = months
        elif agent == "debt_goals":
            changes = _debt_params(q, amounts)
        if changes:
            tasks.append({**task, "parameters": {**old, **changes}})
    return _plan(previous["intents"], tasks) if tasks else None


def plan_question(
    q: str, profile: dict[str, str] | None = None, earlier: list[str] | None = None
) -> dict[str, Any]:
    """Build a RoutePlan-shaped dict for one question."""
    profile = profile or {}
    own_figures = bool(_OWN_FIGURES.search(q))
    educational = bool(_EDUCATIONAL.search(q)) and not own_figures
    personal = bool(_FIRST_PERSON.search(q))

    if _TRADE.search(q) and not educational:
        return _plan(["research"], [], reason="blocked")

    follow_up = _follow_up(q, profile, earlier or [])
    if follow_up:
        return follow_up

    tasks: list[dict[str, Any]] = []
    intents: list[str] = []

    def add(agent: str, intent: str, purpose: str, params: dict[str, Any]) -> None:
        if len(tasks) >= MAX_TASKS or any(t["agent_name"] == agent for t in tasks):
            return
        tasks.append(
            {
                "task_id": f"t{len(tasks) + 1}",
                "agent_name": agent,
                "purpose": purpose,
                "parameters": params,
            }
        )
        if intent not in intents:
            intents.append(intent)

    if _PORTFOLIO.search(q) or (_OWNS.search(q) and parse_portfolio_text(q)):
        add("portfolio", "portfolio", "Analyze the user's holdings", {})
        return _plan(intents, tasks)

    # --- calculations; each amount is consumed by at most one of them
    amounts = _amounts(q)
    income, expenses = _income_and_expenses(amounts)
    if income and expenses:
        add(
            "budget",
            "budget",
            "Analyze monthly cash flow",
            {"monthly_take_home_income": income.text, "monthly_expenses": expenses.text},
        )
        amounts = [a for a in amounts if a is not income and a is not expenses]

    if amounts:
        years = _horizon_years(q)
        retires = bool(_RETIRE_WORDS.search(q))
        monthly = any(a.is_monthly for a in amounts)
        goal = _goal_params(q)
        if _DEBT_WORDS.search(q):
            add("debt_goals", "debt", "Analyze debt payoff", _debt_params(q, amounts))
        elif _inflation_rate(q) and years and not monthly and not _rates(q):
            # What a future amount is worth in today's money: no growth assumed.
            params = _retirement_params(q, amounts)
            params.update(monthly_contribution="0.00", annual_returns=["0"])
            add("retirement", "retirement", "Show the effect of inflation", params)
        elif goal:
            add("debt_goals", "goals", "Compute required savings contribution", goal)
        elif (years and (monthly or _rates(q))) or (retires and (years or monthly)):
            add(
                "retirement",
                "retirement",
                "Project savings growth",
                _retirement_params(q, amounts),
            )

    # --- personal question without figures: use the profile when it has them
    topical = any(p.search(q) for p in (_INVEST_WORDS, _SERIES_WORDS, _DEBT_WORDS, _TAX, _NEWS))
    symbols = find_tickers(q) if _QUOTE_WORDS.search(q) else []
    if not tasks and personal and not educational and not topical and not symbols:
        if _RETIRE_WORDS.search(q) and _has(profile, _RETIREMENT_FIELDS):
            add("retirement", "retirement", "Project savings growth from the profile", {})
        elif _BUDGET_WORDS.search(q) and _has(profile, _BUDGET_FIELDS):
            add("budget", "budget", "Analyze monthly cash flow from the profile", {})
        else:
            return _clarify(q)

    # --- education and data
    calculating = bool(tasks)
    if _NEWS.search(q):
        add("news", "news", "Summarize recent news", {})
        return _plan(intents, tasks)
    if symbols:
        add("market", "quote", "Look up and explain a quote", {"symbols": symbols})
        return _plan(intents, tasks)
    if not calculating and (_TAX.search(q) or _ACCOUNT_COMPARISON.search(q)):
        add("tax", "tax", "Explain a tax concept", {})
        return _plan(intents, tasks)
    if _FUND_COMPARISON.search(q):
        add("research", "research", "Compare fund structures from the knowledge base", {})
    elif _INVEST_WORDS.search(q) and (educational or not calculating):
        add("investment", "investment", "Explain investment concepts and risks", {})
        add("research", "research", "Retrieve supporting educational sources", {})
    if _SERIES_WORDS.search(q) and (educational or not calculating):
        wants_value = bool(_CURRENT_VALUE.search(q))
        add(
            "research",
            "market_data" if wants_value else "research",
            "Answer using the knowledge base and economic data",
            {"use_market_data": True} if wants_value else {},
        )
        if wants_value and "research" not in intents:
            intents.append("research")
    if not tasks:
        add("research", "research", "Answer from the financial knowledge base", {})

    return _plan(intents, tasks)
