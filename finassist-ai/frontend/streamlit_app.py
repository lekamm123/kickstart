"""FinAssist AI — Streamlit frontend (spec Section 11).

Rules honored here:
- The UI calls the REST API only; no financial formulas, no LLM calls, no
  direct provider access (spec 4.3).
- Calculation charts use the actual tool-returned yearly_series, never
  LLM-generated numbers (spec 11).
- Demo vs live data is labeled everywhere ("FIXTURE" or "SAMPLE").
- Tabs call quote and news services only on request: free plans are small.
- An educational-use disclaimer is always visible.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import quote as quote_url

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from answer_text import number_sources, words_to_know

API_BASE = os.environ.get("API_BASE_URL", "http://127.0.0.1:8000")
REQUEST_TIMEOUT = 60.0
SAMPLE_PORTFOLIO = Path(__file__).resolve().parents[1] / "data" / "sample_portfolio.csv"
BAR_COLOR = "#257de0"  # one measure, one color; readable on light and dark pages
ASSET_CLASSES = {
    "us_stock": "US stocks",
    "international_stock": "International stocks",
    "bond": "Bonds",
    "cash": "Cash",
    "real_estate": "Real estate",
    "other": "Other",
    "unclassified": "Unclassified",
}
# Each kind of asset keeps its color in every portfolio: (light page, dark page).
ASSET_COLORS = {
    "US stocks": ("#257de0", "#338ced"),
    "International stocks": ("#f47230", "#e76624"),
    "Bonds": ("#00b894", "#00a888"),
    "Cash": ("#f2a600", "#d28e05"),
    "Real estate": ("#ee7fac", "#e24d8b"),
    "Other": ("#008a17", "#0aac23"),
    "Unclassified": ("#8c8c8c", "#8c8c8c"),
}
TOOL_TITLES = {
    "budget_summary": "Budget",
    "retirement_projection": "Savings projection",
    "debt_payoff": "Debt payoff",
    "goal_contribution": "Savings goal",
    "portfolio_analysis": "Portfolio analysis",
    "quote_change": "Price change",
}
INDICATORS = {
    "UNRATE": "Unemployment rate",
    "CPIAUCSL": "Consumer Price Index",
    "FEDFUNDS": "Federal funds rate",
    "DGS10": "10-year Treasury rate",
    "A191RL1Q225SBEA": "Real GDP growth",
}

st.set_page_config(page_title="FinAssist AI", page_icon="🎓", layout="wide")

# ---------------------------------------------------------------- session state
if "session_id" not in st.session_state:
    st.session_state.session_id = None
if "profile_id" not in st.session_state:
    st.session_state.profile_id = None
if "history" not in st.session_state:
    st.session_state.history = []  # list of dicts: question, response
if "holdings" not in st.session_state:
    st.session_state.holdings = []  # sent with each question, never stored by the API
for result_key in ("portfolio", "quote", "trend", "indicators", "news", "goal", "hits"):
    st.session_state.setdefault(result_key, None)


def api_get(path: str):
    try:
        r = httpx.get(f"{API_BASE}{path}", timeout=REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError as exc:
        st.error(f"API error: {exc}")
        return None


def api_send(method: str, path: str, payload: dict | None = None):
    try:
        r = httpx.request(method, f"{API_BASE}{path}", json=payload, timeout=REQUEST_TIMEOUT)
        if r.status_code >= 400:
            return {"_error": True, "status_code": r.status_code, "body": r.json()}
        return r.json()
    except (httpx.HTTPError, ValueError) as exc:
        return {"_error": True, "status_code": 0, "body": {"message": str(exc)}}


def text(value: object) -> str:
    """Escape dollar signs, which Streamlit would otherwise render as LaTeX."""
    return str(value).replace("$", "\\$")


def usd(value: object) -> str:
    amount = float(str(value))
    return f"{'-' if amount < 0 else ''}${abs(amount):,.2f}"


# ------------------------------------------------------------------ sidebar
st.sidebar.title("🎓 FinAssist AI")
st.sidebar.caption("Educational demonstration — not a financial advisor.")

health = api_get("/api/v1/health/ready")
if health:
    mode = health.get("mode", "demo")
    providers = health.get("providers", {})
    fixture_flags = [v.get("fixture") for v in providers.values() if isinstance(v, dict)]
    any_fixture = any(fixture_flags)
    if mode == "live" and not any_fixture:
        st.sidebar.success("🟢 Live mode — real providers")
    elif mode == "live":
        st.sidebar.warning("🟠 Live mode — some providers are fixtures (see /health/ready)")
    else:
        st.sidebar.info("🟡 Demo mode — labeled fixture data, fully offline")
    kb = health.get("knowledge_base_chunks", 0)
    st.sidebar.caption(f"Knowledge base: {kb} chunks indexed")

    with st.sidebar.expander("Profile (synthetic)", expanded=False):
        with st.form("profile_form"):
            display_name = st.text_input("Display name", value="Demo User")
            age = st.number_input("Age", min_value=18, max_value=100, value=45)
            retirement_age = st.number_input(
                "Retirement age", min_value=18, max_value=100, value=65
            )
            income = st.number_input(
                "Monthly take-home income (USD)", min_value=0.0, value=8000.0, step=100.0
            )
            expenses = st.number_input(
                "Monthly expenses (USD)", min_value=0.0, value=5600.0, step=100.0
            )
            savings = st.number_input(
                "Current savings (USD)", min_value=0.0, value=150000.0, step=1000.0
            )
            contribution = st.number_input(
                "Monthly savings contribution (USD)", min_value=0.0, value=1500.0, step=50.0
            )
            risk = st.selectbox("Risk tolerance", ["low", "medium", "high"], index=1)
            submitted = st.form_submit_button("Save profile")

        if submitted:
            payload = {
                "display_name": display_name,
                "age": int(age),
                "retirement_age": int(retirement_age),
                "monthly_take_home_income": f"{income:.2f}",
                "monthly_expenses": f"{expenses:.2f}",
                "current_savings": f"{savings:.2f}",
                "monthly_savings_contribution": f"{contribution:.2f}",
                "risk_tolerance": risk,
                "financial_goals": ["retirement", "emergency savings"],
            }
            existing = st.session_state.profile_id
            result = (
                api_send("PATCH", f"/api/v1/profiles/{existing}", payload)
                if existing
                else api_send("POST", "/api/v1/profiles", payload)
            )
            if result.get("status_code") == 404:
                # The demo API keeps profiles in memory, so a restart drops them.
                result = api_send("POST", "/api/v1/profiles", payload)
            if not result.get("_error"):
                st.session_state.profile_id = result.get("profile_id")
                st.success("Profile saved (synthetic).")
            else:
                st.error(f"Could not save profile: {result['body'].get('message')}")

        if st.session_state.profile_id:
            if st.button("Delete profile"):
                try:
                    httpx.delete(
                        f"{API_BASE}/api/v1/profiles/{st.session_state.profile_id}",
                        timeout=REQUEST_TIMEOUT,
                    )
                    st.session_state.profile_id = None
                    st.rerun()
                except httpx.HTTPError as exc:
                    st.error(f"API error: {exc}")

    if st.sidebar.button("🧹 Clear conversation"):
        st.session_state.history = []
        if st.session_state.session_id:
            try:
                httpx.delete(
                    f"{API_BASE}/api/v1/sessions/{st.session_state.session_id}",
                    timeout=REQUEST_TIMEOUT,
                )
            except httpx.HTTPError:
                pass
        st.session_state.session_id = None
        st.rerun()

# ---------------------------------------------------------------- main area
st.title("FinAssist AI — personal finance education assistant")
st.caption(
    "Ask about saving, investing, taxes, markets or your own portfolio. "
    "Answers cite their sources and explain; they never tell you what to buy."
)

EXAMPLES = [
    "I earn $8,000 after tax and spend $5,600 monthly. What remains?",
    "What is the difference between an ETF and a mutual fund?",
    "I have $150,000 saved and contribute $1,500 per month until retiring in 20 "
    "years. Compare growth at 4%, 7%, and 10%.",
    "What is the difference between a 401(k), a traditional IRA and a Roth IRA?",
    "I own 60% AAPL and 40% MSFT. Is my portfolio diversified?",
    "What is the latest quote for AAPL, and what does it mean?",
    "Summarize today's financial news.",
    "I have a $5,000 credit card balance at 22% APR and can pay $500 per month. "
    "How long until it's paid off?",
    "How much should I save each month to reach $20,000 in 3 years?",
]


def _render_scenarios(projections: list[dict]) -> None:
    """Compare return scenarios using the figures the tool returned."""
    with st.container(border=True):
        st.subheader("🧮 Scenario comparison")
        rows, growth = [], {}
        for calc in projections:
            inputs, outputs = calc["validated_inputs"], calc["outputs"]
            label = f"{float(inputs['annual_return']):.2%} return"
            rows.append(
                {
                    "Scenario": label,
                    "Projected balance": usd(outputs["projected_balance"]),
                    "Total principal": usd(outputs["total_principal"]),
                    "Modeled growth": usd(outputs["modeled_growth"]),
                }
            )
            growth[label] = {
                point["year"]: float(point["year_end_balance"])
                for point in outputs["yearly_series"]
            }
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.line_chart(pd.DataFrame(growth), x_label="Year", y_label="Balance (USD)")
        first = projections[0]
        with st.expander("Inputs and assumptions"):
            st.markdown(
                text(
                    f"Starting balance {usd(first['validated_inputs']['starting_balance'])}, "
                    f"{usd(first['validated_inputs']['monthly_contribution'])} per month for "
                    f"{first['validated_inputs']['years']} years."
                )
            )
            for assumption in dict.fromkeys(a for c in projections for a in c["assumptions"]):
                st.markdown(f"- {text(assumption)}")


def _render_spending() -> None:
    """Summarize an uploaded synthetic CSV through the API."""
    with st.expander("Analyze sample spending (synthetic CSV)"):
        st.caption(
            "Columns: date, category, amount, transaction_type (debit or credit). "
            "Use synthetic data only. Try data/sample_transactions.csv."
        )
        upload = st.file_uploader("Transactions CSV", type="csv")
        if upload is None:
            return
        try:
            csv_text = upload.getvalue().decode("utf-8-sig")
        except UnicodeDecodeError:
            st.error("This file is not UTF-8 text. Export it as a UTF-8 CSV and try again.")
            return
        result = api_send("POST", "/api/v1/transactions/analyze", {"csv_text": csv_text})
        if result.get("_error"):
            body = result.get("body", {})
            st.error(body.get("message", "The file could not be analyzed."))
            for row in body.get("details", {}).get("row_errors", [])[:10]:
                st.markdown(f"- {text(row)}")
            return
        spent, received = st.columns(2)
        spent.metric("Total expenses", text(usd(result["total_expenses"])))
        received.metric("Total credits", text(usd(result["total_credits"])))
        categories = pd.DataFrame(result["categories"])
        if not categories.empty:
            categories["total"] = categories["total"].astype(float)
            st.bar_chart(categories, x="category", y="total", y_label="Spent (USD)")
        st.dataframe(pd.DataFrame(result["monthly"]), hide_index=True)


def _facts(values: dict, label: str) -> pd.DataFrame:
    """Figures as readable rows. Everything becomes text, because the types differ."""

    def show(value: object) -> str:
        if isinstance(value, dict):
            return ", ".join(f"{ASSET_CLASSES.get(k, k)}: {show(v)}" for k, v in value.items())
        if isinstance(value, list):
            return "; ".join(map(show, value))
        return "Not given" if value is None else str(value)

    rows = [(k.replace("_", " ").capitalize(), show(v)) for k, v in values.items()]
    return pd.DataFrame(rows, columns=[label, "Value"])


def _glossary_terms() -> list[dict]:
    """The glossary, loaded once. An empty list when the API cannot give it."""
    if "glossary" not in st.session_state:
        listed = api_send("GET", "/api/v1/knowledge/glossary")
        if isinstance(listed, dict):
            return []
        st.session_state.glossary = listed
    return st.session_state.glossary


def _render_words(answer: str) -> None:
    """Short meanings of the financial words in an answer."""
    if terms := words_to_know(answer, _glossary_terms()):
        with st.expander("Words to know", expanded=True):
            st.markdown("\n".join(f"- **{t['term']}:** {text(t['meaning'])}" for t in terms))


def _render_response(response: dict) -> None:
    """Render one ChatResponse with all evidence (spec 11)."""
    status = response.get("status", "error")
    if status == "blocked":
        st.warning(response.get("answer", ""))
        return
    if status == "clarification_required":
        st.info(response.get("answer", ""))
        return

    answer, sources = number_sources(response.get("answer", ""), response.get("citations", []))
    st.markdown(text(answer))
    _render_words(answer)

    mode_badge = "🟡 FIXTURE data (demo)" if response.get("mode") == "demo" else "🟢 live data"
    st.caption(f"Status: {status} · {mode_badge}")
    for w in response.get("warnings", []):
        st.warning(text(w))

    calculations = response.get("calculations", [])
    projections = [c for c in calculations if c.get("tool_name") == "retirement_projection"]
    if len(projections) > 1:
        _render_scenarios(projections)
        calculations = [c for c in calculations if c not in projections]
    for calc in calculations:
        tool = calc.get("tool_name", "calculation")
        with st.container(border=True):
            st.subheader(f"🧮 {TOOL_TITLES.get(tool, tool)}")
            outputs = {k: v for k, v in calc.get("outputs", {}).items() if k != "yearly_series"}
            positions = outputs.pop("positions", None)
            st.dataframe(_facts(outputs, "Output"), hide_index=True)
            if positions:
                shares = {p["symbol"]: float(p["weight_percent"]) for p in positions}
                _share_chart(shares, "Holding")
            with st.expander("How this was worked out: inputs and assumptions"):
                st.dataframe(_facts(calc.get("validated_inputs", {}), "Input"), hide_index=True)
                for a in calc.get("assumptions", []):
                    st.markdown(f"- {text(a)}")
            # Growth chart from actual tool series (never LLM numbers)
            series = calc.get("outputs", {}).get("yearly_series")
            if series:
                # The API sends balances as text, which a chart would treat as labels.
                df = pd.DataFrame(series).astype({"year_end_balance": float})
                st.line_chart(df, x="year", y="year_end_balance")

    observations = response.get("data_observations", [])
    if observations:
        with st.container(border=True):
            st.subheader("📊 Market / economic observations")
            for obs in observations:
                fixture_tag = " · **FIXTURE data (labeled demo)**" if obs.get("fixture") else ""
                stale_tag = " · **may be out of date**" if obs.get("stale") else ""
                st.markdown(
                    f"- **{obs.get('series_or_symbol')}**: {obs.get('value')} "
                    f"{obs.get('unit')} — as of {obs.get('observed_at')} "
                    f"(provider: {obs.get('provider')}{fixture_tag}{stale_tag})"
                )
                st.caption(f"Source: {obs.get('source_url')}")

    if sources:
        with st.container(border=True):
            st.markdown("**📚 Sources**")
            listed = [
                f"{n}. [{found[0]['title']}]({found[0]['url']})"
                + (f" ({found[0]['effective_date']})" if found[0].get("effective_date") else "")
                for n, found in enumerate(sources, start=1)
            ]
            st.markdown("\n".join(listed))
            with st.expander("Show the passages used"):
                for n, found in enumerate(sources, start=1):
                    for c in found:
                        st.caption(f"[{n}] {text(c['excerpt'])}")

    if response.get("disclaimer"):
        st.caption(f"{text(response['disclaimer'])}")

    with st.expander("Agents and tools used"):
        st.markdown(" → ".join(f"`{a}`" for a in response.get("agents_used", [])))


def _ask(question: str) -> None:
    """Send one chat turn and keep the answer in the history."""
    payload = {
        "question": question,
        "session_id": st.session_state.session_id,
        "profile_id": st.session_state.profile_id,
        "holdings": st.session_state.holdings if st.session_state.get("use_holdings", True) else [],
    }
    with st.spinner("Running the agent pipeline…"):
        response = api_send("POST", "/api/v1/chat", payload)
    if response.get("_error"):
        message = response["body"].get("message", "unknown error")
        st.error(f"Request failed (HTTP {response['status_code']}): {text(message)}")
        return
    st.session_state.session_id = response.get("session_id")
    # Keep the API's masked copy: what the user typed may hold personal details.
    st.session_state.history.append({"question": response["question"], "response": response})
    st.rerun()


def _chat_tab() -> None:
    with st.expander("Example questions", expanded=not st.session_state.history):
        cols = st.columns(2)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 2].button(text(example), key=f"example_{i}", width="stretch"):
                st.session_state.pending_question = example
    if st.session_state.holdings:
        st.checkbox(
            f"Include my portfolio ({len(st.session_state.holdings)} holdings) with each question",
            value=True,
            key="use_holdings",
        )
    for turn in st.session_state.history:
        with st.chat_message("user"):
            st.markdown(text(turn["question"]))
            if "[REDACTED-" in turn["question"]:
                st.caption("🔒 Personal details were hidden. Please leave them out of questions.")
        with st.chat_message("assistant"):
            _render_response(turn["response"])
    answer = st.container()  # keeps the progress message above the question box
    asked = st.chat_input("Ask a financial education question…")
    pending = asked or st.session_state.pop("pending_question", None)
    if pending:
        with answer:
            _ask(pending)


def _show_error(result: dict, fallback: str) -> None:
    body = result.get("body", {})
    st.error(text(body.get("message", fallback)))
    for row in body.get("details", {}).get("row_errors", [])[:10]:
        st.markdown(f"- {text(row)}")


def _share_chart(shares: dict[str, float], label: str) -> None:
    """Shares of the portfolio, largest first."""
    frame = pd.DataFrame({label: list(shares), "Percent": list(shares.values())})
    st.bar_chart(
        frame,
        x=label,
        y="Percent",
        x_label="",  # with horizontal bars, Streamlit still means the category axis
        y_label="Percent of portfolio",
        horizontal=True,
        sort="-Percent",
        color=BAR_COLOR,
        height=60 + 34 * len(frame),
        alt=f"Percent of the portfolio by {label.lower()}",
    )


def _asset_pie(shares: dict[str, float]) -> None:
    """The mix of assets. Each slice is named in the legend, on hover and in the table."""
    names = [name for name in ASSET_COLORS if name in shares]
    frame = pd.DataFrame(
        {
            "Asset class": names,
            "Percent": [shares[n] for n in names],
            "Order": range(len(names)),
            "Label": [f"{shares[n]:.0f}%" if shares[n] >= 5 else "" for n in names],
        }
    )
    dark = st.context.theme.type == "dark"
    share = alt.Theta("Percent:Q", stack=True)
    slices = alt.Chart(frame).encode(
        theta=share,
        order="Order:Q",
        tooltip=["Asset class", alt.Tooltip("Percent:Q", format=".1f")],
    )
    pie = slices.mark_arc(
        innerRadius=45, outerRadius=85, stroke="#0e1117" if dark else "#ffffff", strokeWidth=2
    ).encode(
        color=alt.Color(
            "Asset class:N",
            scale=alt.Scale(domain=names, range=[ASSET_COLORS[n][dark] for n in names]),
            legend=alt.Legend(title=None, orient="bottom", columns=2, labelLimit=200),
        )
    )
    labels = slices.mark_text(radius=101, fontSize=13).encode(
        text="Label:N", color=alt.value("#efefef" if dark else "#191919")
    )
    st.altair_chart((pie + labels).properties(height=300), width="stretch")


def _line_chart(frame: pd.DataFrame, unit: str, *, dashed: str | None = None) -> None:
    """Values over time, on an axis that need not start at zero. Columns: Date and one per line."""
    lines = [c for c in frame.columns if c != "Date"]
    data = frame.melt("Date", var_name="Line", value_name="Value").dropna()
    color = alt.Color(
        "Line:N",
        scale=alt.Scale(domain=lines, range=[BAR_COLOR, "#f47230"][: len(lines)]),
        legend=alt.Legend(title=None, orient="top") if len(lines) > 1 else None,
    )
    hover = alt.selection_point(on="pointerover", nearest=True, fields=["Date"], empty=False)
    base = alt.Chart(data).encode(
        x=alt.X("Date:T", title=None),
        y=alt.Y("Value:Q", title=unit, scale=alt.Scale(zero=False)),
        color=color,
    )
    line = base.mark_line(strokeWidth=2).encode(
        strokeDash=alt.condition(alt.datum.Line == dashed, alt.value([6, 4]), alt.value([1, 0]))
    )
    points = (
        base.mark_point(size=60, filled=True)
        .encode(
            opacity=alt.condition(hover, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("Date:T", format="%b %d, %Y"),
                "Line:N",
                alt.Tooltip("Value:Q", format=",.2f"),
            ],
        )
        .add_params(hover)
    )
    st.altair_chart((line + points).properties(height=300), width="stretch")


def _portfolio_tab() -> None:
    st.markdown(
        "See how diversified a portfolio is and where its risk lies. Upload a CSV with a "
        "`symbol` column and one of `shares`, `value` or `weight_percent`. "
        "Use invented holdings only. They are analyzed and not stored on the server."
    )
    upload = st.file_uploader("Holdings CSV", type="csv", key="portfolio_csv")
    analyze, sample, _ = st.columns([1, 1, 2])
    csv_text = None
    if analyze.button("Analyze holdings", disabled=upload is None, type="primary", width="stretch"):
        try:
            csv_text = upload.getvalue().decode("utf-8-sig")
        except UnicodeDecodeError:
            st.error("This file is not UTF-8 text. Export it as a UTF-8 CSV and try again.")
    if sample.button("Use sample portfolio", width="stretch"):
        csv_text = SAMPLE_PORTFOLIO.read_text(encoding="utf-8")
    if csv_text:
        with st.spinner("Analyzing…"):
            result = api_send("POST", "/api/v1/portfolio/analyze", {"csv_text": csv_text})
        if result.get("_error"):
            st.session_state.portfolio, st.session_state.holdings = None, []
            _show_error(result, "The holdings could not be analyzed.")
        else:
            st.session_state.portfolio = result
            st.session_state.holdings = result["holdings"]
            st.rerun()  # the Chat tab was already drawn without the holdings

    result = st.session_state.portfolio
    if not result:
        return
    out = result["calculation"]["outputs"]
    tiles = st.columns(3)
    total = out["total_value"]
    tiles[0].metric("Total value", text(usd(total)) if total else "By percentage")
    tiles[1].metric("Risk level", out["risk_level"].capitalize())
    tiles[2].metric("Concentration", out["concentration"].capitalize())
    more = st.columns(3)
    score = out["diversification_score"]
    more[0].metric(
        "Diversification score",
        f"{score} / 100" if score is not None else "Unknown",
        help="A teaching score, explained under the table. It is not an official measure.",
    )
    fee, cost = out["expense_ratio_percent"], out["yearly_fund_cost"]
    more[1].metric(
        "Yearly fund fees",
        f"{float(fee):.3f}%" if fee is not None else "Unknown",
        help="The funds' expense ratios as a share of the whole portfolio. "
        + (f"About {text(usd(cost))} a year." if cost is not None else ""),
    )
    more[2].metric("Stocks", f"{float(out['stock_percent']):.1f}%")
    st.markdown(text(result["summary"]))
    _render_words(result["summary"])
    for warning in result["warnings"]:
        st.warning(text(warning))
    if any(q["fixture"] for q in result["quotes"]):
        st.caption("Prices: " + _tag(True))
    elif result["quotes"]:
        st.caption("Prices: " + _tag(False) + ", may be delayed")

    left, right = st.columns(2)
    with left:
        st.subheader("By holding")
        _share_chart({p["symbol"]: float(p["weight_percent"]) for p in out["positions"]}, "Holding")
    with right:
        st.subheader("By asset class")
        _asset_pie({ASSET_CLASSES.get(k, k): float(v) for k, v in out["asset_classes"].items()})
    table = pd.DataFrame(out["positions"])
    table = table[
        [
            "symbol",
            "name",
            "amount",
            "weight_percent",
            "asset_class",
            "sector",
            "expense_ratio_percent",
        ]
    ]
    table["expense_ratio_percent"] = [
        "Not known" if f is None else "None" if float(f) == 0 else f"{float(f):.4g}%"
        for f in (p["expense_ratio_percent"] for p in out["positions"])
    ]
    table["asset_class"] = table["asset_class"].map(lambda c: ASSET_CLASSES.get(c, c))
    table["amount"] = table["amount"].map(usd) if total else table["amount"]
    table.columns = ["Symbol", "Name", "Value", "Percent", "Asset class", "Sector", "Fund fee"]
    st.dataframe(table if total else table.drop(columns="Value"), hide_index=True)
    with st.expander("How the labels are decided"):
        for line in result["calculation"]["assumptions"]:
            st.markdown(f"- {text(line)}")
    st.info("Open the Chat tab to ask about this portfolio, such as: Is my portfolio diversified?")
    if st.button("Remove portfolio"):
        st.session_state.portfolio, st.session_state.holdings = None, []
        st.rerun()
    st.caption(result["disclaimer"])


def _markets_tab() -> None:
    st.subheader("Stock and fund quotes")
    with st.form("quote_form"):
        symbol = st.text_input("Ticker symbol", value="AAPL", max_chars=10)
        path = f"/api/v1/market/quotes/{quote_url(symbol.strip(), safe='')}"
        buttons = st.columns([1, 1, 2])
        if buttons[0].form_submit_button("Get quote", width="stretch"):
            st.session_state.quote = api_send("GET", path)
        if buttons[1].form_submit_button("Show price trend", width="stretch"):
            st.session_state.trend = api_send("GET", f"{path}/history")
        st.caption("With live data, each of these uses one of 25 free requests a day.")
    result = st.session_state.quote
    if result and result.get("_error"):
        _show_error(result, "No quote is available.")
    elif result:
        found, change = result["quote"], result.get("change")
        delta = None
        if change:
            move = change["outputs"]
            sign = "-" if float(move["change"]) < 0 else "+"
            delta = f"{sign}{abs(float(move['change'])):,.2f} ({move['change_percent']}%)"
        with st.container(border=True):
            st.metric(found["series_or_symbol"], text(usd(found["value"])), delta)
            st.markdown(text(result["explanation"]))
            if found.get("warning"):
                st.warning(text(found["warning"]))
            st.caption(_tag(found["fixture"]))
    _price_trend()

    st.subheader("Market overview: economic indicators")
    if st.button("Show indicators"):
        st.session_state.indicators = api_send("GET", "/api/v1/market/indicators")
        st.session_state.past = {}
    result = st.session_state.indicators
    if result and result.get("_error"):
        _show_error(result, "Indicators are not available.")
    elif result:
        rows = [
            {
                "Indicator": INDICATORS.get(o["series_or_symbol"], o["series_or_symbol"]),
                "Latest value": o["value"],
                "Unit": o["unit"],
                "As of": o["observed_at"],
                "Data": "Sample" if o["fixture"] else "Live",
                "Source": o["source_url"],
            }
            for o in result["indicators"]
        ]
        if rows:
            st.dataframe(
                pd.DataFrame(rows),
                hide_index=True,
                column_config={"Source": st.column_config.LinkColumn(display_text="FRED")},
            )
            _indicator_trend([o["series_or_symbol"] for o in result["indicators"]])
        if result["unavailable"]:
            names = ", ".join(INDICATORS.get(s, s) for s in result["unavailable"])
            st.warning(f"Not available right now: {names}")

    st.subheader("Financial news")
    with st.form("news_form"):
        topic = st.text_input("Topic", value="stock market", max_chars=100)
        if st.form_submit_button("Find news"):
            path = f"/api/v1/market/news?topic={quote_url(topic.strip(), safe='')}"
            st.session_state.news = api_send("GET", path)
    result = st.session_state.news
    if isinstance(result, dict) and result.get("_error"):
        _show_error(result, "News is not available.")
    elif result == []:
        st.info("No recent news was found for this topic.")
    elif result:
        for warning in dict.fromkeys(a["warning"] for a in result if a.get("warning")):
            st.warning(text(warning))
        for article in result:
            with st.container(border=True):
                title = text(article["title"]).replace("[", "\\[").replace("]", "\\]")
                st.markdown(f"**[{title}](<{article['url']}>)**")
                st.markdown(text(article["snippet"]))
                date = article.get("published_at") or "date not given"
                st.caption(f"{text(article['source'])} · {date} · {_tag(article['fixture'])}")
    st.caption("Quotes may be delayed. Nothing here is a recommendation to buy or sell.")


def _price_trend() -> None:
    result = st.session_state.trend
    if result and result.get("_error"):
        _show_error(result, "No price history is available.")
    elif result:
        history, figures = result["history"], result["trend"]["outputs"]
        with st.container(border=True):
            st.markdown(f"**{text(history['symbol'])} closing prices**")
            frame = pd.DataFrame(figures["line"]).astype({"close": float, "average": float})
            frame.columns = ["Date", "Closing price", "20-day average"]
            _line_chart(frame, "US dollars", dashed="20-day average")
            st.markdown(text(result["explanation"]))
            if history.get("warning"):
                st.warning(text(history["warning"]))
            for note in [*history["notes"], *result["trend"]["assumptions"]]:
                st.caption(text(note))
            st.caption(_tag(history["fixture"]))


def _indicator_trend(available: list[str]) -> None:
    picked = st.selectbox(
        "Show the trend of", available, format_func=lambda s: INDICATORS.get(s, s)
    )
    past = st.session_state.setdefault("past", {})
    if picked not in past:
        past[picked] = api_send("GET", f"/api/v1/market/indicators/{picked}/history")
    rows = past[picked]
    if isinstance(rows, dict):
        _show_error(rows, "The history is not available.")
    elif len(rows) < 2:
        st.info("There are not enough past values to draw a trend.")
    else:
        name = INDICATORS.get(picked, picked)
        frame = pd.DataFrame(
            {"Date": [r["observed_at"] for r in rows], name: [float(r["value"]) for r in rows]}
        )
        _line_chart(frame, rows[-1]["unit"])
        st.caption(f"{_tag(rows[-1]['fixture'])} · Source: {rows[-1]['source_url']}")


def _tag(fixture: bool) -> str:
    return "🟡 SAMPLE data, not real" if fixture else "🟢 Live data"


def _goals_tab() -> None:
    st.markdown("Work out how much to save each month to reach a target.")
    with st.form("goal_form"):
        left, right = st.columns(2)
        target = left.number_input("Target amount (USD)", 100.0, 1e9, 20000.0, step=500.0)
        current = right.number_input("Already saved (USD)", 0.0, 1e9, 2000.0, step=100.0)
        years = left.number_input("Years to save", 1, 80, 3)
        rate = right.number_input("Assumed yearly return (%)", 0.0, 20.0, 4.0, step=0.5)
        if st.form_submit_button("Calculate", type="primary"):
            assumed = {"annual_return": str(round(rate / 100, 6))}
            goal = {
                "target_balance": f"{target:.2f}",
                "current_balance": f"{current:.2f}",
                "months": int(years) * 12,
                **assumed,
            }
            plan = api_send("POST", "/api/v1/calculations/goal-contribution", goal)
            growth = None
            if not plan.get("_error"):
                path = {
                    "starting_balance": goal["current_balance"],
                    "monthly_contribution": plan["outputs"]["required_monthly_contribution"],
                    "years": int(years),
                    **assumed,
                }
                growth = api_send("POST", "/api/v1/calculations/retirement", path)
            st.session_state.goal = {"plan": plan, "growth": growth, "inputs": goal}
    goal = st.session_state.goal
    if goal and goal["plan"].get("_error"):
        _show_error(goal["plan"], "The goal could not be calculated.")
    elif goal:
        outputs, inputs = goal["plan"]["outputs"], goal["inputs"]
        if outputs["target_already_reached"]:
            st.success("You have already saved enough to reach this target.")
        else:
            st.metric("Save each month", text(usd(outputs["required_monthly_contribution"])))
            st.markdown(
                text(
                    f"This reaches {usd(inputs['target_balance'])} in {inputs['months']} months, "
                    f"starting from {usd(inputs['current_balance'])}, if the return is "
                    f"{float(inputs['annual_return']):.1%} every year. Real returns vary, and "
                    "can be negative."
                )
            )
            growth = goal["growth"]
            if growth and not growth.get("_error"):
                st.subheader("Balance at the end of each year")
                series = pd.DataFrame(growth["outputs"]["yearly_series"])
                series = series.astype({"year_end_balance": float})
                bars = (
                    alt.Chart(series)
                    .mark_bar(color=BAR_COLOR, cornerRadiusEnd=4)
                    .encode(
                        x=alt.X("year:O", title="Year", axis=alt.Axis(labelAngle=0)),
                        y=alt.Y("year_end_balance:Q", title="Balance (USD)"),
                        tooltip=[
                            alt.Tooltip("year:O", title="Year"),
                            alt.Tooltip("year_end_balance:Q", title="Balance", format="$,.2f"),
                        ],
                    )
                )
                st.altair_chart(bars.properties(height=320), width="stretch")
        with st.expander("Assumptions"):
            for line in goal["plan"]["assumptions"]:
                st.markdown(f"- {text(line)}")
    _render_spending()
    st.caption("Education only, not financial advice.")


def _knowledge_tab() -> None:
    st.markdown(
        "The articles the assistant answers from. They were written for this project and link to "
        "official pages. No finance professional has reviewed them."
    )
    with st.form("knowledge_form"):
        wanted = st.text_input("Search the articles", max_chars=300)
        if st.form_submit_button("Search"):
            wanted = wanted.strip()
            st.session_state.hits = (
                api_send("GET", f"/api/v1/knowledge/search?q={quote_url(wanted, safe='')}")
                if wanted
                else None
            )
    hits = st.session_state.hits
    if isinstance(hits, dict):
        _show_error(hits, "Search is not available.")
    elif hits == []:
        st.info("No article matches. Try other words, or browse below.")
    for hit in hits if isinstance(hits, list) else []:
        with st.container(border=True):
            st.markdown(f"**{text(hit['title'])}**")
            st.markdown(text(hit["excerpt"]))
            if st.button("Read article", key=f"read_{hit['document_id']}"):
                st.session_state.article = hit["document_id"]

    if "articles" not in st.session_state:
        listed = api_send("GET", "/api/v1/knowledge/articles")
        if isinstance(listed, dict):
            _show_error(listed, "The articles are not available.")
            return
        st.session_state.articles = {a["document_id"]: a for a in listed}
    articles = st.session_state.articles
    picked = st.selectbox(
        f"Browse all {len(articles)} articles",
        list(articles),
        index=None,
        key="article",
        format_func=lambda i: f"{articles[i]['topic'].capitalize()}: {articles[i]['title']}",
        placeholder="Choose an article",
    )
    if picked:
        article = api_send("GET", f"/api/v1/knowledge/articles/{picked}")
        if article.get("_error"):
            _show_error(article, "The article is not available.")
            return
        with st.container(border=True):
            st.markdown(text(article["text"]))
            if article["official_links"]:
                st.markdown("**Official pages**")
                for link in article["official_links"]:
                    st.markdown(f"- <{link}>")
            st.caption(f"Educational text, dated {article.get('effective_date') or 'unknown'}.")
    _glossary(articles)


def _glossary(articles: dict[str, dict]) -> None:
    st.subheader("Glossary")
    terms = _glossary_terms()
    if not terms:
        st.error("The glossary is not available.")
        return
    wanted = st.text_input(f"Find one of {len(terms)} terms", max_chars=60).strip().casefold()
    found = [t for t in terms if wanted in t["term"].casefold()]
    if not found:
        st.info("No term matches. Try the article search above.")
        return
    rows = [
        {
            "Term": t["term"],
            "Meaning": t["meaning"],
            "Article": articles.get(t["article"], {}).get("title", ""),
        }
        for t in found
    ]
    # A plain table wraps long meanings. Without a search, the full list stays folded.
    with st.expander("Terms and meanings", expanded=bool(wanted)):
        st.table(pd.DataFrame(rows).set_index("Term").map(text))


RENDER = {
    "Chat": _chat_tab,
    "Portfolio": _portfolio_tab,
    "Markets": _markets_tab,
    "Goals": _goals_tab,
    "Knowledge": _knowledge_tab,
}
for tab, render in zip(st.tabs(list(RENDER)), RENDER.values(), strict=True):
    with tab:
        render()
